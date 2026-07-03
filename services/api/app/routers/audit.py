from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from math import ceil
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog

router = APIRouter(prefix="/audit", tags=["audit"])

# Coarse categories used for the timeline badge/dot + the action filter. Real
# audit rows carry a free-form `action`; we bucket them for display.
ActionCategory = Literal[
    "access_granted",
    "access_removed",
    "case_created",
    "case_approved",
    "case_rejected",
    "notification",
    "config_change",
    "other",
]
RiskLevel = Literal["high", "medium", "low"]
AuditStatus = Literal["success", "pending", "failed"]

# Looks like a case number, e.g. EASYO-123 (used to link back to the case page).
_CASE_RE = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")

_FAILED_STATUSES = {"failed", "error", "rejected"}
_PENDING_STATUSES = {"pending", "in_review", "submitted", "building"}


class AuditTimelineLog(BaseModel):
    id: str
    timestamp: datetime
    source: str
    action: str
    action_type: ActionCategory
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
    # source -> count over the whole (unfiltered) trail, powers the source filter
    sources: dict[str, int] = {}


def _parse_iso_date(value: str | None, end_of_day: bool = False) -> datetime | None:
    if not value:
        return None
    try:
        parsed_date = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return datetime.combine(parsed_date, time.max if end_of_day else time.min)


def _categorize(action: str) -> ActionCategory:
    a = (action or "").lower()
    if "reject" in a:
        return "case_rejected"
    if "approve" in a:
        return "case_approved"
    if "remove" in a or "offboard" in a or "revoke" in a or "delete" in a:
        return "access_removed"
    if "grant" in a or "provision" in a or "add_access" in a or "assigned" in a:
        return "access_granted"
    if "created" in a or "create" in a or "request" in a or "submitted" in a:
        return "case_created"
    if "notif" in a or "reminder" in a or "email" in a or "teams" in a or "anomaly" in a or "alert" in a:
        return "notification"
    if "updated" in a or "update" in a or "rule" in a or "config" in a or "tag" in a:
        return "config_change"
    return "other"


def _risk_level(log: AuditLog, category: ActionCategory) -> RiskLevel:
    status = (log.status or "").lower()
    if status in _FAILED_STATUSES or category == "case_rejected":
        return "high"
    if status in _PENDING_STATUSES:
        return "medium"
    return "low"


def _audit_status(log: AuditLog) -> AuditStatus:
    status = (log.status or "").lower()
    if status in _FAILED_STATUSES:
        return "failed"
    if status in _PENDING_STATUSES:
        return "pending"
    return "success"


def _case_number(resource: str | None) -> str:
    resource = (resource or "").strip()
    return resource if _CASE_RE.match(resource) else ""


def _to_log(log: AuditLog) -> AuditTimelineLog:
    category = _categorize(log.action)
    resource = log.resource or ""
    case_number = _case_number(resource)
    return AuditTimelineLog(
        id=str(log.id),
        timestamp=log.timestamp,
        source=log.source or "system",
        action=log.action or "",
        action_type=category,
        actor=log.actor_name or log.actor_email or "System",
        target_user="",
        resource="" if case_number else resource,
        case_number=case_number,
        risk_level=_risk_level(log, category),
        status=_audit_status(log),
        details=log.details or log.action or "",
    )


def _filtered_query(
    db: Session,
    search: str | None = None,
    action_type: str | None = None,
    source: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
):
    query = db.query(AuditLog)

    if source:
        query = query.filter(AuditLog.source == source)

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                AuditLog.actor_name.ilike(pattern),
                AuditLog.actor_email.ilike(pattern),
                AuditLog.action.ilike(pattern),
                AuditLog.resource.ilike(pattern),
                AuditLog.details.ilike(pattern),
                AuditLog.source.ilike(pattern),
            )
        )

    from_dt = _parse_iso_date(date_from)
    if from_dt:
        query = query.filter(AuditLog.timestamp >= from_dt)
    to_dt = _parse_iso_date(date_to, end_of_day=True)
    if to_dt:
        query = query.filter(AuditLog.timestamp <= to_dt)

    return query.order_by(AuditLog.timestamp.desc())


@router.get("/logs", response_model=AuditLogsResponse)
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=1000),
    search: str | None = Query(default=None),
    action_type: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    source: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> AuditLogsResponse:
    page = max(1, page)
    page_size = min(max(1, page_size), 1000)

    query = _filtered_query(db, search, action_type, source, date_from, date_to)
    rows = query.all()
    logs = [_to_log(row) for row in rows]

    # action_type / risk_level are derived, so filter them post-mapping.
    if action_type:
        logs = [item for item in logs if item.action_type == action_type]
    if risk_level:
        logs = [item for item in logs if item.risk_level == risk_level]

    total = len(logs)
    total_pages = max(1, ceil(total / page_size)) if total else 0
    start = (page - 1) * page_size
    return AuditLogsResponse(
        logs=logs[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/stats", response_model=AuditStatsResponse)
def get_audit_stats(db: Session = Depends(get_db)) -> AuditStatsResponse:
    rows = db.query(AuditLog).all()
    logs = [_to_log(row) for row in rows]

    today = datetime.utcnow().date()
    seven_days_ago = datetime.combine(today - timedelta(days=7), time.min)
    today_logs = [item for item in logs if item.timestamp.date() == today]

    source_counts = dict(
        db.query(AuditLog.source, func.count()).group_by(AuditLog.source).all()
    )
    sources = {(src or "system"): count for src, count in source_counts.items()}

    return AuditStatsResponse(
        total_actions_today=len(today_logs),
        access_granted_today=sum(1 for i in today_logs if i.action_type == "access_granted"),
        access_removed_today=sum(1 for i in today_logs if i.action_type == "access_removed"),
        high_risk_events=sum(1 for i in logs if i.risk_level == "high" and i.timestamp >= seven_days_ago),
        pending_reviews=sum(1 for i in logs if i.status == "pending"),
        sources=sources,
    )
