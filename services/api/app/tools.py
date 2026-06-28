from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
import math
import re
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud, graph_client, jira_client, teams_client
from app.config import settings
from app.database import get_db
from app.models import AccessRequest, AuditLog, Conversation
from app.services.soc_triage_service import (
    SocActor,
    get_alert_or_404 as soc_get_alert_or_404,
    list_alerts as soc_list_alerts,
    record_decision as soc_record_decision,
    similar_alerts as soc_similar_alerts,
)
from app.services.cost_intelligence_service import build_user_cost_profile
from app.schemas import (
    MCPToolDefinition,
    SuggestionItemResponse,
    SuggestionsResponse,
    ToolApprovalActionRequest,
    ToolApprovalActionResponse,
    ToolCaseStatusCard,
    ToolCaseStatusResponseV2,
    ToolCreateCaseRequest,
    ToolCreateCaseResponse,
    ToolDashboardStatsResponse,
    ToolDeviceItem,
    ToolEntitlementsResponse,
    ToolLicenceItem,
    ToolNotifyRequestV2,
    ToolNotifyResponseV2,
    ToolSearchUserResponse,
    ToolSuggestionsCard,
    ToolSuggestionsResponseV2,
    ToolUserMatch,
)

router = APIRouter(prefix="/api/tools", tags=["tools"])


MCP_TOOLS: list[MCPToolDefinition] = [
    MCPToolDefinition(
        name="search-user",
        description="Search the organisation directory for a user by name or email. Supports fuzzy and partial matching.",
        inputSchema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Name or email to search. Min 2 chars."},
            },
            "required": ["q"],
        },
    ),
    MCPToolDefinition(
        name="get-entitlements",
        description="Get assigned apps, licences, groups, devices, and estimated monthly cost for a confirmed user.",
        inputSchema={
            "type": "object",
            "properties": {
                "upn": {"type": "string", "description": "Full user principal name."},
            },
            "required": ["upn"],
        },
    ),
    MCPToolDefinition(
        name="create-case",
        description="Create an IAM access request case after identity is confirmed.",
        inputSchema={
            "type": "object",
            "properties": {
                "target_upn": {"type": "string"},
                "target_name": {"type": "string"},
                "apps": {"type": "array", "items": {"type": "string"}},
                "action_type": {"type": "string", "enum": ["add_access", "remove_access"]},
                "requester_email": {"type": "string"},
                "justification": {"type": "string"},
                "priority": {"type": "string", "enum": ["normal", "high", "critical"]},
                "assigned_to_email": {"type": "string"},
                "assigned_to_name": {"type": "string"},
                "conversation_id": {"type": "integer"},
                "openclaw_session_id": {"type": "string"},
            },
            "required": ["target_upn", "target_name", "apps", "action_type", "requester_email", "justification"],
        },
    ),
    MCPToolDefinition(
        name="approve-case",
        description="Approve a pending access request case.",
        inputSchema={
            "type": "object",
            "properties": {
                "case_number": {"type": "string"},
                "approver_email": {"type": "string"},
                "approver_name": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["case_number", "approver_email"],
        },
    ),
    MCPToolDefinition(
        name="reject-case",
        description="Reject a pending access request case.",
        inputSchema={
            "type": "object",
            "properties": {
                "case_number": {"type": "string"},
                "approver_email": {"type": "string"},
                "approver_name": {"type": "string"},
                "reason": {"type": "string", "minLength": 10},
            },
            "required": ["case_number", "approver_email", "reason"],
        },
    ),
    MCPToolDefinition(
        name="case-status",
        description="Get full status and detail for an access request case.",
        inputSchema={
            "type": "object",
            "properties": {
                "case_number": {"type": "string"},
            },
            "required": ["case_number"],
        },
    ),
    MCPToolDefinition(
        name="dashboard-stats",
        description="Get the current IAM dashboard statistics.",
        inputSchema={"type": "object", "properties": {}},
    ),
    MCPToolDefinition(
        name="get-suggestions",
        description="Get suggested apps for a given role and department.",
        inputSchema={
            "type": "object",
            "properties": {
                "role": {"type": "string"},
                "department": {"type": "string"},
            },
            "required": ["role", "department"],
        },
    ),
    MCPToolDefinition(
        name="notify",
        description="Send a Teams notification for approvals, reminders, escalations, or resolution.",
        inputSchema={
            "type": "object",
            "properties": {
                "recipient_email": {"type": "string"},
                "case_number": {"type": "string"},
                "notification_type": {
                    "type": "string",
                    "enum": ["approval_requested", "sla_reminder", "escalation", "case_resolved"],
                },
                "escalation": {"type": "boolean"},
            },
            "required": ["recipient_email", "case_number", "notification_type"],
        },
    ),
    MCPToolDefinition(
        name="soc-list-alerts",
        description="List tenant-scoped SOC alerts from local Sentinel triage memory.",
        inputSchema={
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string"},
                "severity": {"type": "string"},
                "rule": {"type": "string"},
                "entity": {"type": "string"},
                "decision": {"type": "string"},
            },
            "required": ["tenant_id"],
        },
    ),
    MCPToolDefinition(
        name="soc-similar-alerts",
        description="Return similar historical SOC alerts and prior analyst closure memory for a confirmed alert id.",
        inputSchema={
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string"},
                "alert_id": {"type": "string"},
            },
            "required": ["tenant_id", "alert_id"],
        },
    ),
    MCPToolDefinition(
        name="soc-record-decision",
        description="Record the human SOC analyst's local decision. This never writes back to Sentinel.",
        inputSchema={
            "type": "object",
            "properties": {
                "tenant_id": {"type": "string"},
                "alert_id": {"type": "string"},
                "analyst_email": {"type": "string"},
                "decision": {"type": "string", "enum": ["false_positive", "benign_positive", "true_positive", "escalate"]},
                "notes": {"type": "string"},
                "triage_run_id": {"type": "string"},
            },
            "required": ["tenant_id", "alert_id", "analyst_email", "decision"],
        },
    ),
]


