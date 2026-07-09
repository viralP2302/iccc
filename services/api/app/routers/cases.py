from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app import crud, graph_client, jira_client, teams_client
from app.config import settings
from app.database import get_db
from app.services.case_workflow import send_approval_notifications, submit_access_request_draft
from app.tools import build_legacy_suggestions_response
from app.schemas import (
    CaseCreate,
    CaseResponse,
    CaseUpdate,
    StatusUpdate,
    SuggestionsResponse,
)


router = APIRouter(prefix="/api")


@router.get("/cases", response_model=list[CaseResponse], tags=["cases"])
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


@router.get("/cases/{case_number}", response_model=CaseResponse, tags=["cases"])
def get_case(case_number: str, db: Session = Depends(get_db)):
    case = crud.get_access_request(db, case_number)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return CaseResponse.model_validate(case)


@router.post("/cases", response_model=CaseResponse, status_code=201, tags=["cases"])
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
                "source": "requests",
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
        f"Requested by: {body.requested_by_name} ({body.requested_by_email})\n"
        f"Approver: {case.assigned_to_name or case.assigned_to_email or 'IAM Operations'}"
        f"{f' ({case.assigned_to_email})' if case.assigned_to_email else ''}"
    )
    ticket = jira_client.create_ticket(summary, description, priority=body.priority.capitalize())

    if ticket["key"]:
        case.jira_ticket_id = ticket["key"]
        case.jira_ticket_url = ticket["url"]
        db.commit()
        db.refresh(case)

        if case.assigned_to_email:
            send_approval_notifications(
                db,
                case=case,
                recipient_email=case.assigned_to_email,
                actor_email=body.requested_by_email,
                actor_name=body.requested_by_name,
                request=request,
                apps=[item.strip() for item in (case.application or "").split(",") if item.strip()],
                action_type=case.request_type,
                justification=business_justification or "",
            )
        else:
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
                    "source": "requests",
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
            "source": "requests",
            "resource": case.case_number,
            "details": f"{body.request_type} for {body.application}",
            "ip_address": request.client.host if request.client else None,
        },
    )
    return CaseResponse.model_validate(case)


@router.patch("/cases/{case_number}", response_model=CaseResponse, tags=["cases"])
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
        case, _, _ = submit_access_request_draft(db, case)
        return CaseResponse.model_validate(case)

    return CaseResponse.model_validate(case)


@router.patch("/cases/{case_number}/status", response_model=CaseResponse, tags=["cases"])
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


@router.get("/approvals", response_model=list[CaseResponse], tags=["approvals"])
def list_approvals(db: Session = Depends(get_db)):
    cases = crud.get_access_requests(db, status="pending", limit=50)
    return [CaseResponse.model_validate(case) for case in cases]


@router.patch("/approvals/{case_number}", response_model=CaseResponse, tags=["approvals"])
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


@router.get("/suggestions", response_model=SuggestionsResponse, tags=["cases"])
def get_suggestions(
    role: str = Query(default=""),
    department: str = Query(default=""),
    db: Session = Depends(get_db),
):
    return build_legacy_suggestions_response(db, role, department)
