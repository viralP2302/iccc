from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import settings
from app.database import SessionLocal
from app.schemas import (
    ToolApprovalActionRequest,
    ToolApprovalActionResponse,
    ToolCaseStatusResponseV2,
    ToolCreateCaseRequest,
    ToolCreateCaseResponse,
    ToolDashboardStatsResponse,
    ToolEntitlementsResponse,
    ToolNotifyRequestV2,
    ToolNotifyResponseV2,
    ToolSearchUserResponse,
    ToolSuggestionsCard,
    ToolSuggestionsResponseV2,
)
from app.tools import (
    MCP_TOOLS,
    approve_case_tool_logic,
    case_status_tool_logic,
    call_mcp_tool,
    create_case_tool_logic,
    dashboard_stats_tool_logic,
    entitlements_tool_logic,
    notify_tool_logic,
    reject_case_tool_logic,
    search_user_tool_logic,
    suggestions_tool_logic,
)


def _tool_descriptions() -> dict[str, str]:
    return {tool.name: tool.description for tool in MCP_TOOLS}


TOOL_DESCRIPTIONS = _tool_descriptions()

mcp = FastMCP(
    name="iam-orchestrator",
    instructions="Use these tools for IAM directory lookups, entitlements, case creation, approvals, and dashboard stats.",
    streamable_http_path="/",
)


def _json_text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=True, default=str)


def _error_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(error.get("msg", "Validation error") for error in exc.errors()) or str(exc)
    detail = getattr(exc, "detail", None)
    if isinstance(detail, str):
        return detail
    return str(exc)


async def _run_with_db(
    tool_logic: Callable[..., Any],
    *args: Any,
    error_factory: Callable[[str], dict[str, Any]],
) -> str:
    db: Session = SessionLocal()
    try:
        result = await asyncio.to_thread(tool_logic, db, *args)
        payload = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
    except Exception as exc:  # pragma: no cover - tool-safe boundary
        payload = error_factory(_error_message(exc))
    finally:
        db.close()
    return _json_text(payload)


class IAMSecretASGIApp:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}
        if headers.get("x-iam-secret") != settings.iam_skill_secret:
            response = JSONResponse(
                status_code=403,
                content={"detail": "Unauthorized: invalid IAM secret"},
            )
            await response(scope, receive, send)
            return

        # Some MCP clients send DELETE to the root transport endpoint during
        # teardown. Treat it as a no-op session close instead of surfacing 404.
        path = scope.get("path", "")
        if scope.get("method") == "DELETE" and path in {"", "/"}:
            response = JSONResponse(status_code=204, content=None)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


