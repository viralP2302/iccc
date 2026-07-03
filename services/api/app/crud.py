from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models import AccessRequest, AccessTemplate, AuditLog, ChatMessage, Conversation, User, WorkflowDraft

QUESTION_NOISE_WORDS = {
    "ok",
    "okay",
    "thanks",
    "thank you",
    "cool",
    "sure",
    "yes",
    "yep",
    "no",
    "nah",
    "hi",
    "hello",
    "done",
}


def _normalize_prompt_text(value: str) -> str:
    normalized = re.sub(r"\s+", " ", value.strip().lower())
    normalized = re.sub(r"[\s\.\,\!\?\;\:]+$", "", normalized)
    return normalized


def _is_noise_prompt(value: str) -> bool:
    if not value:
        return True
    if value in QUESTION_NOISE_WORDS:
        return True
    if len(value.split()) == 1 and len(value) <= 3:
        return True
    return False


def _next_case_number(db: Session) -> str:
    existing_case_numbers = db.query(AccessRequest.case_number).all()
    max_suffix = 140

    for (case_number,) in existing_case_numbers:
        try:
            suffix = int(case_number.split("-")[-1])
        except (AttributeError, ValueError):
            continue
        max_suffix = max(max_suffix, suffix)

    return f"EASYO-{max_suffix + 1}"


def _next_conversation_public_id(db: Session) -> int:
    current_max = db.query(func.max(Conversation.public_id)).scalar()
    return int(current_max or 0) + 1


def _sla_due_at(priority: str) -> datetime:
    priority_map = {
        "critical": timedelta(hours=4),
        "high": timedelta(hours=24),
        "medium": timedelta(hours=48),
        "low": timedelta(hours=72),
    }
    return datetime.utcnow() + priority_map.get(priority.lower(), timedelta(hours=48))


def get_access_requests(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    status: str | None = None,
    priority: str | None = None,
    search: str | None = None,
    requester: str | None = None,
    employee_email: str | None = None,
    workflow_type: str | None = None,
) -> list[AccessRequest]:
    query = db.query(AccessRequest)

    if status:
        statuses = [value.strip() for value in status.split(",") if value.strip()]
        if statuses:
            query = query.filter(AccessRequest.status.in_(statuses))
    elif not requester and not workflow_type and not employee_email:
        query = query.filter(AccessRequest.status != "draft")
    if priority:
        query = query.filter(AccessRequest.priority == priority)
    if requester:
        query = query.filter(AccessRequest.requested_by_email == requester)
    if employee_email:
        query = query.filter(AccessRequest.employee_email == employee_email)
    if workflow_type:
        query = query.filter(AccessRequest.workflow_type == workflow_type)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                AccessRequest.case_number.ilike(pattern),
                AccessRequest.employee_name.ilike(pattern),
                AccessRequest.employee_email.ilike(pattern),
                AccessRequest.application.ilike(pattern),
            )
        )

    return query.order_by(AccessRequest.created_at.desc()).offset(skip).limit(limit).all()


def get_access_request(db: Session, case_number: str) -> AccessRequest | None:
    return db.query(AccessRequest).filter(AccessRequest.case_number == case_number).first()


def create_access_request(db: Session, data: dict) -> AccessRequest:
    payload = dict(data)
    payload.setdefault("status", "pending")
    payload.setdefault("priority", "medium")
    payload.setdefault("openclaw_session_id", None)
    payload.setdefault("conversation_id", None)
    payload.setdefault("case_number", _next_case_number(db))
    payload.setdefault("current_step", 1)
    payload.setdefault("draft_payload", None)
    if payload["status"] == "draft":
        payload.setdefault("sla_due_at", None)
        payload.setdefault("workflow_payload_json", None)
        payload.setdefault("application", None)
        payload.setdefault("permission_level", None)
        payload.setdefault("business_justification", None)
    else:
        payload.setdefault("sla_due_at", _sla_due_at(payload["priority"]))
    if payload["conversation_id"] is not None:
        resolved_conversation = resolve_conversation(db, payload["conversation_id"])
        payload["conversation_id"] = resolved_conversation.id if resolved_conversation is not None else None
    if payload["conversation_id"] is None and payload.get("openclaw_session_id"):
        conversation = (
            db.query(Conversation)
            .filter(Conversation.openclaw_session_id == payload["openclaw_session_id"])
            .order_by(Conversation.updated_at.desc())
            .first()
        )
        if conversation is not None:
            payload["conversation_id"] = conversation.id
    request = AccessRequest(**payload)
    db.add(request)
    db.commit()
    db.refresh(request)
    return request


