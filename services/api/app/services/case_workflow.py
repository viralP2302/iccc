"""Shared case + workflow submission helpers.

These functions are used by both the cases router (draft -> pending promotion)
and the workflows router (draft submission), so they live in one place to avoid
the duplication that previously existed between the two submit paths in main.py.
Behavior is preserved verbatim from the original main.py implementation.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app import crud, jira_client, teams_client
from app.config import settings
from app.models import AccessRequest, WorkflowDraft
from app.schemas import WorkflowReviewSummaryResponse, WorkflowType
from app.services.workflow_support import summarize_access_package


def workflow_sla_hours(workflow_type: str, payload: dict) -> int:
    if workflow_type == WorkflowType.offboarding.value:
        return 4
    employee_type = str(payload.get("employee_type") or "").lower()
    if employee_type == "intern":
        return 24
    return 48


def workflow_priority(workflow_type: str, payload: dict) -> str:
    if workflow_type == WorkflowType.offboarding.value:
        return "critical"
    employee_type = str(payload.get("employee_type") or "").lower()
    if employee_type == "intern":
        return "high"
    return "medium"


def workflow_application_summary(requested_access: list[str], max_length: int = 255) -> str:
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


def send_approval_notifications(
    db: Session,
    *,
    case: AccessRequest,
    recipient_email: str,
    actor_email: str,
    actor_name: str | None,
    request: Request | None = None,
    apps: list[str] | None = None,
    action_type: str = "access",
    justification: str = "",
) -> tuple[str | None, str | None]:
    teams_sent, teams_message = teams_client.send_case_notification(
        recipient_email=recipient_email,
        case_number=case.case_number,
        notification_type="approval_requested",
        escalation=False,
        case=case,
        apps=apps,
        action_type=action_type,
        justification=justification,
        jira_url=case.jira_ticket_url or "",
    )
    teams_status = "sent" if teams_sent else "failed"
    crud.create_audit_log(
        db,
        {
            "actor_email": actor_email,
            "actor_name": actor_name,
            "action": "teams_notification",
            "source": "approvals",
            "resource": case.case_number,
            "details": teams_message,
            "ip_address": request.client.host if request and request.client else None,
            "status": teams_status,
        },
    )

    email_sent, email_message = teams_client.send_approval_email_notification(
        recipient_email=recipient_email,
        case_number=case.case_number,
        case=case,
        apps=apps,
        action_type=action_type,
        justification=justification,
        jira_url=case.jira_ticket_url or "",
    )
    email_status = "sent" if email_sent else ("disabled" if "disabled" in email_message.lower() else "failed")
    crud.create_audit_log(
        db,
        {
            "actor_email": actor_email,
            "actor_name": actor_name,
            "action": "email_notification",
            "source": "approvals",
            "resource": case.case_number,
            "details": email_message,
            "ip_address": request.client.host if request and request.client else None,
            "status": email_status,
        },
    )

    return teams_status, f"{teams_message}; {email_message}"


def workflow_review_summary(workflow_type: str, payload: dict) -> WorkflowReviewSummaryResponse:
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
        sla_hours=workflow_sla_hours(workflow_type, payload),
        risk_flags=list(dict.fromkeys(risk_flags)),
    )


def submit_access_request_draft(db: Session, draft_case: AccessRequest) -> tuple[AccessRequest, str | None, str | None]:
    payload = draft_case.draft_payload or {}
    workflow_type = draft_case.workflow_type or WorkflowType.onboarding.value
    review_summary = workflow_review_summary(workflow_type, payload)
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
    draft_case.priority = workflow_priority(workflow_type, payload)
    draft_case.workflow_payload_json = payload
    draft_case.employee_name = employee_name
    draft_case.employee_email = employee_email
    draft_case.employee_department = payload.get("department")
    draft_case.employee_job_title = payload.get("job_title")
    draft_case.application = workflow_application_summary(requested_access)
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
        notification_status, notification_message = send_approval_notifications(
            db,
            case=draft_case,
            recipient_email=assigned_to_email,
            actor_email=draft_case.requested_by_email,
            actor_name=draft_case.requested_by_name,
            apps=requested_access,
            action_type=request_type,
            justification=justification,
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": draft_case.requested_by_email,
            "actor_name": draft_case.requested_by_name,
            "action": "workflow_submitted",
            "source": "requests",
            "resource": draft_case.case_number,
            "details": f"{workflow_type} workflow submitted",
            "status": draft_case.status,
        },
    )
    return draft_case, notification_status, notification_message


def submit_workflow_case(db: Session, draft: WorkflowDraft) -> tuple[AccessRequest, str | None, str | None]:
    payload = draft.payload_json or {}
    workflow_type = draft.workflow_type
    review_summary = workflow_review_summary(workflow_type, payload)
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
            "application": workflow_application_summary(requested_access),
            "permission_level": permission_level,
            "duration_type": duration_type,
            "business_justification": justification,
            "requested_by_email": draft.user_email,
            "requested_by_name": settings.default_operator_name or draft.user_email,
            "priority": workflow_priority(workflow_type, payload),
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
        notification_status, notification_message = send_approval_notifications(
            db,
            case=request,
            recipient_email=assigned_to_email,
            actor_email=draft.user_email,
            actor_name=settings.default_operator_name or draft.user_email,
            apps=requested_access,
            action_type=request_type,
            justification=justification,
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": draft.user_email,
            "actor_name": settings.default_operator_name or draft.user_email,
            "action": "workflow_submitted",
            "source": "requests",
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
