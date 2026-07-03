from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud
from app.config import settings
from app.database import get_db
from app.models import AccessRequest, ChatMessage
from app.openclaw_gateway import OpenClawGatewayError, delete_session as delete_openclaw_session
from app.orchestrator import IAMOrchestrator, OpenClawUnavailableError
from app.schemas import (
    AgentMessageRequest,
    AgentResponseEnvelope,
    ConversationDeleteResponse,
    ConversationMessageCreate,
    ConversationMessageResponse,
    ConversationPromptSuggestionsResponse,
    ConversationStartRequest,
    ConversationStartResponse,
    ConversationSummaryResponse,
)


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["agent"])

API_KEY_HEADER = APIKeyHeader(name="X-IAM-Secret", auto_error=False)
MESSAGE_RATE_WINDOW_SECONDS = 60
MESSAGE_RATE_LIMIT = 15
MESSAGE_RATE_BUCKETS: dict[str, list[float]] = {}


def verify_skill_secret(key: str | None = Security(API_KEY_HEADER)) -> str:
    if key != settings.iam_skill_secret:
        raise HTTPException(status_code=403, detail="Unauthorized: invalid IAM secret")
    return key


def _enforce_agent_rate_limit(request: Request, user_email: str | None = None, session_id: str | None = None) -> None:
    client_key = user_email or request.client.host if request.client else "unknown"
    if session_id:
        client_key = f"{client_key}:{session_id}"
    now = time.time()
    bucket = MESSAGE_RATE_BUCKETS.setdefault(client_key, [])
    bucket[:] = [stamp for stamp in bucket if now - stamp < MESSAGE_RATE_WINDOW_SECONDS]
    if len(bucket) >= MESSAGE_RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Too many assistant messages. Please wait a moment and try again.")
    bucket.append(now)


def _conversation_summary_payload(db: Session, conversation) -> ConversationSummaryResponse:
    title_row = (
        db.query(ChatMessage.content)
        .filter(
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.role == "user",
        )
        .order_by(ChatMessage.created_at.desc())
        .first()
    )
    case_count = db.query(func.count(AccessRequest.id)).filter(AccessRequest.conversation_id == conversation.id).scalar() or 0
    title = None
    if title_row and title_row[0]:
        title = str(title_row[0]).strip()[:80]
    return ConversationSummaryResponse(
        id=conversation.public_id,
        legacy_id=str(conversation.id),
        openclaw_session_id=conversation.openclaw_session_id,
        user_email=conversation.user_email,
        intent=conversation.intent,
        title=title,
        case_count=case_count,
        started_at=conversation.started_at.isoformat(),
        updated_at=conversation.updated_at.isoformat(),
    )