def update_access_request(db: Session, request: AccessRequest, data: dict) -> AccessRequest:
    payload = dict(data)
    if "conversation_id" in payload:
        conversation = resolve_conversation(db, payload["conversation_id"])
        payload["conversation_id"] = conversation.id if conversation is not None else None

    for key, value in payload.items():
        if value is None and key not in {
            "conversation_id",
            "workflow_payload_json",
            "draft_payload",
            "application",
            "permission_level",
            "business_justification",
            "employee_department",
            "employee_job_title",
            "assigned_to_email",
            "assigned_to_name",
            "rejection_reason",
            "access_expiry",
        }:
            continue
        setattr(request, key, value)

    if payload.get("priority"):
        request.sla_due_at = _sla_due_at(request.priority)
    request.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(request)
    return request


def update_access_request_status(
    db: Session,
    case_number: str,
    action: str,
    actor_email: str,
    actor_name: str,
    notes: str | None = None,
    assigned_to_email: str | None = None,
    assigned_to_name: str | None = None,
) -> AccessRequest | None:
    request = get_access_request(db, case_number)
    if request is None:
        return None

    now = datetime.utcnow()
    normalized_action = action.lower()

    if normalized_action == "approve":
        request.status = "approved"
        request.approved_by_email = actor_email
        request.completed_at = now
    elif normalized_action == "reject":
        request.status = "rejected"
        request.rejection_reason = notes
        request.completed_at = now
    elif normalized_action == "assign":
        request.status = "in_review"
        request.assigned_to_email = assigned_to_email or actor_email
        request.assigned_to_name = assigned_to_name or actor_name
    elif normalized_action in {"completed", "in_review", "pending"}:
        request.status = normalized_action
        if normalized_action == "completed":
            request.completed_at = now
    else:
        request.status = normalized_action

    request.updated_at = now
    request.sla_breached = bool(request.sla_due_at and request.sla_due_at < now and request.status not in {"approved", "rejected", "completed"})

    db.commit()
    db.refresh(request)

    log_action = {
        "approve": "approved",
        "reject": "rejected",
        "assign": "assigned",
    }.get(normalized_action, "status_updated")

    create_audit_log(
        db,
        {
            "actor_email": actor_email,
            "actor_name": actor_name,
            "action": log_action,
            "source": "approvals",
            "resource": case_number,
            "details": notes or f"Status changed to {request.status}",
        },
    )

    return request


def get_dashboard_stats(db: Session) -> dict[str, int]:
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    total = db.query(func.count(AccessRequest.id)).filter(AccessRequest.status != "draft").scalar() or 0
    pending = db.query(func.count(AccessRequest.id)).filter(AccessRequest.status == "pending").scalar() or 0
    approved_today = (
        db.query(func.count(AccessRequest.id))
        .filter(
            AccessRequest.status == "approved",
            func.date(AccessRequest.updated_at) == date.today(),
        )
        .scalar()
        or 0
    )
    breaches = (
        db.query(func.count(AccessRequest.id))
        .filter(AccessRequest.status != "draft", AccessRequest.sla_breached.is_(True))
        .scalar()
        or 0
    )
    onboarded_30d = (
        db.query(func.count(AccessRequest.id))
        .filter(
            AccessRequest.request_type == "add_access",
            AccessRequest.status.in_(("approved", "completed")),
            AccessRequest.created_at >= thirty_days_ago,
        )
        .scalar()
        or 0
    )
    offboarded_30d = (
        db.query(func.count(AccessRequest.id))
        .filter(
            AccessRequest.request_type == "remove_access",
            AccessRequest.status.in_(("approved", "completed")),
            AccessRequest.created_at >= thirty_days_ago,
        )
        .scalar()
        or 0
    )
    return {
        "total_requests": total,
        "pending_count": pending,
        "approved_today": approved_today,
        "sla_breaches": breaches,
        "onboarded_30d": onboarded_30d,
        "offboarded_30d": offboarded_30d,
    }


def get_audit_logs(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    actor: str | None = None,
    action: str | None = None,
) -> list[AuditLog]:
    query = db.query(AuditLog)
    if actor:
        query = query.filter(AuditLog.actor_name.ilike(f"%{actor}%"))
    if action and action != "all":
        query = query.filter(AuditLog.action == action)

    return query.order_by(AuditLog.timestamp.desc()).offset(skip).limit(limit).all()


