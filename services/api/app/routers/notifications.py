from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import crud
from app.database import get_db
from app.models import AccessRequest
from app.schemas import NotificationFeedResponse, NotificationItemResponse


router = APIRouter(prefix="/api", tags=["notifications"])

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


@router.get("/notifications", response_model=NotificationFeedResponse)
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