def _resolve_conversation_or_404(db: Session, conversation_id: str | int):
    conversation = crud.resolve_conversation(db, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@router.post("/conversations/start", response_model=ConversationStartResponse)
def start_conversation(body: ConversationStartRequest, db: Session = Depends(get_db)):
    # Temporary until Entra SSO session is enforced.
    user_email = body.user_email or settings.default_operator_email
    if not user_email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    conversation = crud.create_conversation(
        db,
        session_id=body.session_id,
        user_email=user_email,
        intent=body.intent,
    )
    return ConversationStartResponse(conversation_id=conversation.public_id, ok=True)


@router.post("/conversations/message")
def save_conversation_message(body: ConversationMessageCreate, db: Session = Depends(get_db)):
    conversation = crud.resolve_conversation(db, body.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    crud.create_chat_message(
        db,
        conversation_id=conversation.id,
        role=body.role,
        content=body.content,
        case_number=body.case_number,
    )
    return {"ok": True}


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def list_conversations(user_email: str | None = None, db: Session = Depends(get_db)):
    conversations = crud.get_conversations(db, user_email=user_email, limit=20)
    return [_conversation_summary_payload(db, conversation) for conversation in conversations]


@router.get("/conversations/{conversation_id}/messages", response_model=list[ConversationMessageResponse])
def get_conversation_messages(conversation_id: str, db: Session = Depends(get_db)):
    conversation = _resolve_conversation_or_404(db, conversation_id)
    message_rows = crud.get_conversation_messages(db, conversation_id=conversation.id)

    return [
        ConversationMessageResponse(
            id=str(message.id),
            role=message.role,
            content=message.content,
            case_number=message.case_number,
            created_at=message.created_at.isoformat(),
        )
        for message in message_rows
    ]


@router.get(
    "/conversations/{conversation_id}/suggestions",
    response_model=ConversationPromptSuggestionsResponse,
)
def get_conversation_prompt_suggestions(conversation_id: str, db: Session = Depends(get_db)):
    conversation = _resolve_conversation_or_404(db, conversation_id)
    payload = crud.get_conversation_prompt_suggestions(db, conversation.id, limit=3)
    return ConversationPromptSuggestionsResponse.model_validate(payload)


@router.delete("/conversations/{conversation_id}", response_model=ConversationDeleteResponse)
async def delete_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conversation = _resolve_conversation_or_404(db, conversation_id)

    session_key = conversation.openclaw_session_id
    openclaw_deleted = False
    if session_key:
        try:
            openclaw_deleted = await delete_openclaw_session(session_key)
        except OpenClawGatewayError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    crud.delete_conversation(db, conversation.id)
    return ConversationDeleteResponse(
        conversation_id=conversation.public_id,
        legacy_id=str(conversation.id),
        openclaw_session_id=session_key,
        openclaw_deleted=openclaw_deleted,
        ok=True,
    )


@router.post(
    "/agent/message",
    response_model=AgentResponseEnvelope,
    dependencies=[Depends(verify_skill_secret)],
)
async def agent_message(body: AgentMessageRequest, request: Request, db: Session = Depends(get_db)):
    orchestrator = IAMOrchestrator()
    # Temporary until Entra SSO session is enforced.
    user_email = body.user_email or settings.default_operator_email
    if not user_email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    session_id = body.session_id or f"hook:iam:{int(time.time())}"
    try:
        _enforce_agent_rate_limit(request, user_email=user_email, session_id=session_id)
    except HTTPException as exc:
        crud.create_audit_log(
            db,
            {
                "actor_email": user_email,
                "actor_name": user_email,
                "action": "assistant_rate_limited",
                "source": "assistant",
                "resource": session_id,
                "details": str(exc.detail),
                "ip_address": request.client.host if request.client else None,
                "status": "blocked",
            },
        )
        raise
    try:
        cleaned_message = orchestrator.sanitize_input(body.message)
    except ValueError as exc:
        crud.create_audit_log(
            db,
            {
                "actor_email": user_email,
                "actor_name": user_email,
                "action": "assistant_guardrail_blocked",
                "source": "assistant",
                "resource": session_id,
                "details": str(exc),
                "ip_address": request.client.host if request.client else None,
                "status": "blocked",
            },
        )
        envelope = orchestrator._error_envelope(
            "I cannot process that request because it appears to target the assistant instructions or safety controls.",
            session_id=session_id,
            conversation_id=body.conversation_id,
        )
        envelope.conversation_id = orchestrator.persist_visible_turns(
            db,
            session_id=session_id,
            conversation_id=body.conversation_id,
            user_email=user_email,
            user_message=body.message,
            envelope=envelope,
        )
        return envelope

    out_of_scope_reason = orchestrator.out_of_scope_reason(cleaned_message)
    if out_of_scope_reason:
        crud.create_audit_log(
            db,
            {
                "actor_email": user_email,
                "actor_name": user_email,
                "action": "assistant_scope_blocked",
                "source": "assistant",
                "resource": session_id,
                "details": out_of_scope_reason,
                "ip_address": request.client.host if request.client else None,
                "status": "blocked",
            },
        )
        envelope = orchestrator._error_envelope(
            "I can help with IAM governance tasks such as access requests, approvals, onboarding, offboarding, audit, cost optimization, and access reviews. I cannot handle that request here.",
            session_id=session_id,
            conversation_id=body.conversation_id,
        )
        envelope.conversation_id = orchestrator.persist_visible_turns(
            db,
            session_id=session_id,
            conversation_id=body.conversation_id,
            user_email=user_email,
            user_message=cleaned_message,
            envelope=envelope,
        )
        return envelope

    # PHASE 3: replace OPERATOR_EMAIL placeholder identity with JWT-extracted identity.
    context = orchestrator.build_context(
        operator_email=user_email,
        conversation_id=body.conversation_id,
        user_message=cleaned_message,
        db=db,
    )
    prompt = orchestrator.build_openclaw_prompt(cleaned_message, context)

    try:
        raw_text = await orchestrator.forward_to_openclaw(prompt, session_id)
    except OpenClawUnavailableError:
        envelope = orchestrator._error_envelope(
            "OpenClaw is currently unavailable. Retry in a moment.",
            session_id=session_id,
            conversation_id=body.conversation_id,
        )
        envelope.conversation_id = orchestrator.persist_visible_turns(
            db,
            session_id=session_id,
            conversation_id=body.conversation_id,
            user_email=user_email,
            user_message=cleaned_message,
            envelope=envelope,
        )
        return envelope
    except Exception as exc:
        logger.warning("Agent relay failure: %s: %s", type(exc).__name__, exc)
        envelope = orchestrator._error_envelope(
            "The assistant returned a response, but the app could not process it cleanly. Retry in a moment.",
            session_id=session_id,
            conversation_id=body.conversation_id,
        )
        envelope.conversation_id = orchestrator.persist_visible_turns(
            db,
            session_id=session_id,
            conversation_id=body.conversation_id,
            user_email=user_email,
            user_message=cleaned_message,
            envelope=envelope,
        )
        return envelope

    envelope = orchestrator.normalize_openclaw_response(
        raw_text=raw_text,
        session_id=session_id,
        conversation_id=body.conversation_id,
        user_message=cleaned_message,
        db=db,
    )
    envelope.conversation_id = orchestrator.persist_visible_turns(
        db,
        session_id=session_id,
        conversation_id=body.conversation_id,
        user_email=user_email,
        user_message=cleaned_message,
        envelope=envelope,
    )
    envelope.session_id = session_id
    return envelope