def create_audit_log(db: Session, data: dict) -> AuditLog:
    data.setdefault("source", "system")
    log = AuditLog(**data)
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def upsert_user(db: Session, graph_data: dict) -> User:
    email = graph_data.get("email")
    user = db.query(User).filter(User.email == email).first()

    if user is None:
        user = User(
            entra_id=graph_data.get("id"),
            display_name=graph_data.get("display_name") or graph_data.get("displayName") or email,
            email=email,
            job_title=graph_data.get("job_title") or graph_data.get("jobTitle"),
            department=graph_data.get("department"),
            office_location=graph_data.get("office_location") or graph_data.get("officeLocation"),
            phone=graph_data.get("phone"),
        )
        db.add(user)
    else:
        user.display_name = graph_data.get("display_name") or graph_data.get("displayName") or user.display_name
        user.job_title = graph_data.get("job_title") or graph_data.get("jobTitle") or user.job_title
        user.department = graph_data.get("department", user.department)
        user.office_location = graph_data.get("office_location") or graph_data.get("officeLocation") or user.office_location
        user.phone = graph_data.get("phone") or user.phone
        user.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(user)
    return user


def create_conversation(db: Session, session_id: str, user_email: str | None, intent: str | None) -> Conversation:
    conversation = Conversation(
        public_id=_next_conversation_public_id(db),
        openclaw_session_id=session_id,
        user_email=user_email,
        intent=intent,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def get_conversation(db: Session, conversation_id: UUID) -> Conversation | None:
    return db.query(Conversation).filter(Conversation.id == conversation_id).first()


def get_conversation_by_public_id(db: Session, conversation_public_id: int) -> Conversation | None:
    return db.query(Conversation).filter(Conversation.public_id == conversation_public_id).first()


def resolve_conversation(
    db: Session,
    conversation_ref: int | str | UUID | None,
) -> Conversation | None:
    if conversation_ref is None:
        return None

    if isinstance(conversation_ref, int):
        return get_conversation_by_public_id(db, conversation_ref)

    if isinstance(conversation_ref, UUID):
        return get_conversation(db, conversation_ref)

    value = str(conversation_ref).strip()
    if not value:
        return None

    if value.isdigit():
        return get_conversation_by_public_id(db, int(value))

    try:
        return get_conversation(db, UUID(value))
    except ValueError:
        return None


def get_conversations(db: Session, user_email: str | None = None, limit: int = 20) -> list[Conversation]:
    query = db.query(Conversation)
    if user_email:
        query = query.filter(Conversation.user_email == user_email)
    return query.order_by(Conversation.updated_at.desc()).limit(limit).all()


def create_chat_message(
    db: Session,
    conversation_id: UUID,
    role: str,
    content: str,
    case_number: str | None = None,
) -> ChatMessage:
    message = ChatMessage(
        conversation_id=conversation_id,
        role=role,
        content=content,
        case_number=case_number,
    )
    db.add(message)
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if conversation is not None:
        conversation.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(message)
    return message


def get_conversation_messages(db: Session, conversation_id: UUID) -> list[ChatMessage]:
    return (
        db.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )


def get_conversation_prompt_suggestions(
    db: Session,
    conversation_id: UUID,
    limit: int = 3,
) -> dict[str, list[str] | str | None]:
    conversation = get_conversation(db, conversation_id)
    public_id = conversation.public_id if conversation is not None else None
    message_rows = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.conversation_id == conversation_id,
            ChatMessage.role == "user",
        )
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    grouped: dict[str, dict[str, object]] = {}
    for message in message_rows:
        original = message.content.strip()
        normalized = _normalize_prompt_text(original)
        if _is_noise_prompt(normalized):
            continue

        entry = grouped.setdefault(
            normalized,
            {
                "count": 0,
                "display": original,
                "latest": message.created_at,
            },
        )
        entry["count"] = int(entry["count"]) + 1
        entry["display"] = original
        entry["latest"] = message.created_at

    if not grouped:
        return {"conversation_id": public_id, "suggestions": [], "based_on": None}

    repeated = sorted(
        (
            {
                "display": str(data["display"]),
                "count": int(data["count"]),
                "latest": data["latest"],
            }
            for data in grouped.values()
            if int(data["count"]) > 1
        ),
        key=lambda item: (item["count"], item["latest"]),
        reverse=True,
    )

    if repeated:
        suggestions = [item["display"] for item in repeated[:limit]]
        return {
            "conversation_id": public_id,
            "suggestions": suggestions,
            "based_on": "repeated",
        }

    recents = sorted(
        (
            {
                "display": str(data["display"]),
                "latest": data["latest"],
            }
            for data in grouped.values()
        ),
        key=lambda item: item["latest"],
        reverse=True,
    )
    suggestions = [item["display"] for item in recents[:limit]]
    return {
        "conversation_id": public_id,
        "suggestions": suggestions,
        "based_on": "recent",
    }