@mcp.tool(name="search-user", description=TOOL_DESCRIPTIONS["search-user"])
async def search_user(q: str | None = None) -> str:
    query = (q or "").strip()
    return await _run_with_db(
        search_user_tool_logic,
        query,
        error_factory=lambda message: ToolSearchUserResponse(
            success=False,
            query=query,
            fuzzy=True,
            count=0,
            matches=[],
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="get-entitlements", description=TOOL_DESCRIPTIONS["get-entitlements"])
async def get_entitlements(upn: str | None = None) -> str:
    normalized_upn = (upn or "").strip()
    return await _run_with_db(
        entitlements_tool_logic,
        normalized_upn,
        error_factory=lambda message: ToolEntitlementsResponse(
            success=False,
            upn=normalized_upn,
            assigned_apps=[],
            licences=[],
            groups=[],
            groups_count=0,
            devices=[],
            devices_count=0,
            licence_cost_monthly=None,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="create-case", description=TOOL_DESCRIPTIONS["create-case"])
async def create_case(
    target_upn: str | None = None,
    target_name: str | None = None,
    apps: list[str] | None = None,
    action_type: str | None = None,
    requester_email: str | None = None,
    justification: str | None = None,
    priority: str = "normal",
    assigned_to_email: str | None = None,
    assigned_to_name: str | None = None,
    conversation_id: int | None = None,
    openclaw_session_id: str | None = None,
) -> str:
    try:
        request = ToolCreateCaseRequest.model_validate(
            {
                "target_upn": target_upn,
                "target_name": target_name,
                "apps": apps or [],
                "action_type": action_type,
                "requester_email": requester_email,
                "justification": justification,
                "priority": priority,
                "assigned_to_email": assigned_to_email,
                "assigned_to_name": assigned_to_name,
                "conversation_id": conversation_id,
                "openclaw_session_id": openclaw_session_id,
            }
        )
    except Exception as exc:
        return _json_text(
            ToolCreateCaseResponse(
                success=False,
                case_number=None,
                jira_key=None,
                status=None,
                conversation_id=conversation_id,
                error=_error_message(exc),
            ).model_dump(mode="json")
        )

    return await _run_with_db(
        create_case_tool_logic,
        request,
        error_factory=lambda message: ToolCreateCaseResponse(
            success=False,
            case_number=None,
            jira_key=None,
            status=None,
            conversation_id=conversation_id,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="approve-case", description=TOOL_DESCRIPTIONS["approve-case"])
async def approve_case(
    case_number: str | None = None,
    approver_email: str | None = None,
    approver_name: str | None = None,
    notes: str | None = None,
) -> str:
    resolved_approver_email = approver_email or settings.default_operator_email
    resolved_approver_name = approver_name or resolved_approver_email
    try:
        body = ToolApprovalActionRequest.model_validate(
            {
                "approver_email": resolved_approver_email,
                "approver_name": resolved_approver_name,
                "notes": notes,
            }
        )
    except Exception as exc:
        return _json_text(
            ToolApprovalActionResponse(
                success=False,
                case_number=(case_number or ""),
                new_status=None,
                approver=resolved_approver_email,
                audit_id=None,
                error=_error_message(exc),
            ).model_dump(mode="json")
        )

    normalized_case_number = (case_number or "").strip()
    return await _run_with_db(
        approve_case_tool_logic,
        normalized_case_number,
        body,
        error_factory=lambda message: ToolApprovalActionResponse(
            success=False,
            case_number=normalized_case_number,
            new_status=None,
            approver=resolved_approver_email,
            audit_id=None,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="reject-case", description=TOOL_DESCRIPTIONS["reject-case"])
async def reject_case(
    case_number: str | None = None,
    approver_email: str | None = None,
    approver_name: str | None = None,
    reason: str | None = None,
) -> str:
    resolved_approver_email = approver_email or settings.default_operator_email
    resolved_approver_name = approver_name or resolved_approver_email
    try:
        body = ToolApprovalActionRequest.model_validate(
            {
                "approver_email": resolved_approver_email,
                "approver_name": resolved_approver_name,
                "reason": reason,
            }
        )
    except Exception as exc:
        return _json_text(
            ToolApprovalActionResponse(
                success=False,
                case_number=(case_number or ""),
                new_status=None,
                approver=resolved_approver_email,
                audit_id=None,
                error=_error_message(exc),
            ).model_dump(mode="json")
        )

    normalized_case_number = (case_number or "").strip()
    return await _run_with_db(
        reject_case_tool_logic,
        normalized_case_number,
        body,
        error_factory=lambda message: ToolApprovalActionResponse(
            success=False,
            case_number=normalized_case_number,
            new_status=None,
            approver=resolved_approver_email,
            audit_id=None,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="case-status", description=TOOL_DESCRIPTIONS["case-status"])
async def case_status(case_number: str | None = None) -> str:
    normalized_case_number = (case_number or "").strip()
    return await _run_with_db(
        case_status_tool_logic,
        normalized_case_number,
        error_factory=lambda message: ToolCaseStatusResponseV2(
            success=False,
            case=None,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="dashboard-stats", description=TOOL_DESCRIPTIONS["dashboard-stats"])
async def dashboard_stats() -> str:
    return await _run_with_db(
        dashboard_stats_tool_logic,
        error_factory=lambda message: ToolDashboardStatsResponse(
            success=False,
            pending_cases=0,
            approved_today=0,
            rejected_today=0,
            avg_approval_hours=None,
            active_licences=0,
            waste_estimate_monthly=None,
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="get-suggestions", description=TOOL_DESCRIPTIONS["get-suggestions"])
async def get_suggestions(role: str | None = None, department: str | None = None) -> str:
    normalized_role = (role or "").strip()
    normalized_department = (department or "").strip()
    return await _run_with_db(
        suggestions_tool_logic,
        normalized_role,
        normalized_department,
        error_factory=lambda message: ToolSuggestionsResponseV2(
            success=False,
            card=ToolSuggestionsCard(
                role=normalized_role,
                department=normalized_department,
                suggested_apps=[],
                peer_adoption_pct={},
            ),
            error=message,
        ).model_dump(mode="json"),
    )


@mcp.tool(name="notify", description=TOOL_DESCRIPTIONS["notify"])
async def notify(
    recipient_email: str | None = None,
    case_number: str | None = None,
    notification_type: str | None = None,
    escalation: bool = False,
) -> str:
    try:
        request = ToolNotifyRequestV2.model_validate(
            {
                "recipient_email": recipient_email,
                "case_number": case_number,
                "notification_type": notification_type,
                "escalation": escalation,
            }
        )
    except Exception as exc:
        return _json_text(
            ToolNotifyResponseV2(
                success=False,
                delivered=False,
                channel="teams",
                timestamp=datetime.now(timezone.utc).isoformat(),
                error=_error_message(exc),
            ).model_dump(mode="json")
        )

    return await _run_with_db(
        notify_tool_logic,
        request,
        error_factory=lambda message: ToolNotifyResponseV2(
            success=False,
            delivered=False,
            channel="teams",
            timestamp=datetime.now(timezone.utc).isoformat(),
            error=message,
        ).model_dump(mode="json"),
    )


async def _run_generic_mcp_tool(name: str, payload: dict[str, Any]) -> str:
    return await _run_with_db(
        lambda db, tool_name, tool_input: call_mcp_tool(tool_name, tool_input, db),
        name,
        payload,
        error_factory=lambda message: {"success": False, "error": message},
    )


@mcp.tool(name="soc-list-alerts", description=TOOL_DESCRIPTIONS["soc-list-alerts"])
async def soc_list_alerts(
    tenant_id: str | None = None,
    severity: str | None = None,
    rule: str | None = None,
    entity: str | None = None,
    decision: str | None = None,
) -> str:
    return await _run_generic_mcp_tool(
        "soc-list-alerts",
        {
            "tenant_id": tenant_id,
            "severity": severity,
            "rule": rule,
            "entity": entity,
            "decision": decision,
        },
    )


@mcp.tool(name="soc-similar-alerts", description=TOOL_DESCRIPTIONS["soc-similar-alerts"])
async def soc_similar_alerts(tenant_id: str | None = None, alert_id: str | None = None) -> str:
    return await _run_generic_mcp_tool("soc-similar-alerts", {"tenant_id": tenant_id, "alert_id": alert_id})


@mcp.tool(name="soc-record-decision", description=TOOL_DESCRIPTIONS["soc-record-decision"])
async def soc_record_decision(
    tenant_id: str | None = None,
    alert_id: str | None = None,
    analyst_email: str | None = None,
    decision: str | None = None,
    notes: str | None = None,
    triage_run_id: str | None = None,
) -> str:
    return await _run_generic_mcp_tool(
        "soc-record-decision",
        {
            "tenant_id": tenant_id,
            "alert_id": alert_id,
            "analyst_email": analyst_email,
            "decision": decision,
            "notes": notes,
            "triage_run_id": triage_run_id,
        },
    )


mcp_starlette_app = mcp.streamable_http_app()
mcp_session_manager = mcp.session_manager
mcp_http_app = IAMSecretASGIApp(mcp_starlette_app)