def _requester_name(user_email: str) -> str:
    local_part = user_email.split("@", 1)[0]
    return local_part.replace(".", " ").replace("_", " ").title()


def _normalize_priority(priority: str) -> str:
    lowered = priority.lower().strip()
    if lowered == "normal":
        return "medium"
    return lowered or "medium"


def _tool_error_message(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Graph request failed: {exc.response.status_code} {exc.response.reason_phrase}"
    return str(exc)


def _split_apps(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _conversation_public_id(db: Session, conversation_uuid) -> int | None:
    if conversation_uuid is None:
        return None
    conversation = crud.get_conversation(db, conversation_uuid)
    return conversation.public_id if conversation is not None else None


def _case_status_card(case: AccessRequest, db: Session) -> ToolCaseStatusCard:
    apps_requested = _split_apps(case.application) or [case.application]
    return ToolCaseStatusCard(
        case_number=case.case_number,
        target_name=case.employee_name,
        target_upn=case.employee_email,
        apps_requested=apps_requested,
        action_type=case.request_type,
        status=case.status,
        requester=case.requested_by_email,
        approver=case.assigned_to_email or case.approved_by_email,
        priority=case.priority,
        jira_key=case.jira_ticket_id,
        jira_url=case.jira_ticket_url,
        created_at=case.created_at.isoformat(),
        sla_deadline=case.sla_due_at.isoformat() if case.sla_due_at else None,
    )


def _build_suggestions_payload(db: Session, role: str, department: str) -> dict[str, Any]:
    query = db.query(
        AccessRequest.application,
        AccessRequest.permission_level,
        func.count(AccessRequest.id).label("cnt"),
    ).filter(
        AccessRequest.status.in_(["approved", "completed"]),
        AccessRequest.request_type == "add_access",
    )
    if role:
        query = query.filter(AccessRequest.employee_job_title.ilike(f"%{role}%"))
    if department:
        query = query.filter(AccessRequest.employee_department.ilike(f"%{department}%"))

    rows = (
        query.group_by(AccessRequest.application, AccessRequest.permission_level)
        .order_by(func.count(AccessRequest.id).desc())
        .limit(8)
        .all()
    )

    total_query = db.query(func.count(func.distinct(AccessRequest.employee_email))).filter(
        AccessRequest.status.in_(["approved", "completed"]),
        AccessRequest.request_type == "add_access",
    )
    if role:
        total_query = total_query.filter(AccessRequest.employee_job_title.ilike(f"%{role}%"))
    if department:
        total_query = total_query.filter(AccessRequest.employee_department.ilike(f"%{department}%"))
    total_count = total_query.scalar() or 1

    defaults = {
        "engineer": [("GitHub Enterprise", 95), ("Jira Cloud", 90), ("Slack", 100), ("AWS", 60)],
        "developer": [("GitHub Enterprise", 95), ("Jira Cloud", 90), ("Slack", 100)],
        "marketing": [("Slack", 100), ("Adobe Creative Cloud", 85), ("Zoom", 75), ("Salesforce", 60)],
        "finance": [("NetSuite", 90), ("Slack", 100), ("Zoom", 70), ("SAP", 65)],
        "sales": [("Salesforce", 95), ("Slack", 100), ("Zoom", 80)],
        "manager": [("Slack", 100), ("Zoom", 85), ("Jira Cloud", 60), ("Salesforce", 55)],
        "hr": [("Workday", 90), ("Slack", 100), ("Zoom", 75)],
        "intern": [("Slack", 100), ("Jira Cloud", 85), ("GitHub Enterprise", 70), ("Zoom", 80)],
    }

    suggested_apps: list[str] = []
    peer_adoption_pct: dict[str, int] = {}
    if rows:
        for application, _permission_level, count in rows:
            suggested_apps.append(application)
            peer_adoption_pct[application] = min(round((count / total_count) * 100), 100)
    else:
        role_lower = role.lower()
        department_lower = department.lower()
        matched = None
        for key, apps in defaults.items():
            if key in role_lower or key in department_lower:
                matched = apps
                break
        if matched is None:
            matched = [("Slack", 100), ("Zoom", 80), ("Jira Cloud", 70)]
        for application, pct in matched:
            suggested_apps.append(application)
            peer_adoption_pct[application] = pct

    return {
        "role": role,
        "department": department,
        "suggested_apps": suggested_apps,
        "peer_adoption_pct": peer_adoption_pct,
    }


def build_legacy_suggestions_response(db: Session, role: str, department: str) -> SuggestionsResponse:
    payload = _build_suggestions_payload(db, role, department)
    suggestions = [
        SuggestionItemResponse(
            application=application,
            permission_level="Recommended",
            frequency_count=0,
            frequency_pct=payload["peer_adoption_pct"].get(application, 0),
            confidence="default",
        )
        for application in payload["suggested_apps"]
    ]
    return SuggestionsResponse(
        role=role,
        department=department,
        suggestions=suggestions,
        based_on_db=False,
        total_similar_employees=0,
    )


def search_user_tool_logic(db: Session, q: str) -> ToolSearchUserResponse:
    cleaned = re.sub(r"\s+", " ", q).strip()
    if len(cleaned) < 2:
        raise HTTPException(status_code=400, detail="Query must be at least 2 characters long.")

    token_hits: dict[str, set[str]] = defaultdict(set)
    best_result: dict[str, dict[str, Any]] = {}
    tokens = [token for token in cleaned.split(" ") if token]

    def add_results(results: list[dict], source_token: str | None) -> None:
        for result in results:
            upn = (result.get("email") or "").strip().lower()
            if not upn:
                continue
            if source_token:
                token_hits[upn].add(source_token.lower())
            if upn not in best_result:
                best_result[upn] = result

    try:
        for token in tokens:
            add_results(graph_client.search_users(token), token)
        add_results(graph_client.search_users(cleaned), None)
    except Exception as exc:
        return ToolSearchUserResponse(success=False, query=cleaned, fuzzy=True, count=0, matches=[], error=_tool_error_message(exc))

    for result in best_result.values():
        crud.upsert_user(db, result)

    ranked = sorted(
        best_result.values(),
        key=lambda result: (
            len(token_hits.get((result.get("email") or "").strip().lower(), set())),
            result.get("display_name") or "",
        ),
        reverse=True,
    )

    matches = [
        ToolUserMatch(
            name=result.get("display_name") or result.get("email") or "Unknown User",
            upn=result.get("email") or "",
            title=result.get("job_title"),
            department=result.get("department"),
            office_location=result.get("office_location"),
            assigned_apps=[],
            licence_cost_monthly=None,
            match_score=max(1, len(token_hits.get((result.get("email") or "").strip().lower(), set()))),
        )
        for result in ranked[:10]
    ]

    return ToolSearchUserResponse(
        success=True,
        query=cleaned,
        fuzzy=True,
        count=len(matches),
        matches=matches,
        error=None,
    )


def entitlements_tool_logic(db: Session, upn: str) -> ToolEntitlementsResponse:
    try:
        entitlements = graph_client.get_user_entitlements(upn)
    except LookupError:
        return ToolEntitlementsResponse(success=False, upn=upn, error="User not found")
    except Exception as exc:
        return ToolEntitlementsResponse(success=False, upn=upn, error=_tool_error_message(exc))

    try:
        cost_payload = build_user_cost_profile(upn, inactive_days=90, db=db)
        licence_cost_monthly = cost_payload.get("summary", {}).get("monthly_cost_total")
    except Exception:
        licence_cost_monthly = entitlements.get("monthly_cost")

    assigned_apps = sorted({item.get("app") for item in entitlements.get("applications", []) if item.get("app")})
    licences = [
        ToolLicenceItem(name=item.get("app") or "Unknown License", sku=item.get("reference_id"))
        for item in entitlements.get("licenses", [])
    ]

    raw_evidence = entitlements.get("raw_evidence", {})
    direct_groups = raw_evidence.get("direct_groups") or []
    transitive_groups = raw_evidence.get("transitive_groups") or []
    all_groups = transitive_groups if len(transitive_groups) >= len(direct_groups) else direct_groups
    groups = sorted(
        {
            entry.get("displayName") or entry.get("detail") or entry.get("app")
            for entry in all_groups
            if entry.get("displayName") or entry.get("detail") or entry.get("app")
        }
    )
    groups_count = len(all_groups)

    devices: list[ToolDeviceItem] = []
    infrastructure = entitlements.get("infrastructure", [])
    for item in entitlements.get("infrastructure", []):
        for device in item.get("device_details", []) or []:
            devices.append(ToolDeviceItem(name=device.get("name") or "Unknown Device", os=device.get("operating_system")))
    evidence_summary = entitlements.get("evidence_summary") or raw_evidence.get("evidence_summary", {})
    registered = evidence_summary.get("registered_device_count", 0) or 0
    owned = evidence_summary.get("owned_device_count", 0) or 0
    infrastructure_device_count = len([item for item in infrastructure if item.get("source") in {"registeredDevices", "ownedDevices"} or item.get("category") == "device"])
    devices_count = max(registered + owned, len(devices), infrastructure_device_count)

    crud.upsert_user(db, entitlements["profile"])
    return ToolEntitlementsResponse(
        success=True,
        upn=upn,
        assigned_apps=assigned_apps,
        licences=licences,
        groups=groups,
        groups_count=groups_count,
        devices=devices,
        devices_count=devices_count,
        licence_cost_monthly=licence_cost_monthly,
        error=None,
    )


def create_case_tool_logic(db: Session, body: ToolCreateCaseRequest) -> ToolCreateCaseResponse:
    resolved_conversation = crud.resolve_conversation(db, body.conversation_id)
    manager = graph_client.get_user_manager(body.target_upn) if not body.assigned_to_email else {}
    assigned_to_email = body.assigned_to_email or manager.get("email")
    assigned_to_name = body.assigned_to_name or manager.get("display_name")
    justification = body.justification
    if body.action_type == "remove_access":
        try:
            source_payload = graph_client.get_user_entitlement_sources(body.target_upn)
            requested_names = {app.strip().lower() for app in body.apps}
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
                justification = f"{body.justification}\n\nEntitlement source evidence:\n" + "\n".join(evidence_lines)
        except Exception as exc:
            justification = f"{body.justification}\n\nEntitlement source evidence could not be loaded: {_tool_error_message(exc)}"

    request = crud.create_access_request(
        db,
        {
            "request_type": body.action_type,
            "openclaw_session_id": body.openclaw_session_id,
            "conversation_id": resolved_conversation.id if resolved_conversation is not None else None,
            "employee_email": body.target_upn,
            "employee_name": body.target_name,
            "employee_department": None,
            "employee_job_title": None,
            "application": ", ".join(body.apps),
            "permission_level": "Requested",
            "duration_type": "permanent",
            "business_justification": justification,
            "requested_by_email": body.requester_email,
            "requested_by_name": _requester_name(body.requester_email),
            "priority": _normalize_priority(body.priority),
            "assigned_to_email": assigned_to_email,
            "assigned_to_name": assigned_to_name,
        },
    )

    description = (
        f"Employee: {body.target_name} ({body.target_upn})\n"
        f"Requested apps: {', '.join(body.apps)}\n"
        f"Action: {body.action_type}\n"
        f"Justification: {justification}\n"
        f"Requested by: {body.requester_email}"
    )
    jira_ticket = jira_client.create_ticket(
        summary=f"{body.action_type.replace('_', ' ').title()} for {body.target_name}",
        description=description,
        priority=_normalize_priority(body.priority).title(),
    )
    if jira_ticket.get("key"):
        request.jira_ticket_id = jira_ticket.get("key")
        request.jira_ticket_url = jira_ticket.get("url")
        db.commit()
        db.refresh(request)

    if assigned_to_email:
        notification_sent, notification_message = teams_client.send_case_notification(
            recipient_email=assigned_to_email,
            case_number=request.case_number,
            notification_type="approval_requested",
            escalation=False,
            case=request,
            apps=body.apps,
            action_type=body.action_type,
            justification=justification,
            jira_url=request.jira_ticket_url or "",
        )
        crud.create_audit_log(
            db,
            {
                "actor_email": body.requester_email,
                "actor_name": _requester_name(body.requester_email),
                "action": "teams_notification",
                "resource": request.case_number,
                "details": notification_message,
                "status": "sent" if notification_sent else "failed",
            },
        )

    crud.create_audit_log(
        db,
        {
            "actor_email": body.requester_email,
            "actor_name": _requester_name(body.requester_email),
            "action": "case_created",
            "resource": request.case_number,
            "details": f"{body.action_type} for {body.target_upn}",
            "status": request.status,
        },
    )

    return ToolCreateCaseResponse(
        success=True,
        case_number=request.case_number,
        jira_key=jira_ticket.get("key"),
        status=request.status,
        conversation_id=_conversation_public_id(db, request.conversation_id),
        manager_email=assigned_to_email,
        manager_name=assigned_to_name,
        manager_resolved=bool(manager.get("email")),
        error=None,
    )


def approve_case_tool_logic(db: Session, case_number: str, body: ToolApprovalActionRequest) -> ToolApprovalActionResponse:
    case = crud.get_access_request(db, case_number)
    if case is None:
        return ToolApprovalActionResponse(success=False, case_number=case_number, error="Case not found")
    if case.status != "pending":
        return ToolApprovalActionResponse(success=False, case_number=case_number, error="Only pending cases can be approved")

    crud.update_access_request_status(
        db,
        case_number=case_number,
        action="approve",
        actor_email=body.approver_email,
        actor_name=body.approver_name,
        notes=body.notes,
    )
    audit_log = (
        db.query(AuditLog)
        .filter(AuditLog.resource == case_number)
        .order_by(AuditLog.timestamp.desc())
        .first()
    )
    return ToolApprovalActionResponse(
        success=True,
        case_number=case_number,
        new_status="approved",
        approver=body.approver_email,
        audit_id=str(audit_log.id) if audit_log is not None else None,
        error=None,
    )


def reject_case_tool_logic(db: Session, case_number: str, body: ToolApprovalActionRequest) -> ToolApprovalActionResponse:
    if not body.reason or len(body.reason.strip()) < 10:
        raise HTTPException(status_code=400, detail="A rejection reason of at least 10 characters is required.")

    case = crud.get_access_request(db, case_number)
    if case is None:
        return ToolApprovalActionResponse(success=False, case_number=case_number, error="Case not found")
    if case.status != "pending":
        return ToolApprovalActionResponse(success=False, case_number=case_number, error="Only pending cases can be rejected")

    crud.update_access_request_status(
        db,
        case_number=case_number,
        action="reject",
        actor_email=body.approver_email,
        actor_name=body.approver_name,
        notes=body.reason,
    )
    audit_log = (
        db.query(AuditLog)
        .filter(AuditLog.resource == case_number)
        .order_by(AuditLog.timestamp.desc())
        .first()
    )
    return ToolApprovalActionResponse(
        success=True,
        case_number=case_number,
        new_status="rejected",
        approver=body.approver_email,
        audit_id=str(audit_log.id) if audit_log is not None else None,
        error=None,
    )


def case_status_tool_logic(db: Session, case_number: str) -> ToolCaseStatusResponseV2:
    case = crud.get_access_request(db, case_number)
    if case is None:
        return ToolCaseStatusResponseV2(success=False, case=None, error="Case not found")
    return ToolCaseStatusResponseV2(success=True, case=_case_status_card(case, db), error=None)


def dashboard_stats_tool_logic(db: Session) -> ToolDashboardStatsResponse:
    stats = crud.get_dashboard_stats(db)
    rejected_today = (
        db.query(func.count(AccessRequest.id))
        .filter(AccessRequest.status == "rejected", func.date(AccessRequest.updated_at) == date.today())
        .scalar()
        or 0
    )

    completed_rows = (
        db.query(AccessRequest.created_at, AccessRequest.completed_at)
        .filter(AccessRequest.completed_at.isnot(None), AccessRequest.status.in_(("approved", "completed")))
        .all()
    )
    durations = [
        (completed_at - created_at).total_seconds() / 3600
        for created_at, completed_at in completed_rows
        if created_at is not None and completed_at is not None and completed_at >= created_at
    ]
    avg_approval_hours = round(sum(durations) / len(durations), 2) if durations else None

    active_licences = (
        db.query(func.count(AccessRequest.id))
        .filter(AccessRequest.request_type == "add_access", AccessRequest.status.in_(("approved", "completed")))
        .scalar()
        or 0
    )
    entitlements: dict[str, Any] = {}
    if settings.graph_user_email:
        try:
            entitlements = graph_client.get_user_entitlements(settings.graph_user_email)
        except Exception:
            entitlements = {}

    return ToolDashboardStatsResponse(
        success=True,
        pending_cases=stats["pending_count"],
        approved_today=stats["approved_today"],
        rejected_today=rejected_today,
        avg_approval_hours=avg_approval_hours,
        active_licences=active_licences,
        waste_estimate_monthly=float(
            entitlements.get("cost_summary", {}).get("reclaimable_monthly", 0.0)
        ),
        error=None,
    )


def suggestions_tool_logic(db: Session, role: str, department: str) -> ToolSuggestionsResponseV2:
    payload = _build_suggestions_payload(db, role, department)
    card = ToolSuggestionsCard(
        role=payload["role"],
        department=payload["department"],
        suggested_apps=payload["suggested_apps"],
        peer_adoption_pct=payload["peer_adoption_pct"],
    )
    return ToolSuggestionsResponseV2(success=True, card=card, error=None)


def notify_tool_logic(db: Session, body: ToolNotifyRequestV2) -> ToolNotifyResponseV2:
    case = crud.get_access_request(db, body.case_number)
    if case is None:
        return ToolNotifyResponseV2(
            success=False,
            delivered=False,
            channel="teams",
            timestamp=datetime.now(timezone.utc).isoformat(),
            error="Case not found",
        )

    delivered, message = teams_client.send_case_notification(
        recipient_email=body.recipient_email,
        case_number=body.case_number,
        notification_type=body.notification_type,
        escalation=body.escalation,
        case=case,
    )
    crud.create_audit_log(
        db,
        {
            "actor_email": case.requested_by_email,
            "actor_name": case.requested_by_name,
            "action": "notification_sent",
            "resource": body.case_number,
            "details": f"{body.notification_type}: {message}",
            "status": "success" if delivered else "failed",
        },
    )
    return ToolNotifyResponseV2(
        success=delivered,
        delivered=delivered,
        channel="teams",
        timestamp=datetime.now(timezone.utc).isoformat(),
        error=None if delivered else message,
    )


def call_mcp_tool(name: str, tool_input: dict[str, Any], db: Session) -> dict[str, Any]:
    if name == "search-user":
        return search_user_tool_logic(db, str(tool_input.get("q", ""))).model_dump()
    if name == "get-entitlements":
        return entitlements_tool_logic(db, str(tool_input.get("upn", ""))).model_dump()
    if name == "create-case":
        return create_case_tool_logic(db, ToolCreateCaseRequest.model_validate(tool_input)).model_dump()
    if name == "approve-case":
        case_number = str(tool_input.get("case_number", ""))
        approver_email = str(tool_input.get("approver_email") or settings.default_operator_email or "")
        if not approver_email:
            raise HTTPException(status_code=400, detail="Approver email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
        body = ToolApprovalActionRequest(
            approver_email=approver_email,
            approver_name=str(tool_input.get("approver_name") or approver_email),
            notes=tool_input.get("notes"),
        )
        return approve_case_tool_logic(db, case_number, body).model_dump()
    if name == "reject-case":
        case_number = str(tool_input.get("case_number", ""))
        approver_email = str(tool_input.get("approver_email") or settings.default_operator_email or "")
        if not approver_email:
            raise HTTPException(status_code=400, detail="Approver email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
        body = ToolApprovalActionRequest(
            approver_email=approver_email,
            approver_name=str(tool_input.get("approver_name") or approver_email),
            reason=tool_input.get("reason"),
        )
        return reject_case_tool_logic(db, case_number, body).model_dump()
    if name == "case-status":
        return case_status_tool_logic(db, str(tool_input.get("case_number", ""))).model_dump()
    if name == "dashboard-stats":
        return dashboard_stats_tool_logic(db).model_dump()
    if name == "get-suggestions":
        return suggestions_tool_logic(db, str(tool_input.get("role", "")), str(tool_input.get("department", ""))).model_dump()
    if name == "notify":
        return notify_tool_logic(db, ToolNotifyRequestV2.model_validate(tool_input)).model_dump()
    if name == "soc-list-alerts":
        analyst_email = str(tool_input.get("analyst_email") or settings.default_operator_email or "")
        if not analyst_email:
            raise HTTPException(status_code=400, detail="Analyst email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
        actor = SocActor(
            email=analyst_email,
            role="security_analyst",
            tenant_id=str(tool_input.get("tenant_id") or settings.default_tenant_id),
        )
        rows, total = soc_list_alerts(
            db,
            actor,
            severity=tool_input.get("severity"),
            rule=tool_input.get("rule"),
            entity=tool_input.get("entity"),
            decision=tool_input.get("decision"),
        )
        return {
            "success": True,
            "total": total,
            "alerts": [
                {
                    "id": str(row["alert"].id),
                    "title": row["alert"].title,
                    "severity": row["alert"].severity,
                    "rule_name": row["alert"].rule_name,
                    "latest_decision": row.get("latest_decision"),
                }
                for row in rows
            ],
        }
    if name == "soc-similar-alerts":
        analyst_email = str(tool_input.get("analyst_email") or settings.default_operator_email or "")
        if not analyst_email:
            raise HTTPException(status_code=400, detail="Analyst email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
        actor = SocActor(
            email=analyst_email,
            role="security_analyst",
            tenant_id=str(tool_input.get("tenant_id") or settings.default_tenant_id),
        )
        alert = soc_get_alert_or_404(db, actor, UUID(str(tool_input.get("alert_id"))))
        return {"success": True, "similar_alerts": [item.model_dump(mode="json") for item in soc_similar_alerts(db, actor, alert)]}
    if name == "soc-record-decision":
        analyst_email = str(tool_input.get("analyst_email") or settings.default_operator_email or "")
        if not analyst_email:
            raise HTTPException(status_code=400, detail="Analyst email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
        actor = SocActor(
            email=analyst_email,
            role="security_analyst",
            tenant_id=str(tool_input.get("tenant_id") or settings.default_tenant_id),
        )
        triage_run_id = UUID(str(tool_input["triage_run_id"])) if tool_input.get("triage_run_id") else None
        alert = soc_get_alert_or_404(db, actor, UUID(str(tool_input.get("alert_id"))))
        decision = soc_record_decision(
            db,
            actor,
            alert,
            str(tool_input.get("decision")),
            tool_input.get("notes"),
            triage_run_id,
        )
        return {"success": True, "decision_id": str(decision.id), "decision": decision.decision}
    raise KeyError(name)


@router.get("/search-user", response_model=ToolSearchUserResponse)
def search_user_tool(q: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    return search_user_tool_logic(db, q)


@router.get("/entitlements/{upn}", response_model=ToolEntitlementsResponse)
def entitlements_tool(upn: str, db: Session = Depends(get_db)):
    return entitlements_tool_logic(db, upn)


@router.post("/create-case", response_model=ToolCreateCaseResponse)
def create_case_tool(body: ToolCreateCaseRequest, db: Session = Depends(get_db)):
    return create_case_tool_logic(db, body)


@router.post("/approve-case/{case_number}", response_model=ToolApprovalActionResponse)
def approve_case_tool(case_number: str, body: ToolApprovalActionRequest, db: Session = Depends(get_db)):
    return approve_case_tool_logic(db, case_number, body)


@router.post("/reject-case/{case_number}", response_model=ToolApprovalActionResponse)
def reject_case_tool(case_number: str, body: ToolApprovalActionRequest, db: Session = Depends(get_db)):
    return reject_case_tool_logic(db, case_number, body)


@router.get("/case-status/{case_number}", response_model=ToolCaseStatusResponseV2)
def case_status_tool(case_number: str, db: Session = Depends(get_db)):
    return case_status_tool_logic(db, case_number)


@router.get("/dashboard-stats", response_model=ToolDashboardStatsResponse)
def dashboard_stats_tool(db: Session = Depends(get_db)):
    return dashboard_stats_tool_logic(db)


@router.get("/suggestions", response_model=ToolSuggestionsResponseV2)
def suggestions_tool(
    role: str = Query(default=""),
    department: str = Query(default=""),
    db: Session = Depends(get_db),
):
    return suggestions_tool_logic(db, role, department)


@router.post("/notify", response_model=ToolNotifyResponseV2)
def notify_tool(body: ToolNotifyRequestV2, db: Session = Depends(get_db)):
    return notify_tool_logic(db, body)

