from __future__ import annotations

from datetime import date, datetime, time, timedelta
from math import ceil
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AccessRequest

router = APIRouter(prefix="/audit", tags=["audit"])

ActionType = Literal[
    "access_granted",
    "access_removed",
    "case_created",
    "case_approved",
    "case_rejected",
]
RiskLevel = Literal["high", "medium", "low"]
AuditStatus = Literal["success", "pending", "failed"]

PENDING_STATUSES = {"pending", "in_review", "submitted"}
SUCCESS_STATUSES = {"approved", "completed"}
UNSUPPORTED_ACTIONS = {"login", "policy_change"}


class AuditTimelineLog(BaseModel):
    id: str
    timestamp: datetime
    action_type: ActionType
    actor: str
    target_user: str
    resource: str
    case_number: str
    risk_level: RiskLevel
    status: AuditStatus
    details: str


class AuditLogsResponse(BaseModel):
    logs: list[AuditTimelineLog]
    total: int
    page: int
    page_size: int
    total_pages: int


class AuditStatsResponse(BaseModel):
    total_actions_today: int
    access_granted_today: int
    access_removed_today: int
    high_risk_events: int
    pending_reviews: int


def _parse_iso_date(value: str | None, end_of_day: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        parsed_date = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return datetime.combine(parsed_date, time.max if end_of_day else time.min)


def _event_timestamp(case: AccessRequest) -> datetime:
    if case.status in {*SUCCESS_STATUSES, "rejected"}:
        return case.updated_at or case.created_at
    return case.created_at


def _action_type(case: AccessRequest) -> ActionType:
    status = (case.status or "").lower()
    request_type = (case.request_type or "").lower()
    workflow_type = (case.workflow_type or "").lower()

    if status in PENDING_STATUSES:
        return "case_created"
    if status == "rejected":
        return "case_rejected"
    if status in SUCCESS_STATUSES and request_type == "add_access":
        return "access_granted"
    if status in SUCCESS_STATUSES and (request_type == "remove_access" or workflow_type == "offboarding"):
        return "access_removed"
    return "case_approved"


def _risk_level(case: AccessRequest) -> RiskLevel:
    status = (case.status or "").lower()
    if status == "rejected":
        return "high"
    if status in PENDING_STATUSES:
        return "medium"
    return "low"


def _audit_status(case: AccessRequest) -> AuditStatus:
    status = (case.status or "").lower()
    if status in SUCCESS_STATUSES:
        return "success"
    if status == "rejected":
        return "failed"
    return "pending"


def _resource(case: AccessRequest) -> str:
    return case.application or "Workflow package"


def _details(case: AccessRequest, action_type: ActionType) -> str:
    resource = _resource(case)
    target = case.employee_email
    case_number = case.case_number

    if action_type == "access_granted":
        return f"Access to {resource} granted for {target}"
    if action_type == "access_removed":
        return f"Access to {resource} removed for {target}"
    if action_type == "case_rejected":
        return f"Access request {case_number} rejected for {target}"
    if action_type == "case_approved":
        return f"Access request {case_number} approved for {target}"
    return f"New access request {case_number} created for {target}"


def _to_log(case: AccessRequest) -> AuditTimelineLog:
    action_type = _action_type(case)
    return AuditTimelineLog(
        id=str(case.id),
        timestamp=_event_timestamp(case),
        action_type=action_type,
        actor=case.assigned_to_email or case.requested_by_email or "System",
        target_user=case.employee_email,
        resource=_resource(case),
        case_number=case.case_number,
        risk_level=_risk_level(case),
        status=_audit_status(case),
        details=_details(case, action_type),
    )


def _base_query(db: Session):
    return db.query(AccessRequest).filter(AccessRequest.status != "draft")


def _filtered_logs(
    db: Session,
    search: str | None = None,
    action_type: str | None = None,
    risk_level: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[AuditTimelineLog]:
    if action_type in UNSUPPORTED_ACTIONS:
        return []

    query = _base_query(db)

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                AccessRequest.employee_name.ilike(pattern),
                AccessRequest.employee_email.ilike(pattern),
                AccessRequest.requested_by_email.ilike(pattern),
                AccessRequest.assigned_to_email.ilike(pattern),
                AccessRequest.application.ilike(pattern),
                AccessRequest.case_number.ilike(pattern),
                AccessRequest.request_type.ilike(pattern),
                AccessRequest.status.ilike(pattern),
            )
        )

    from_dt = _parse_iso_date(date_from)
    to_dt = _parse_iso_date(date_to, end_of_day=True)
    rows = query.order_by(AccessRequest.updated_at.desc(), AccessRequest.created_at.desc()).all()

    logs = [_to_log(row) for row in rows]
    if action_type:
        logs = [item for item in logs if item.action_type == action_type]
    if risk_level:
        logs = [item for item in logs if item.risk_level == risk_level]
    if from_dt:
        logs = [item for item in logs if item.timestamp >= from_dt]
    if to_dt:
        logs = [item for item in logs if item.timestamp <= to_dt]

    return sorted(logs, key=lambda item: item.timestamp, reverse=True)


@router.get("/logs", response_model=AuditLogsResponse)
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=1000),
    search: str | None = Query(default=None),
    action_type: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> AuditLogsResponse:
    page = max(1, page)
    page_size = min(max(1, page_size), 1000)
    logs = _filtered_logs(db, search, action_type, risk_level, date_from, date_to)
    total = len(logs)
    total_pages = max(1, ceil(total / page_size)) if total else 0
    start = (page - 1) * page_size
    end = start + page_size
    return AuditLogsResponse(
        logs=logs[start:end],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/stats", response_model=AuditStatsResponse)
def get_audit_stats(db: Session = Depends(get_db)) -> AuditStatsResponse:
    logs = _filtered_logs(db)
    today = datetime.utcnow().date()
    seven_days_ago = datetime.combine(today - timedelta(days=7), time.min)

    today_logs = [item for item in logs if item.timestamp.date() == today]
    return AuditStatsResponse(
        total_actions_today=len(today_logs),
        access_granted_today=sum(1 for item in today_logs if item.action_type == "access_granted"),
        access_removed_today=sum(1 for item in today_logs if item.action_type == "access_removed"),
        high_risk_events=sum(1 for item in logs if item.action_type == "case_rejected" and item.timestamp >= seven_days_ago),
        pending_reviews=sum(1 for item in logs if item.status == "pending"),
    )
