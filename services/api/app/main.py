import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from uuid import UUID as UUIDType

import httpx
from fastapi import APIRouter, Depends, FastAPI, File, Header, HTTPException, Query, Request, Security, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud, graph_client, jira_client, teams_client
from app.config import settings
from app.database import get_db, verify_database_connection
from app.mcp_server import mcp_http_app, mcp_session_manager
from app.models import AccessRequest, ChatMessage, WorkflowDraft
from app.openclaw_gateway import OpenClawGatewayError, delete_session as delete_openclaw_session
from app.orchestrator import IAMOrchestrator, OpenClawUnavailableError
from app.routers.access_reviews import router as access_reviews_router
from app.routers.audit import router as audit_router
from app.routers.dashboard import router as dashboard_intelligence_router
from app.routers.pricing import router as pricing_router
from app.routers.soc_triage import router as soc_triage_router
from app.services.graph_sync_service import (
    get_entitlement_candidates,
    get_graph_sync_status,
    run_graph_sync_preview,
)
from app.services.cost_intelligence_service import build_user_cost_profile
from app.services.workflow_support import (
    extract_document_text_with_provider,
    extract_workflow_fields,
    get_licence_info,
    summarize_access_package,
)
from app.schemas import (
    AccessTemplateInsightResponse,
    AgentMessageRequest,
    AgentResponseEnvelope,
    AuditLogResponse,
    CaseCreate,
    CaseUpdate,
    CaseResponse,
    ConversationMessageCreate,
    ConversationMessageResponse,
    ConversationDeleteResponse,
    ConversationPromptSuggestionsResponse,
    ConversationStartRequest,
    ConversationStartResponse,
    ConversationSummaryResponse,
    LicenceInfoResponse,
    SuggestionsResponse,
    SuggestionItemResponse,
    UserCostOptimizationResponse,
    UserEntitlementSourcesResponse,
    DashboardStatsResponse,
    GraphManagerResponse,
    GraphUserResponse,
    NotificationFeedResponse,
    NotificationItemResponse,
    StatusUpdate,
    UserEntitlementsResponse,
    UserRemovalOptionsResponse,
    WorkflowDraftCreateRequest,
    WorkflowDraftResponse,
    WorkflowDraftSubmitResponse,
    WorkflowDraftUpdateRequest,
    WorkflowDocumentExtractionResponse,
    WorkflowOptionSetResponse,
    WorkflowReviewSummaryRequest,
    WorkflowReviewSummaryResponse,
    WorkflowType,
)
from app.tools import build_legacy_suggestions_response, router as tools_router


def placeholder_router(prefix_name: str) -> APIRouter:
    router = APIRouter()

    @router.get("")
    def placeholder() -> dict[str, str]:
        return {"status": "ok", "module": prefix_name, "message": "Phase 0 placeholder"}

    return router


API_KEY_HEADER = APIKeyHeader(name="X-IAM-Secret", auto_error=False)
MESSAGE_RATE_WINDOW_SECONDS = 60
MESSAGE_RATE_LIMIT = 15
MESSAGE_RATE_BUCKETS: dict[str, list[float]] = {}
NOTIFICATION_ACTIONS = {
    "teams_notification",
    "notification_sent",
    "assigned",
    "approved",
    "rejected",
    "workflow_submitted",
    "request_created",
}


def _build_notification_item(user_email: str, log, case: AccessRequest | None) -> NotificationItemResponse | None:
    action = log.action
    if action not in NOTIFICATION_ACTIONS:
        return None

    case_number = case.case_number if case is not None else (log.resource if log.resource.startswith("EASYO-") else None)
    requested_by_email = case.requested_by_email if case is not None else None
    requested_by_name = case.requested_by_name if case is not None else None
    assigned_to_email = case.assigned_to_email if case is not None else None
    assigned_to_name = case.assigned_to_name if case is not None else None

    direction: Literal["sent", "received", "system"] = "system"
    recipient_email: str | None = None
    recipient_name: str | None = None
    channel: Literal["teams", "system"] = "teams" if action in {"teams_notification", "notification_sent"} else "system"

    if action in {"teams_notification", "notification_sent"}:
        recipient_email = assigned_to_email
        recipient_name = assigned_to_name
        if log.actor_email == user_email:
            direction = "sent"
        elif recipient_email == user_email:
            direction = "received"
    elif action == "assigned":
        recipient_email = assigned_to_email
        recipient_name = assigned_to_name
        if assigned_to_email == user_email:
            direction = "received"
        elif log.actor_email == user_email:
            direction = "sent"
    elif action in {"approved", "rejected"}:
        recipient_email = requested_by_email
        recipient_name = requested_by_name
        if requested_by_email == user_email:
            direction = "received"
        elif log.actor_email == user_email:
            direction = "sent"
    elif action in {"workflow_submitted", "request_created"}:
        recipient_email = assigned_to_email or requested_by_email
        recipient_name = assigned_to_name or requested_by_name
        if log.actor_email == user_email:
            direction = "sent"
        elif recipient_email == user_email:
            direction = "received"

    if not any(
        candidate == user_email
        for candidate in {log.actor_email, requested_by_email, assigned_to_email, recipient_email}
        if candidate
    ):
        return None

    title = "IAM update"
    message = log.details or "An IAM event was recorded."
    if action in {"teams_notification", "notification_sent"}:
        if direction == "received":
            title = f"Approval request for {case_number or 'IAM case'}"
            message = f"{requested_by_name or log.actor_name} requested your review for {case.employee_name if case else 'an employee'}."
        else:
            title = f"Notification sent for {case_number or 'IAM case'}"
            message = (
                f"Teams notification sent to {recipient_name or recipient_email or 'the approver'} for "
                f"{case.employee_name if case else (case_number or 'the case')}."
            )
    elif action == "assigned":
        title = "Case assigned"
        message = (
            f"{case_number or 'A case'} was assigned to you."
            if direction == "received"
            else f"{case_number or 'A case'} was assigned to {recipient_name or recipient_email or 'an approver'}."
        )
    elif action == "approved":
        title = f"{case_number or 'Case'} approved"
        message = f"{case_number or 'The case'} was approved by {log.actor_name}."
    elif action == "rejected":
        title = f"{case_number or 'Case'} rejected"
        message = f"{case_number or 'The case'} was rejected by {log.actor_name}."
    elif action == "workflow_submitted":
        title = f"{(case.workflow_type or 'workflow').title() if case and case.workflow_type else 'Workflow'} submitted"
        message = f"{case_number or 'A workflow'} was submitted for review."
    elif action == "request_created":
        title = f"Request created: {case_number or 'IAM case'}"
        message = f"{case.employee_name if case else 'An employee'} request was created."

    return NotificationItemResponse(
        id=log.id,
        created_at=log.timestamp,
        title=title,
        message=message,
        action=action,
        status=log.status,
        direction=direction,
        channel=channel,
        case_number=case_number,
        case_status=case.status if case is not None else None,
        actor_email=log.actor_email,
        actor_name=log.actor_name,
        recipient_email=recipient_email,
        recipient_name=recipient_name,
        jira_ticket_url=case.jira_ticket_url if case is not None else None,
        href=f"/cases/{case_number}" if case_number else "/audit",
    )