def delete_conversation(db: Session, conversation_id: UUID) -> Conversation | None:
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        return None

    db.query(AccessRequest).filter(AccessRequest.conversation_id == conversation_id).update(
        {AccessRequest.conversation_id: None},
        synchronize_session=False,
    )
    db.query(ChatMessage).filter(ChatMessage.conversation_id == conversation_id).delete(
        synchronize_session=False,
    )
    db.delete(conversation)
    db.commit()
    return conversation


def get_workflow_draft(db: Session, draft_id: UUID) -> WorkflowDraft | None:
    return db.query(WorkflowDraft).filter(WorkflowDraft.id == draft_id).first()


def list_workflow_drafts(
    db: Session,
    *,
    workflow_type: str | None = None,
    user_email: str | None = None,
    limit: int = 20,
) -> list[WorkflowDraft]:
    query = db.query(WorkflowDraft)
    if workflow_type:
        query = query.filter(WorkflowDraft.workflow_type == workflow_type)
    if user_email:
        query = query.filter(WorkflowDraft.user_email == user_email)
    return query.order_by(WorkflowDraft.updated_at.desc()).limit(limit).all()


def create_workflow_draft(db: Session, data: dict) -> WorkflowDraft:
    payload = dict(data)
    payload.setdefault("status", "draft")
    payload.setdefault("current_step", 1)
    payload.setdefault("payload_json", {})
    payload.setdefault("extracted_fields_json", None)
    payload.setdefault("uploaded_document_name", None)
    payload.setdefault("uploaded_document_text", None)
    payload.setdefault("submitted_case_number", None)

    if payload.get("conversation_id") is not None:
        conversation = resolve_conversation(db, payload["conversation_id"])
        payload["conversation_id"] = conversation.id if conversation is not None else None

    draft = WorkflowDraft(**payload)
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return draft


def update_workflow_draft(db: Session, draft: WorkflowDraft, data: dict) -> WorkflowDraft:
    payload = dict(data)
    if "conversation_id" in payload:
        conversation = resolve_conversation(db, payload["conversation_id"])
        payload["conversation_id"] = conversation.id if conversation is not None else None

    for key, value in payload.items():
        if value is None and key not in {"conversation_id", "uploaded_document_name", "uploaded_document_text", "extracted_fields_json"}:
            continue
        setattr(draft, key, value)
    draft.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(draft)
    return draft


def workflow_departments(db: Session) -> list[str]:
    values = set()
    for (department,) in db.query(User.department).filter(User.department.isnot(None)).all():
        if department:
            values.add(department.strip())
    for (department,) in db.query(AccessRequest.employee_department).filter(AccessRequest.employee_department.isnot(None)).all():
        if department:
            values.add(department.strip())
    return sorted(values)


def workflow_office_locations(db: Session) -> list[str]:
    values = set()
    for (office_location,) in db.query(User.office_location).filter(User.office_location.isnot(None)).all():
        if office_location:
            values.add(office_location.strip())
    return sorted(values)


def find_access_template(
    db: Session,
    *,
    department: str,
    business_unit: str,
    role: str,
) -> AccessTemplate | None:
    normalized_department = department.strip()
    normalized_business_unit = business_unit.strip() or "Any"
    normalized_role = role.strip().lower()
    if not normalized_department or not normalized_role:
        return None

    candidates = (
        db.query(AccessTemplate)
        .filter(
            AccessTemplate.department == normalized_department,
            AccessTemplate.business_unit.in_([normalized_business_unit, "Any"]),
        )
        .all()
    )
    exact_unit = [item for item in candidates if item.business_unit == normalized_business_unit]
    fallback_unit = [item for item in candidates if item.business_unit == "Any"]

    def rank(items: list[AccessTemplate]) -> AccessTemplate | None:
        keyword_matches = [
            item
            for item in items
            if item.role_keyword != "Any" and item.role_keyword.lower() in normalized_role
        ]
        if keyword_matches:
            return max(keyword_matches, key=lambda item: len(item.role_keyword))
        any_match = next((item for item in items if item.role_keyword == "Any"), None)
        return any_match

    return rank(exact_unit) or rank(fallback_unit)