def verify_skill_secret(key: str | None = Security(API_KEY_HEADER)) -> str:
    if key != settings.iam_skill_secret:
        raise HTTPException(status_code=403, detail="Unauthorized: invalid IAM secret")
    return key


@asynccontextmanager
async def lifespan(app: FastAPI):
    last_error: Exception | None = None
    for _ in range(10):
        try:
            verify_database_connection()
            last_error = None
            break
        except Exception as exc:  # pragma: no cover - startup safety for Docker timing
            last_error = exc
            time.sleep(2)

    if last_error is not None:
        raise last_error

    try:
        await _check_openclaw_health()
    except Exception as exc:  # pragma: no cover - startup warning only
        print(f"OpenClaw health check warning: {exc}")

    async with mcp_session_manager.run():
        yield


app = FastAPI(
    title="IAM Governance Orchestrator API",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/mcp", mcp_http_app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(settings.cors_origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _check_openclaw_health() -> dict[str, str]:
    base_url = settings.resolved_openclaw_base_url.rstrip("/")
    candidate_urls = [
        f"{base_url}/api/health",
        f"{base_url}/health",
        base_url,
    ]
    last_error = "unreachable"
    async with httpx.AsyncClient(timeout=3.0) as client:
        for url in candidate_urls:
            try:
                response = await client.get(url)
                if response.status_code < 500:
                    return {"status": "up", "checked_url": url}
                last_error = f"{url} returned {response.status_code}"
            except Exception as exc:
                last_error = f"{url}: {exc}"
    return {"status": "down", "checked_url": base_url, "detail": last_error}


def _enforce_agent_rate_limit(request: Request) -> None:
    client_key = request.client.host if request.client else "unknown"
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


ONBOARDING_EMPLOYEE_TYPES = ["Full-Time", "Contractor", "Intern"]
OFFBOARDING_REASONS = ["Resignation", "Termination", "Contract End", "Role Change", "Other"]


def _workflow_draft_response(db: Session, draft: WorkflowDraft) -> WorkflowDraftResponse:
    conversation_public_id = None
    if draft.conversation_id is not None:
        conversation = crud.get_conversation(db, draft.conversation_id)
        conversation_public_id = conversation.public_id if conversation is not None else None
    return WorkflowDraftResponse(
        id=str(draft.id),
        workflow_type=draft.workflow_type,
        status=draft.status,
        current_step=draft.current_step,
        user_email=draft.user_email,
        conversation_id=conversation_public_id,
        openclaw_session_id=draft.openclaw_session_id,
        payload_json=draft.payload_json or {},
        uploaded_document_name=draft.uploaded_document_name,
        uploaded_document_text=draft.uploaded_document_text,
        extracted_fields_json=draft.extracted_fields_json,
        submitted_case_number=draft.submitted_case_number,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


def _case_draft_response(db: Session, case: AccessRequest) -> WorkflowDraftResponse:
    conversation_public_id = None
    if case.conversation_id is not None:
        conversation = crud.get_conversation(db, case.conversation_id)
        conversation_public_id = conversation.public_id if conversation is not None else None

    payload = dict(case.draft_payload or {})
    draft_status = case.status if case.status in {"draft", "submitted", "abandoned"} else "submitted"
    return WorkflowDraftResponse(
        id=case.case_number,
        workflow_type=WorkflowType(case.workflow_type or WorkflowType.onboarding.value),
        status=draft_status,
        current_step=case.current_step or 1,
        user_email=case.requested_by_email,
        conversation_id=conversation_public_id,
        openclaw_session_id=case.openclaw_session_id,
        payload_json=payload,
        uploaded_document_name=payload.get("_uploaded_document_name"),
        uploaded_document_text=payload.get("_uploaded_document_text"),
        extracted_fields_json=payload.get("_extracted_fields_json"),
        submitted_case_number=case.case_number if draft_status == "submitted" else None,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


def _get_workflow_draft_or_404(db: Session, draft_id: str) -> WorkflowDraft:
    try:
        parsed = UUIDType(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Workflow draft not found") from exc
    draft = crud.get_workflow_draft(db, parsed)
    if draft is None:
        raise HTTPException(status_code=404, detail="Workflow draft not found")
    return draft


def _get_case_draft(db: Session, draft_ref: str) -> AccessRequest | None:
    case = crud.get_access_request(db, draft_ref)
    if case is not None and case.status == "draft" and case.workflow_type in {WorkflowType.onboarding.value, WorkflowType.offboarding.value}:
        return case
    return None


def _coerce_case_draft_payload(
    workflow_type: str,
    user_email: str,
    payload_json: dict | None,
) -> tuple[str, str]:
    payload = payload_json or {}
    employee_name = (
        payload.get("full_name")
        or payload.get("employee_name")
        or payload.get("personal_email")
        or payload.get("employee_email")
        or user_email.split("@")[0].replace(".", " ").title()
    )
    employee_email = (
        payload.get("employee_email")
        or payload.get("personal_email")
        or payload.get("work_email")
        or user_email
    )
    return str(employee_name), str(employee_email)


def _legacy_workflow_response_from_case(
    db: Session,
    draft_case: AccessRequest,
) -> WorkflowDraftResponse:
    return _case_draft_response(db, draft_case)


def _resolve_workflow_draft_resource(
    db: Session,
    draft_id: str,
) -> tuple[str, AccessRequest | WorkflowDraft]:
    case_draft = _get_case_draft(db, draft_id)
    if case_draft is not None:
        return "case", case_draft

    try:
        legacy = _get_workflow_draft_or_404(db, draft_id)
    except HTTPException:
        raise HTTPException(status_code=404, detail="Workflow draft not found")
    return "legacy", legacy


def _workflow_sla_hours(workflow_type: str, payload: dict) -> int:
    if workflow_type == WorkflowType.offboarding.value:
        return 4
    employee_type = str(payload.get("employee_type") or "").lower()
    if employee_type == "intern":
        return 24
    return 48


def _workflow_priority(workflow_type: str, payload: dict) -> str:
    if workflow_type == WorkflowType.offboarding.value:
        return "critical"
    employee_type = str(payload.get("employee_type") or "").lower()
    if employee_type == "intern":
        return "high"
    return "medium"


def _workflow_review_summary(workflow_type: str, payload: dict) -> WorkflowReviewSummaryResponse:
    requested_access = payload.get("requested_access") or payload.get("selected_access") or payload.get("apps") or []
    if workflow_type == WorkflowType.offboarding.value:
        requested_access = payload.get("revocation_items") or payload.get("selected_access") or requested_access
    if not isinstance(requested_access, list):
        requested_access = []

    package = summarize_access_package([str(value) for value in requested_access if str(value).strip()])
    manager = payload.get("manager") or {}
    manager_name = manager.get("display_name") or payload.get("manager_name")
    manager_email = manager.get("email") or payload.get("manager_email")
    risk_flags = [str(value) for value in payload.get("risk_flags") or [] if str(value).strip()]

    if workflow_type == WorkflowType.onboarding.value:
        if any("admin" in item.lower() or "owner" in item.lower() for item in package["normalized_access"]):
            risk_flags.append("Privileged access requested â€” secondary IT approval required")
        if str(payload.get("employee_type") or "").lower() == "contractor":
            risk_flags.append("Contractor access â€” ensure NDA is signed before provisioning")
    else:
        manager_name = payload.get("handover_name") or manager_name
        manager_email = payload.get("handover_email") or manager_email
        risk_flags.append("Offboarding requests should be completed before the employee's last working day.")

    return WorkflowReviewSummaryResponse(
        workflow_type=workflow_type,
        normalized_access=list(package["normalized_access"]),
        included_access=dict(package["included_access"]),
        warnings=list(package["warnings"]),
        estimated_monthly_cost=float(package["estimated_monthly_cost"]),
        approver_name=manager_name,
        approver_email=manager_email,
        jira_project=settings.jira_project_key,
        sla_hours=_workflow_sla_hours(workflow_type, payload),
        risk_flags=list(dict.fromkeys(risk_flags)),
    )


def _submit_access_request_draft(db: Session, draft_case: AccessRequest) -> tuple[AccessRequest, str | None, str | None]:
    payload = draft_case.draft_payload or {}
    workflow_type = draft_case.workflow_type or WorkflowType.onboarding.value
    review_summary = _workflow_review_summary(workflow_type, payload)
    requested_access = review_summary.normalized_access
    if not requested_access:
        raise HTTPException(status_code=400, detail="At least one requested access item is required before submission.")

    employee_name = payload.get("full_name") or payload.get("employee_name") or draft_case.employee_name
    employee_email = payload.get("work_email") or payload.get("employee_email") or payload.get("personal_email") or draft_case.employee_email
    if not employee_name or not employee_email:
        raise HTTPException(status_code=400, detail="Employee name and email are required before submission.")

    manager = payload.get("manager") or {}
    assigned_to_email = manager.get("email") or payload.get("manager_email")
    assigned_to_name = manager.get("display_name") or payload.get("manager_name")
    if workflow_type == WorkflowType.offboarding.value and not assigned_to_email:
        assigned_to_email = payload.get("handover_email")
        assigned_to_name = payload.get("handover_name") or assigned_to_name
    if workflow_type == WorkflowType.offboarding.value and not assigned_to_email:
        assigned_to_email = draft_case.requested_by_email
        assigned_to_name = draft_case.requested_by_name or assigned_to_name or "Access Operations"

    if workflow_type == WorkflowType.onboarding.value:
        request_type = "add_access"
        justification = payload.get("business_justification") or f"Onboarding access for {employee_name}"
        permission_level = "Onboarding Package"
        duration_type = "permanent"
    else:
        request_type = "remove_access"
        justification = payload.get("reason") or payload.get("business_justification") or f"Offboarding access removal for {employee_name}"
        permission_level = "Offboarding Revocation"
        duration_type = "permanent"

    draft_case.request_type = request_type
    draft_case.status = "pending"
    draft_case.priority = _workflow_priority(workflow_type, payload)
    draft_case.workflow_payload_json = payload
    draft_case.employee_name = employee_name
    draft_case.employee_email = employee_email
    draft_case.employee_department = payload.get("department")
    draft_case.employee_job_title = payload.get("job_title")
    draft_case.application = _workflow_application_summary(requested_access)
    draft_case.permission_level = permission_level
    draft_case.duration_type = duration_type
    draft_case.business_justification = justification
    draft_case.assigned_to_email = assigned_to_email
    draft_case.assigned_to_name = assigned_to_name
    draft_case.sla_due_at = crud._sla_due_at(draft_case.priority)
    draft_case.current_step = 4
    draft_case.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(draft_case)

    description_lines = [
        f"Workflow type: {workflow_type}",
        f"Employee: {employee_name} ({employee_email})",
        f"Department: {payload.get('department') or 'Unknown'}",
        f"Job title: {payload.get('job_title') or 'Unknown'}",
        f"Requested access: {', '.join(requested_access)}",
        f"Estimated monthly cost: ${review_summary.estimated_monthly_cost:.2f}",
        f"Justification: {justification}",
        f"Requested by: {draft_case.requested_by_email}",
    ]
    if assigned_to_email:
        description_lines.append(f"Approver: {assigned_to_name or assigned_to_email} ({assigned_to_email})")

    ticket = jira_client.create_ticket(
        summary=f"{workflow_type.title()} for {employee_name}",
        description="\n".join(description_lines),
        priority=draft_case.priority.capitalize(),
    )

    if ticket.get("key"):
        draft_case.jira_ticket_id = ticket.get("key")
        draft_case.jira_ticket_url = ticket.get("url")
        db.commit()
        db.refresh(draft_case)

    notification_status = None
    notification_message = None
    if assigned_to_email:
        notification_sent, notification_message = teams_client.send_case_notification(
            recipient_email=assigned_to_email,
            case_number=draft_case.case_number,
            notification_type="approval_requested",
            escalation=False,
            case=draft_case,
            apps=requested_access,
            action_type=request_type,
            justification=justification,
            jira_url=draft_case.jira_ticket_url or "",
        )
        notification_status = "sent" if notification_sent else "failed"
        crud.create_audit_log(
            db,
            {
                "actor_email": draft_case.requested_by_email,
                "actor_name": draft_case.requested_by_name,
                "action": "teams_notification",
                "resource": draft_case.case_number,
                "details": notification_message,
                "status": notification_status,
            },
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": draft_case.requested_by_email,
            "actor_name": draft_case.requested_by_name,
            "action": "workflow_submitted",
            "resource": draft_case.case_number,
            "details": f"{workflow_type} workflow submitted",
            "status": draft_case.status,
        },
    )
    return draft_case, notification_status, notification_message


def _submit_workflow_case(db: Session, draft: WorkflowDraft) -> tuple[AccessRequest, str | None, str | None]:
    payload = draft.payload_json or {}
    workflow_type = draft.workflow_type
    review_summary = _workflow_review_summary(workflow_type, payload)
    requested_access = review_summary.normalized_access
    if not requested_access:
        raise HTTPException(status_code=400, detail="At least one requested access item is required before submission.")

    employee_name = payload.get("full_name") or payload.get("employee_name")
    employee_email = payload.get("work_email") or payload.get("employee_email") or payload.get("personal_email")
    if not employee_name or not employee_email:
        raise HTTPException(status_code=400, detail="Employee name and email are required before submission.")

    manager = payload.get("manager") or {}
    assigned_to_email = manager.get("email") or payload.get("manager_email")
    assigned_to_name = manager.get("display_name") or payload.get("manager_name")
    if workflow_type == WorkflowType.offboarding.value and not assigned_to_email:
        assigned_to_email = payload.get("handover_email")
        assigned_to_name = payload.get("handover_name") or assigned_to_name
    if workflow_type == WorkflowType.offboarding.value and not assigned_to_email:
        assigned_to_email = draft.user_email
        assigned_to_name = assigned_to_name or "Access Operations"

    if workflow_type == WorkflowType.onboarding.value:
        request_type = "add_access"
        justification = payload.get("business_justification") or f"Onboarding access for {employee_name}"
        permission_level = "Onboarding Package"
        duration_type = "permanent"
    else:
        request_type = "remove_access"
        justification = payload.get("reason") or payload.get("business_justification") or f"Offboarding access removal for {employee_name}"
        permission_level = "Offboarding Revocation"
        duration_type = "permanent"

    request = crud.create_access_request(
        db,
        {
            "request_type": request_type,
            "openclaw_session_id": draft.openclaw_session_id,
            "conversation_id": draft.conversation_id,
            "workflow_type": workflow_type,
            "workflow_payload_json": payload,
            "employee_email": employee_email,
            "employee_name": employee_name,
            "employee_department": payload.get("department"),
            "employee_job_title": payload.get("job_title"),
            "application": _workflow_application_summary(requested_access),
            "permission_level": permission_level,
            "duration_type": duration_type,
            "business_justification": justification,
            "requested_by_email": draft.user_email,
            "requested_by_name": "Viral Patel",
            "priority": _workflow_priority(workflow_type, payload),
            "assigned_to_email": assigned_to_email,
            "assigned_to_name": assigned_to_name,
        },
    )

    description_lines = [
        f"Workflow type: {workflow_type}",
        f"Employee: {employee_name} ({employee_email})",
        f"Department: {payload.get('department') or 'Unknown'}",
        f"Job title: {payload.get('job_title') or 'Unknown'}",
        f"Requested access: {', '.join(requested_access)}",
        f"Estimated monthly cost: ${review_summary.estimated_monthly_cost:.2f}",
        f"Justification: {justification}",
        f"Requested by: {draft.user_email}",
    ]
    if assigned_to_email:
        description_lines.append(f"Approver: {assigned_to_name or assigned_to_email} ({assigned_to_email})")

    ticket = jira_client.create_ticket(
        summary=f"{workflow_type.title()} for {employee_name}",
        description="\n".join(description_lines),
        priority=request.priority.capitalize(),
    )

    if ticket.get("key"):
        request.jira_ticket_id = ticket.get("key")
        request.jira_ticket_url = ticket.get("url")
        db.commit()
        db.refresh(request)

    notification_status = None
    notification_message = None
    if assigned_to_email:
        notification_sent, notification_message = teams_client.send_case_notification(
            recipient_email=assigned_to_email,
            case_number=request.case_number,
            notification_type="approval_requested",
            escalation=False,
            case=request,
            apps=requested_access,
            action_type=request_type,
            justification=justification,
            jira_url=request.jira_ticket_url or "",
        )
        notification_status = "sent" if notification_sent else "failed"
        crud.create_audit_log(
            db,
            {
                "actor_email": draft.user_email,
                "actor_name": "Viral Patel",
                "action": "teams_notification",
                "resource": request.case_number,
                "details": notification_message,
                "status": notification_status,
            },
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": draft.user_email,
            "actor_name": "Viral Patel",
            "action": "workflow_submitted",
            "resource": request.case_number,
            "details": f"{workflow_type} workflow submitted",
            "status": request.status,
        },
    )

    draft.status = "submitted"
    draft.submitted_case_number = request.case_number
    draft.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(draft)
    return request, notification_status, notification_message


def _workflow_application_summary(requested_access: list[str], max_length: int = 255) -> str:
    if not requested_access:
        return "Workflow package"

    joined = ", ".join(requested_access)
    if len(joined) <= max_length:
        return joined

    preview_items: list[str] = []
    remaining = len(requested_access)
    for item in requested_access:
        candidate = ", ".join(preview_items + [item])
        suffix = f" + {remaining - 1} more"
        if preview_items and len(candidate) + len(suffix) > max_length:
            break
        preview_items.append(item)
        remaining -= 1

    if not preview_items:
        return f"{len(requested_access)} access items"

    suffix = f" + {remaining} more" if remaining > 0 else ""
    summary = f"{', '.join(preview_items)}{suffix}"
    return summary[:max_length]


@app.get("/health")
async def health() -> dict[str, object]:
    db_status = "ok"
    try:
        verify_database_connection()
    except Exception as exc:  # pragma: no cover - health safety
        db_status = f"error: {exc}"
    openclaw_status = await _check_openclaw_health()
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "db": db_status,
        "openclaw": "ok" if openclaw_status.get("status") == "up" else "unavailable",
        "openclaw_detail": openclaw_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/health")
async def api_health() -> dict[str, object]:
    return await health()


@app.get("/api/dashboard/stats", response_model=DashboardStatsResponse, tags=["dashboard"])
def dashboard_stats(db: Session = Depends(get_db)):
    return crud.get_dashboard_stats(db)


@app.get("/api/cases", response_model=list[CaseResponse], tags=["cases"])
def list_cases(
    status: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    requester: str | None = None,
    employee_email: str | None = None,
    workflow_type: str | None = None,
    db: Session = Depends(get_db),
):
    cases = crud.get_access_requests(
        db,
        status=status,
        priority=priority,
        search=search,
        requester=requester,
        employee_email=employee_email,
        workflow_type=workflow_type,
    )
    return [CaseResponse.model_validate(case) for case in cases]


@app.get("/api/cases/{case_number}", response_model=CaseResponse, tags=["cases"])
def get_case(case_number: str, db: Session = Depends(get_db)):
    case = crud.get_access_request(db, case_number)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return CaseResponse.model_validate(case)


@app.post("/api/cases", response_model=CaseResponse, status_code=201, tags=["cases"])
def create_case(
    body: CaseCreate,
    request: Request,
    x_session_id: str | None = Header(None),
    db: Session = Depends(get_db),
):
    data = body.model_dump()
    data["openclaw_session_id"] = x_session_id or body.openclaw_session_id
    if body.request_type in {"add_access", "remove_access"} and body.employee_email and not data.get("assigned_to_email"):
        try:
            manager = graph_client.get_user_manager(body.employee_email)
        except Exception:
            manager = {}
        if manager.get("email"):
            data["assigned_to_email"] = manager.get("email")
            data["assigned_to_name"] = manager.get("display_name") or manager.get("email")
        else:
            data["assigned_to_email"] = settings.graph_user_email or body.requested_by_email
            data["assigned_to_name"] = body.requested_by_name or "IAM Operations"
    business_justification = body.business_justification
    if body.request_type == "remove_access" and body.employee_email:
        try:
            source_payload = graph_client.get_user_entitlement_sources(body.employee_email)
            requested_names = {item.strip().lower() for item in (body.application or "").split(",") if item.strip()}
            evidence_lines: list[str] = []
            for item in source_payload.get("entitlements", []):
                resource_name = (item.get("resource_name") or "").strip()
                if resource_name.lower() not in requested_names:
                    continue
                evidence_lines.extend(
                    [
                        f"- {resource_name}",
                        f"  Source type: {item.get('source_type')}",
                        f"  Recommended action: {item.get('recommended_action')}",
                        f"  Impact: {item.get('impact_summary')}",
                        f"  Approver hint: {item.get('approver_hint')}",
                    ]
                )
            if evidence_lines:
                business_justification = f"{body.business_justification}\n\nEntitlement source evidence:\n" + "\n".join(evidence_lines)
                data["business_justification"] = business_justification
        except Exception as exc:
            business_justification = f"{body.business_justification}\n\nEntitlement source evidence could not be loaded: {exc}"
            data["business_justification"] = business_justification
    case = crud.create_access_request(db, data)

    if body.status == "draft":
        crud.create_audit_log(
            db,
            {
                "actor_email": body.requested_by_email,
                "actor_name": body.requested_by_name,
                "action": "workflow_draft_created",
                "resource": case.case_number,
                "details": f"{body.workflow_type or 'workflow'} draft created",
                "ip_address": request.client.host if request.client else None,
                "status": case.status,
            },
        )
        return CaseResponse.model_validate(case)

    summary = f"[{body.request_type.upper().replace('_', ' ')}] {body.employee_name} - {body.application} ({body.permission_level})"
    description = (
        f"Employee: {body.employee_name} ({body.employee_email})\n"
        f"Department: {body.employee_department or 'Unknown'}\n"
        f"Application: {body.application}\n"
        f"Permission Level: {body.permission_level}\n"
        f"Business Justification: {business_justification}\n"
        f"Requested by: {body.requested_by_name} ({body.requested_by_email})"
    )
    ticket = jira_client.create_ticket(summary, description, priority=body.priority.capitalize())

    if ticket["key"]:
        case.jira_ticket_id = ticket["key"]
        case.jira_ticket_url = ticket["url"]
        db.commit()
        db.refresh(case)

        notification_status, notification_details = teams_client.send_ticket_created_notification(
            case.case_number,
            body,
            ticket["key"],
            ticket["url"],
        )
        crud.create_audit_log(
            db,
            {
                "actor_email": body.requested_by_email,
                "actor_name": body.requested_by_name,
                "action": "teams_notification",
                "resource": case.case_number,
                "details": notification_details,
                "ip_address": request.client.host if request.client else None,
                "status": "success" if notification_status == "sent" else notification_status,
            },
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": body.requested_by_email,
            "actor_name": body.requested_by_name,
            "action": "request_created",
            "resource": case.case_number,
            "details": f"{body.request_type} for {body.application}",
            "ip_address": request.client.host if request.client else None,
        },
    )
    return CaseResponse.model_validate(case)


@app.patch("/api/cases/{case_number}", response_model=CaseResponse, tags=["cases"])
def update_case(
    case_number: str,
    body: CaseUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    case = crud.get_access_request(db, case_number)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    current_status = case.status
    update_payload = body.model_dump(exclude_unset=True)
    case = crud.update_access_request(db, case, update_payload)

    if current_status == "draft" and case.status == "pending":
        case, _, _ = _submit_access_request_draft(db, case)
        return CaseResponse.model_validate(case)

    return CaseResponse.model_validate(case)


@app.patch("/api/cases/{case_number}/status", response_model=CaseResponse, tags=["cases"])
def update_case_status(case_number: str, body: StatusUpdate, request: Request, db: Session = Depends(get_db)):
    case = crud.update_access_request_status(
        db,
        case_number,
        body.action,
        body.actor_email,
        body.actor_name,
        body.notes,
        body.assigned_to_email,
        body.assigned_to_name,
    )
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    return CaseResponse.model_validate(case)


@app.get("/api/approvals", response_model=list[CaseResponse], tags=["approvals"])
def list_approvals(db: Session = Depends(get_db)):
    cases = crud.get_access_requests(db, status="pending", limit=50)
    return [CaseResponse.model_validate(case) for case in cases]


@app.patch("/api/approvals/{case_number}", response_model=CaseResponse, tags=["approvals"])
def process_approval(case_number: str, body: StatusUpdate, request: Request, db: Session = Depends(get_db)):
    action = "approve" if body.action == "approve" else "reject"
    case = crud.update_access_request_status(
        db,
        case_number,
        action,
        body.actor_email,
        body.actor_name,
        body.notes,
    )
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    return CaseResponse.model_validate(case)


@app.get("/api/audit", response_model=list[AuditLogResponse], tags=["audit"])
def list_audit(actor: str | None = None, action: str | None = None, db: Session = Depends(get_db)):
    logs = crud.get_audit_logs(db, actor=actor, action=action)
    return [AuditLogResponse.model_validate(log) for log in logs]


@app.get("/api/notifications", response_model=NotificationFeedResponse, tags=["notifications"])
def list_notifications(
    user_email: str = Query(..., min_length=3),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    logs = crud.get_audit_logs(db, limit=200)
    case_numbers = {
        log.resource
        for log in logs
        if log.action in NOTIFICATION_ACTIONS and isinstance(log.resource, str) and log.resource.startswith("EASYO-")
    }
    case_map = {case_number: crud.get_access_request(db, case_number) for case_number in case_numbers}

    items: list[NotificationItemResponse] = []
    for log in logs:
        case = case_map.get(log.resource)
        item = _build_notification_item(user_email, log, case)
        if item is not None:
            items.append(item)
        if len(items) >= limit:
            break

    return NotificationFeedResponse(items=items)


@app.get("/api/graph/user", response_model=list[GraphUserResponse], tags=["graph"])
def search_graph_user(q: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    try:
        results = graph_client.search_users(q)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    for result in results:
        crud.upsert_user(db, result)

    return [GraphUserResponse.model_validate(result) for result in results]


@app.get("/api/graph/diagnostics", tags=["graph"])
def graph_diagnostics():
    return graph_client.run_graph_diagnostics()


@app.post("/api/admin/graph-sync/run", tags=["admin"])
def run_graph_sync(limit: int = Query(default=25, ge=1, le=100)):
    return run_graph_sync_preview(limit=limit)


@app.get("/api/admin/graph-sync/status", tags=["admin"])
def graph_sync_status():
    return get_graph_sync_status()


@app.get("/api/admin/entitlements", tags=["admin"])
def graph_sync_entitlements():
    return {"items": get_entitlement_candidates()}


@app.get("/api/admin/entitlements/candidates", tags=["admin"])
def graph_sync_entitlement_candidates():
    return {"items": get_entitlement_candidates()}


@app.get("/api/users/{email}/manager", response_model=GraphManagerResponse, tags=["graph"])
def get_user_manager(email: str):
    try:
        manager = graph_client.get_user_manager(email)
    except Exception:
        manager = {}

    if not manager.get("email"):
        return GraphManagerResponse(
            success=False,
            error="Manager not returned by Microsoft Graph.",
        )

    return GraphManagerResponse(
        success=True,
        display_name=manager.get("display_name"),
        email=manager.get("email"),
        job_title=manager.get("job_title"),
    )


@app.get("/api/users/{email}/entitlements", response_model=UserEntitlementsResponse, tags=["graph"])
def get_user_entitlements(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_entitlements(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserEntitlementsResponse.model_validate(payload)


@app.get("/api/users/{email}/removal-options", response_model=UserRemovalOptionsResponse, tags=["graph"])
def get_user_removal_options(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_removal_options(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserRemovalOptionsResponse.model_validate(payload)


@app.get("/api/users/{email}/entitlement-sources", response_model=UserEntitlementSourcesResponse, tags=["graph"])
def get_user_entitlement_sources(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_entitlement_sources(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserEntitlementSourcesResponse.model_validate(payload)


@app.get("/api/users/{email}/access-profile", tags=["graph"])
def get_user_access_profile(email: str, inactive_days: int = Query(30, ge=1, le=730), db: Session = Depends(get_db)):
    try:
        entitlements = graph_client.get_user_entitlements(email)
        sources = graph_client.get_user_entitlement_sources(email)
        cost = build_user_cost_profile(email, inactive_days=inactive_days, db=db)
        manager = graph_client.get_user_manager(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, entitlements["profile"])
    return {
        "profile": entitlements.get("profile"),
        "manager": manager or None,
        "summary": entitlements.get("evidence_summary"),
        "entitlements": sources.get("entitlements", []),
        "cost_summary": cost.get("summary", {}),
        "warnings": list(dict.fromkeys((entitlements.get("evidence_summary") or {}).get("warnings") or [])),
    }


@app.get("/api/cost-optimization/users/{email}", response_model=UserCostOptimizationResponse, tags=["cost-optimization"])
def get_user_cost_optimization(email: str, inactive_days: int = Query(30, ge=1, le=730), db: Session = Depends(get_db)):
    try:
        payload = build_user_cost_profile(email, inactive_days=inactive_days, db=db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserCostOptimizationResponse.model_validate(payload)


@app.post("/api/conversations/start", response_model=ConversationStartResponse, tags=["agent"])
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


@app.post("/api/conversations/message", tags=["agent"])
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


@app.get("/api/conversations", response_model=list[ConversationSummaryResponse], tags=["agent"])
def list_conversations(user_email: str | None = None, db: Session = Depends(get_db)):
    conversations = crud.get_conversations(db, user_email=user_email, limit=20)
    return [_conversation_summary_payload(db, conversation) for conversation in conversations]


@app.get("/api/conversations/{conversation_id}/messages", response_model=list[ConversationMessageResponse], tags=["agent"])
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


@app.get(
    "/api/conversations/{conversation_id}/suggestions",
    response_model=ConversationPromptSuggestionsResponse,
    tags=["agent"],
)
def get_conversation_prompt_suggestions(conversation_id: str, db: Session = Depends(get_db)):
    conversation = _resolve_conversation_or_404(db, conversation_id)
    payload = crud.get_conversation_prompt_suggestions(db, conversation.id, limit=3)
    return ConversationPromptSuggestionsResponse.model_validate(payload)


@app.delete("/api/conversations/{conversation_id}", response_model=ConversationDeleteResponse, tags=["agent"])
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


@app.get("/api/suggestions", response_model=SuggestionsResponse, tags=["cases"])
def get_suggestions(
    role: str = Query(default=""),
    department: str = Query(default=""),
    db: Session = Depends(get_db),
):
    return build_legacy_suggestions_response(db, role, department)


@app.get("/api/workflows/options", response_model=WorkflowOptionSetResponse, tags=["workflows"])
def workflow_options(db: Session = Depends(get_db)):
    return WorkflowOptionSetResponse(
        departments=crud.workflow_departments(db),
        office_locations=crud.workflow_office_locations(db),
        employee_types=ONBOARDING_EMPLOYEE_TYPES,
        offboarding_reasons=OFFBOARDING_REASONS,
        onboarding_employee_types=ONBOARDING_EMPLOYEE_TYPES,
    )


@app.get("/api/workflows/licence-info", response_model=LicenceInfoResponse, tags=["workflows"])
def workflow_licence_info(name: str = Query(..., min_length=1)):
    info = get_licence_info(name)
    if info is None:
        raise HTTPException(status_code=404, detail="Licence tier not found")
    return LicenceInfoResponse.model_validate(info)


@app.get("/api/insights/access-template", response_model=AccessTemplateInsightResponse, tags=["workflows"])
def access_template_insight(
    department: str = Query(..., min_length=1),
    bu: str = Query(default=""),
    role: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    template = crud.find_access_template(db, department=department, business_unit=bu, role=role)
    if template is None:
        return AccessTemplateInsightResponse(
            role=role,
            department=department,
            business_unit=bu or "Any",
            license_apps=[],
            additional_access=[],
            security_groups=[],
            notes=None,
            cost_estimate=None,
        )

    return AccessTemplateInsightResponse(
        role=role,
        department=template.department,
        business_unit=template.business_unit,
        license_apps=[str(value) for value in template.license_apps or []],
        additional_access=[str(value) for value in template.additional_access or []],
        security_groups=[str(value) for value in template.security_groups or []],
        notes=template.notes,
        cost_estimate=float(template.cost_per_user) if template.cost_per_user is not None else None,
    )


@app.post("/api/workflows/extract-document", response_model=WorkflowDocumentExtractionResponse, tags=["workflows"])
async def workflow_extract_document(file: UploadFile = File(...)):
    filename = file.filename or "uploaded-document"
    try:
        content = await file.read()
        extracted_text, parser_warnings, _ = await extract_document_text_with_provider(filename, content)
        extracted_fields = extract_workflow_fields(extracted_text)
        detected_apps = [str(value) for value in extracted_fields.get("extracted_apps") or [] if str(value).strip()]
        return WorkflowDocumentExtractionResponse(
            success=True,
            filename=filename,
            extracted_text=extracted_text,
            extracted_fields=extracted_fields,
            detected_apps=detected_apps,
            warnings=parser_warnings or ([] if extracted_text else ["The document was parsed, but no text could be extracted."]),
        )
    except ValueError as exc:
        return WorkflowDocumentExtractionResponse(
            success=False,
            filename=filename,
            extracted_text=None,
            extracted_fields={},
            detected_apps=[],
            warnings=[],
            error=str(exc),
        )
    except Exception as exc:  # pragma: no cover - parser safety
        return WorkflowDocumentExtractionResponse(
            success=False,
            filename=filename,
            extracted_text=None,
            extracted_fields={},
            detected_apps=[],
            warnings=[],
            error=f"Unable to extract this document right now: {exc}",
        )


@app.post("/api/workflows/review-summary", response_model=WorkflowReviewSummaryResponse, tags=["workflows"])
def workflow_review_summary(body: WorkflowReviewSummaryRequest):
    return _workflow_review_summary(body.workflow_type.value, body.payload_json)


@app.post("/api/workflows/drafts", response_model=WorkflowDraftResponse, tags=["workflows"])
def create_workflow_draft(body: WorkflowDraftCreateRequest, db: Session = Depends(get_db)):
    # Temporary until Entra SSO session is enforced.
    user_email = body.user_email or settings.default_operator_email
    if not user_email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    payload_json = dict(body.payload_json or {})
    if body.uploaded_document_name:
        payload_json["_uploaded_document_name"] = body.uploaded_document_name
    if body.uploaded_document_text:
        payload_json["_uploaded_document_text"] = body.uploaded_document_text
    if body.extracted_fields_json is not None:
        payload_json["_extracted_fields_json"] = body.extracted_fields_json

    employee_name, employee_email = _coerce_case_draft_payload(
        body.workflow_type.value,
        user_email,
        payload_json,
    )
    case = crud.create_access_request(
        db,
        {
            "request_type": "add_access" if body.workflow_type == WorkflowType.onboarding else "remove_access",
            "status": "draft",
            "workflow_type": body.workflow_type.value,
            "current_step": body.current_step,
            "requested_by_email": user_email,
            "requested_by_name": user_email,
            "employee_name": employee_name,
            "employee_email": employee_email,
            "employee_department": payload_json.get("department"),
            "employee_job_title": payload_json.get("job_title"),
            "conversation_id": body.conversation_id,
            "openclaw_session_id": body.openclaw_session_id,
            "draft_payload": payload_json,
            "priority": "critical" if body.workflow_type == WorkflowType.offboarding else "medium",
        },
    )
    return _legacy_workflow_response_from_case(db, case)


@app.get("/api/workflows/drafts", response_model=list[WorkflowDraftResponse], tags=["workflows"])
def list_workflow_drafts(
    workflow_type: WorkflowType | None = None,
    user_email: str | None = None,
    db: Session = Depends(get_db),
):
    draft_cases = crud.get_access_requests(
        db,
        workflow_type=workflow_type.value if workflow_type else None,
        requester=user_email,
        status="draft",
        limit=100,
    )
    return [_legacy_workflow_response_from_case(db, draft_case) for draft_case in draft_cases]


@app.get("/api/workflows/drafts/{draft_id}", response_model=WorkflowDraftResponse, tags=["workflows"])
def get_workflow_draft(draft_id: str, db: Session = Depends(get_db)):
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)
    if resource_type == "case":
        return _legacy_workflow_response_from_case(db, resource)
    return _workflow_draft_response(db, resource)


@app.patch("/api/workflows/drafts/{draft_id}", response_model=WorkflowDraftResponse, tags=["workflows"])
def update_workflow_draft(
    draft_id: str,
    body: WorkflowDraftUpdateRequest,
    db: Session = Depends(get_db),
):
    update_payload = body.model_dump(exclude_unset=True)
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)

    if resource_type == "case":
        next_payload = dict(resource.draft_payload or {})
        if "payload_json" in update_payload and update_payload["payload_json"] is not None:
            next_payload = dict(update_payload["payload_json"])
        if "uploaded_document_name" in update_payload:
            next_payload["_uploaded_document_name"] = update_payload["uploaded_document_name"]
        if "uploaded_document_text" in update_payload:
            next_payload["_uploaded_document_text"] = update_payload["uploaded_document_text"]
        if "extracted_fields_json" in update_payload:
            next_payload["_extracted_fields_json"] = update_payload["extracted_fields_json"]

        case_update: dict[str, object] = {
            "draft_payload": next_payload,
        }
        if "current_step" in update_payload and update_payload["current_step"] is not None:
            case_update["current_step"] = update_payload["current_step"]
        if "conversation_id" in update_payload:
            case_update["conversation_id"] = update_payload["conversation_id"]
        if "openclaw_session_id" in update_payload:
            case_update["openclaw_session_id"] = update_payload["openclaw_session_id"]
        if "status" in update_payload and update_payload["status"] is not None:
            case_update["status"] = update_payload["status"].value

        employee_name, employee_email = _coerce_case_draft_payload(
            resource.workflow_type or WorkflowType.onboarding.value,
            resource.requested_by_email,
            next_payload,
        )
        case_update["employee_name"] = employee_name
        case_update["employee_email"] = employee_email
        case_update["employee_department"] = next_payload.get("department")
        case_update["employee_job_title"] = next_payload.get("job_title")

        updated_case = crud.update_access_request(db, resource, case_update)
        return _legacy_workflow_response_from_case(db, updated_case)

    if "status" in update_payload and update_payload["status"] is not None:
        update_payload["status"] = update_payload["status"].value
    draft = crud.update_workflow_draft(db, resource, update_payload)
    return _workflow_draft_response(db, draft)


@app.post("/api/workflows/drafts/{draft_id}/submit", response_model=WorkflowDraftSubmitResponse, tags=["workflows"])
def submit_workflow_draft(draft_id: str, db: Session = Depends(get_db)):
    resource_type, resource = _resolve_workflow_draft_resource(db, draft_id)
    if resource_type == "case":
        draft_case = resource
        if draft_case.status != "draft":
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error="Only draft workflow cases can be submitted.",
            )

        try:
            case, notification_status, notification_message = _submit_access_request_draft(db, draft_case)
            return WorkflowDraftSubmitResponse(
                success=True,
                draft=_legacy_workflow_response_from_case(db, case),
                case=CaseResponse.model_validate(case),
                notification_status=notification_status,
                notification_message=notification_message,
                error=None,
            )
        except ValueError as exc:
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error=str(exc),
            )
        except Exception as exc:  # pragma: no cover - workflow submit safety
            return WorkflowDraftSubmitResponse(
                success=False,
                draft=_legacy_workflow_response_from_case(db, draft_case),
                case=None,
                notification_status=None,
                notification_message=None,
                error=f"Unable to submit this workflow right now: {exc}",
            )

    draft = resource
    if draft.status == "submitted" and draft.submitted_case_number:
        existing_case = crud.get_access_request(db, draft.submitted_case_number)
        return WorkflowDraftSubmitResponse(
            success=True,
            draft=_workflow_draft_response(db, draft),
            case=CaseResponse.model_validate(existing_case) if existing_case is not None else None,
            notification_status=None,
            notification_message=None,
            error=None,
        )

    try:
        case, notification_status, notification_message = _submit_workflow_case(db, draft)
        return WorkflowDraftSubmitResponse(
            success=True,
            draft=_workflow_draft_response(db, draft),
            case=CaseResponse.model_validate(case),
            notification_status=notification_status,
            notification_message=notification_message,
            error=None,
        )
    except ValueError as exc:
        return WorkflowDraftSubmitResponse(
            success=False,
            draft=_workflow_draft_response(db, draft),
            case=None,
            notification_status=None,
            notification_message=None,
            error=str(exc),
        )
    except Exception as exc:  # pragma: no cover - workflow submit safety
        return WorkflowDraftSubmitResponse(
            success=False,
            draft=_workflow_draft_response(db, draft),
            case=None,
            notification_status=None,
            notification_message=None,
            error=f"Unable to submit this workflow right now: {exc}",
        )


@app.post(
    "/api/agent/message",
    response_model=AgentResponseEnvelope,
    tags=["agent"],
    dependencies=[Depends(verify_skill_secret)],
)
async def agent_message(body: AgentMessageRequest, request: Request, db: Session = Depends(get_db)):
    _enforce_agent_rate_limit(request)
    orchestrator = IAMOrchestrator()
    # Temporary until Entra SSO session is enforced.
    user_email = body.user_email or settings.default_operator_email
    if not user_email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    try:
        cleaned_message = orchestrator.sanitize_input(body.message)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # PHASE 3: replace OPERATOR_EMAIL placeholder identity with JWT-extracted identity.
    session_id = body.session_id or f"hook:iam:{int(time.time())}"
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
        print(f"Agent relay failure: {type(exc).__name__}: {exc}")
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


app.include_router(tools_router)
app.include_router(access_reviews_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(dashboard_intelligence_router, prefix="/api")
app.include_router(pricing_router, prefix="/api")
app.include_router(soc_triage_router, prefix="/api")
app.include_router(placeholder_router("orchestrator"), prefix="/api/orchestrator", tags=["orchestrator"])
app.include_router(
    placeholder_router("access-intelligence"),
    prefix="/api/access-intelligence",
    tags=["access-intelligence"],
)

