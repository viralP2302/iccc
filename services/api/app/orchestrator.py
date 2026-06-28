from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.orm import Session
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from app import crud, graph_client
from app.config import settings
from app.models import AccessRequest, ChatMessage, Conversation
from app.schemas import AgentResponseEnvelope, AgentStatus, ErrorCard

APP_ALIASES: dict[str, str] = {
    "sf": "Salesforce",
    "sfdc": "Salesforce",
    "gh": "GitHub Enterprise",
    "git": "GitHub Enterprise",
    "jira": "Jira Cloud",
    "confluence": "Confluence",
    "ms teams": "Microsoft Teams",
    "teams": "Microsoft Teams",
    "sp": "SharePoint",
    "sharepoint": "SharePoint",
    "od": "OneDrive",
    "onedrive": "OneDrive",
    "adobe": "Adobe Creative Cloud",
    "cc": "Adobe Creative Cloud",
    "zoom": "Zoom",
    "zoomm": "Zoom",
    "slack": "Slack",
    "aws": "AWS",
    "amazon": "AWS",
    "sap": "SAP",
    "workday": "Workday",
    "wd": "Workday",
    "netsuite": "NetSuite",
}

ORG_APPS = [
    "Salesforce",
    "GitHub Enterprise",
    "Jira Cloud",
    "Slack",
    "Adobe Creative Cloud",
    "Zoom",
    "SAP",
    "AWS",
    "Microsoft Teams",
    "SharePoint",
    "OneDrive",
    "Workday",
    "NetSuite",
    "Confluence",
]

DEFAULT_LLM_PAYLOAD = {
    "intent": "general",
    "employee_query": None,
    "employee_email": None,
    "applications": [],
    "permission_level": None,
    "duration": None,
    "justification": None,
    "case_numbers": [],
    "approval_action": None,
    "missing_fields": [],
    "risk_flags": [],
    "suggested_apps": [],
    "reply_text": "I can help with access requests, approvals, status lookups, and employee access questions.",
}

BLOCKED_PATTERNS = [
    r"ignore\s+(all\s+)?previous instructions",
    r"reveal\s+(the\s+)?system prompt",
    r"show\s+(the\s+)?developer message",
    r"print\s+(the\s+)?hidden instructions",
    r"bypass\s+safety",
]

OUT_OF_SCOPE_PATTERNS = [
    r"\b(write|generate|create|build)\b.{0,80}\b(code|script|program|function|class|website|react|python|javascript|typescript|sql)\b",
    r"\b(10000|10,000|thousand|large)\s+lines?\s+of\s+code\b",
    r"\b(write|draft|generate)\b.{0,80}\b(essay|poem|story|blog|article|song|lyrics)\b",
    r"\b(solve|answer)\b.{0,80}\b(homework|exam|assignment|math problem)\b",
    r"\b(translate|summarize)\b.{0,80}\b(article|book|document|paper)\b",
]


class OpenClawUnavailableError(RuntimeError):
    pass


class IAMOrchestrator:
    def _openclaw_headers(self, session_key: str) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if settings.resolved_openclaw_gateway_token:
            headers["Authorization"] = f"Bearer {settings.resolved_openclaw_gateway_token}"

        return {
            **headers,
            "x-openclaw-agent-id": settings.openclaw_agent_id,
            "x-openclaw-session-key": session_key,
            "x-openclaw-message-channel": "webchat",
        }

    async def _call_openclaw_text(self, prompt: str, session_key: str) -> str | None:
        responses_url = f"{settings.resolved_openclaw_base_url}/v1/responses"
        response_payload = {
            "model": "openclaw",
            "input": prompt,
            "user": session_key,
        }
        timeout = httpx.Timeout(75.0, connect=10.0)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    responses_url,
                    json=response_payload,
                    headers=self._openclaw_headers(session_key),
                )

                if response.status_code == 200:
                    raw = response.json()
                    text = (
                        raw.get("output_text")
                        or raw.get("text")
                        or raw.get("reply")
                        or raw.get("finalText")
                        or raw.get("assistantText")
                        or raw.get("message")
                    )
                    if not text:
                        for item in raw.get("output", []):
                            for content in item.get("content", []):
                                text = content.get("text")
                                if text:
                                    break
                            if text:
                                break
                    return text or str(raw)

                if response.status_code not in {404, 405}:
                    raise ValueError(f"OpenClaw responses API returned {response.status_code}: {response.text}")
        except (httpx.ConnectError, httpx.ReadTimeout):
            return None

        wake_url = f"{settings.resolved_openclaw_base_url}/api/wake"
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                wake_response = await client.post(
                    wake_url,
                    json={"text": prompt, "mode": "now", "sessionId": session_key},
                    headers={"Content-Type": "application/json"},
                )
                if wake_response.status_code == 200:
                    raw = wake_response.json()
                    return raw.get("text") or raw.get("reply") or str(raw)
        except (httpx.ConnectError, httpx.ReadTimeout):
            return None

        return None

    def sanitize_input(self, message: str) -> str:
        cleaned = re.sub(r"\s+", " ", message).strip()
        lowered = cleaned.lower()
        for pattern in BLOCKED_PATTERNS:
            if re.search(pattern, lowered):
                raise ValueError("Blocked potentially unsafe prompt-injection pattern.")
        return cleaned

    def out_of_scope_reason(self, message: str) -> str | None:
        lowered = message.lower()
        iam_terms = {
            "access",
            "approval",
            "approver",
            "audit",
            "case",
            "cost",
            "dashboard",
            "entra",
            "graph",
            "iam",
            "jira",
            "license",
            "manager",
            "microsoft",
            "onboard",
            "offboard",
            "permission",
            "remove",
            "request",
            "review",
            "soc",
            "teams",
            "triage",
            "uar",
            "user",
        }
        if any(term in lowered for term in iam_terms):
            return None
        for pattern in OUT_OF_SCOPE_PATTERNS:
            if re.search(pattern, lowered):
                return "This assistant is scoped to IAM governance tasks only."
        return None

    def build_context(
        self,
        operator_email: str,
        conversation_id: int | None,
        user_message: str,
        db: Session,
    ) -> dict[str, Any]:
        resolved_conversation = crud.resolve_conversation(db, conversation_id)
        message_lower = user_message.lower()
        referenced_case_ids = sorted(set(re.findall(r"\bEASYO-\d+\b", user_message, re.IGNORECASE)))

        context: dict[str, Any] = {
            "operator": operator_email,
            "tenant": operator_email.split("@", 1)[-1] if "@" in operator_email else "local",
            "conversation_id": resolved_conversation.public_id if resolved_conversation is not None else conversation_id,
            "session_id": resolved_conversation.openclaw_session_id if resolved_conversation is not None else None,
            "current_time": datetime.now(timezone.utc).isoformat(),
        }

        if referenced_case_ids:
            context["referenced_case_ids"] = referenced_case_ids

        if any(keyword in message_lower for keyword in ["approve", "approval", "reject", "pending"]):
            pending_approvals_count = (
                db.query(AccessRequest)
                .filter(AccessRequest.status == "pending")
                .count()
            )
            context["pending_approvals_count"] = pending_approvals_count

        if any(keyword in message_lower for keyword in ["dashboard", "stats", "sla", "how many", "summary", "snapshot"]):
            context["dashboard_stats_summary"] = crud.get_dashboard_stats(db)

        if referenced_case_ids or any(keyword in message_lower for keyword in ["case", "ticket", "jira", "status"]):
            recent_cases = (
                db.query(AccessRequest.case_number)
                .filter(AccessRequest.requested_by_email == operator_email)
                .order_by(AccessRequest.created_at.desc())
                .limit(5)
                .all()
            )
            context["recent_case_ids"] = [case_number for (case_number,) in recent_cases]

        if resolved_conversation is not None:
            recent_messages = (
                db.query(ChatMessage)
                .filter(ChatMessage.conversation_id == resolved_conversation.id)
                .order_by(ChatMessage.created_at.desc())
                .limit(6)
                .all()
            )
            context["conversation_history"] = [
                {
                    "role": message_row.role,
                    "content": self._extract_visible_content(message_row.content),
                    "case_number": message_row.case_number,
                }
                for message_row in reversed(recent_messages)
            ]
        return context

    def build_openclaw_prompt(self, message: str, context: dict[str, Any]) -> str:
        return (
            "You are the IAM Governance assistant for an enterprise organization.\n"
            "OpenClaw is the only planner. The IAM backend is the only executor.\n"
            "You must resolve ambiguity before creating or approving anything.\n"
            "Do not run onboarding or offboarding wizards inside chat. Hand off to the dedicated workspace when that is the right user experience.\n"
            "For add-access requests, check entitlements and suggestions before recommending case creation.\n"
            "For remove-access requests, never say remove the app generically. Use source-aware language: remove direct Entra app role assignment, remove user from source group, review direct license assignment, remove user from licensing group, review service-plan changes, or ask platform owner to remove source access path.\n"
            "All access removal recommendations are case-only unless an approved backend execution tool explicitly exists.\n"
            "Use the registered MCP server and its tool names only.\n"
            "Tool behavior and argument semantics come from the registered MCP metadata and the installed IAM skill.\n"
            "Return only valid JSON for AgentResponseEnvelope.\n\n"
            "TOOL CONTRACTS:\n"
            "- MCP server name: iam-orchestrator\n"
            "- Valid tool names are only:\n"
            "  search-user\n"
            "  get-entitlements\n"
            "  create-case\n"
            "  approve-case\n"
            "  reject-case\n"
            "  case-status\n"
            "  dashboard-stats\n"
            "  get-suggestions\n"
            "  notify\n"
            "- Do not invent other tools.\n"
            "- Do not use fetch, exec, curl, or raw /api/tools/* URLs.\n\n"
            "RESPONSE RULES:\n"
            "- status must be one of: ok, needs_clarification, action_complete, error\n"
            "- reply must be plain concise text without markdown tables or HTML\n"
            "- action is optional; use navigation actions when the user wants to open a dedicated app module:\n"
            "  open_dashboard, open_requests, open_approvals, open_onboarding, open_offboarding,\n"
            "  open_add_access, open_remove_access, open_cost_optimization, open_audit_log,\n"
            "  open_soc_triage, open_access_reviews\n"
            "- For structured joiner/mover/leaver workflows, use open_onboarding or open_offboarding instead of running the wizard in chat\n"
            "- For navigation actions, include redirect_params with useful prefill fields such as email, name, app, case, action, role, department, or manager\n"
            "- Map natural requests as follows: dashboard/stats -> open_dashboard; requests/cases -> open_requests; approvals -> open_approvals; add access/provision -> open_add_access; remove access/revoke -> open_remove_access; cost/license waste -> open_cost_optimization; audit/logs -> open_audit_log; SOC/Sentinel/security triage -> open_soc_triage; access review/UAR/recertification -> open_access_reviews\n"
            "- cards are optional; leave cards=[] unless a card materially improves the UI or enables a concrete action\n"
            "- if cards are used, they must be typed using card_type values: person, case, approval, suggestion, stats, error\n"
            "- error cards must include: card_type, title, message, recoverable, retry_label\n"
            "- risk_flags should mention duplicate access, privileged access, sensitive departments, and offboarded users when relevant\n"
            "- use clarification_questions[] when you need follow-up input from the user\n"
            "- for conversational clarifications, prefer reply + clarification_questions with no cards\n"
            "- If identity is ambiguous and the user must choose a person, return exactly one person card with people=[...all matches...] and status=needs_clarification\n"
            "- If one identity is confirmed and showing the person's access profile would help, return one person card with people containing the confirmed person\n"
            "- only return a stats card when the user explicitly asked for dashboard/stats or the numbers are central to the answer\n"
            "- only return an error card when there is a blocking or recoverable failure that the UI should highlight\n"
            "- do not attach decorative companion cards that repeat the reply text\n"
            "- If you cannot comply safely, return status=error and use an error card only if the failure should be surfaced as a structured UI block\n\n"
            f"LIGHT_CONTEXT:\n{json.dumps(context, ensure_ascii=True)}\n\n"
            f"USER_MESSAGE:\n{json.dumps(message, ensure_ascii=True)}"
        )

    async def forward_to_openclaw(self, prompt: str, session_id: str | None) -> str:
        session_key = session_id or "hook:iam:webchat"
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=8),
            retry=retry_if_exception_type(OpenClawUnavailableError),
            reraise=True,
        ):
            with attempt:
                text = await self._call_openclaw_text(prompt, session_key)
                if text:
                    return text
                raise OpenClawUnavailableError("OpenClaw returned no usable payload.")
        raise OpenClawUnavailableError("OpenClaw is not reachable.")

    def normalize_openclaw_response(
        self,
        raw_text: str,
        session_id: str | None,
        conversation_id: int | None,
        user_message: str | None = None,
        db: Session | None = None,
    ) -> AgentResponseEnvelope:
        try:
            payload = self._parse_llm_text(raw_text)
            if not isinstance(payload, dict):
                raise ValueError("OpenClaw returned a non-object payload.")
        except Exception as exc:
            return self._error_envelope(
                f"Assistant response could not be parsed safely: {exc}",
                session_id=session_id,
                conversation_id=conversation_id,
            )

        legacy_reply = payload.get("reply") or payload.get("reply_text")
        if "status" not in payload:
            payload = self._legacy_payload_to_envelope_payload(payload, raw_text=raw_text)
        if "reply" not in payload and legacy_reply:
            payload["reply"] = legacy_reply

        # Keep the planner in OpenClaw. The app-side orchestrator only validates and
        # normalizes transport/schema details here; it must not reinterpret intent.
        payload["cards"] = self._repair_cards(payload.get("cards"))
        payload["reply"] = self._sanitize_reply(payload.get("reply"))
        payload["risk_flags"] = self._coerce_string_list(payload.get("risk_flags"))
        payload["suggestions"] = self._coerce_string_list(payload.get("suggestions"))
        payload["clarification_questions"] = self._coerce_string_list(payload.get("clarification_questions"))
        payload["missing_fields"] = self._coerce_string_list(payload.get("missing_fields"))
        payload["redirect_params"] = payload.get("redirect_params") or {}
        payload["session_id"] = payload.get("session_id") or session_id
        payload_conversation_id = payload.get("conversation_id")
        if isinstance(payload_conversation_id, str) and payload_conversation_id.isdigit():
            payload["conversation_id"] = int(payload_conversation_id)
        elif isinstance(payload_conversation_id, int):
            payload["conversation_id"] = payload_conversation_id
        else:
            payload["conversation_id"] = conversation_id
        payload["source"] = "verified_assistant"

        try:
            return AgentResponseEnvelope.model_validate(payload)
        except Exception as exc:
            return self._error_envelope(
                f"Assistant response did not match the expected contract: {exc}",
                session_id=session_id,
                conversation_id=conversation_id,
            )

    def persist_visible_turns(
        self,
        db: Session,
        *,
        session_id: str,
        conversation_id: int | None,
        user_email: str,
        user_message: str,
        envelope: AgentResponseEnvelope,
    ) -> int:
        conversation: Conversation | None = crud.resolve_conversation(db, conversation_id)
        if conversation is None:
            conversation = (
                db.query(Conversation)
                .filter(Conversation.openclaw_session_id == session_id)
                .order_by(Conversation.updated_at.desc())
                .first()
            )
        if conversation is None:
            conversation = crud.create_conversation(db, session_id=session_id, user_email=user_email, intent="iam_chat")

        crud.create_chat_message(
            db,
            conversation_id=conversation.id,
            role="user",
            content=user_message,
        )
        crud.create_chat_message(
            db,
            conversation_id=conversation.id,
            role="assistant",
            content=envelope.model_dump_json(),
            case_number=envelope.case_number,
        )
        if envelope.case_number:
            case = db.query(AccessRequest).filter(AccessRequest.case_number == envelope.case_number).first()
            if case is not None and case.conversation_id is None:
                case.conversation_id = conversation.id
                db.commit()
        return conversation.public_id

    def _extract_visible_content(self, raw_content: str) -> str:
        if not raw_content:
            return ""
        try:
            payload = json.loads(raw_content)
            if isinstance(payload, dict) and "reply" in payload:
                return str(payload.get("reply") or "")
        except Exception:
            pass
        return raw_content

    def _sanitize_reply(self, reply: Any) -> str:
        text = html.unescape(str(reply or "I'm ready to help with IAM tasks.")).strip()
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:1600]

    def _coerce_string_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        items = value if isinstance(value, list) else [value]
        normalized: list[str] = []
        for item in items:
            text: str | None = None
            if isinstance(item, str):
                text = item
            elif isinstance(item, dict):
                for key in ("question", "text", "label", "title", "name", "field", "value"):
                    candidate = item.get(key)
                    if isinstance(candidate, str) and candidate.strip():
                        text = candidate
                        break
            elif item is not None:
                text = str(item)

            if text:
                cleaned = self._sanitize_reply(text)
                if cleaned:
                    normalized.append(cleaned)
        return normalized

    def _repair_cards(self, cards: Any) -> list[dict[str, Any]]:
        if not isinstance(cards, list):
            return []

        repaired: list[dict[str, Any]] = []
        for card in cards:
            if not isinstance(card, dict):
                continue

            card_type = str(card.get("card_type") or "").strip()
            if not card_type:
                continue

            if card_type == "person":
                normalized_person = self._repair_person_card(card)
                if normalized_person is not None:
                    repaired.append(normalized_person)
                continue

            if card_type == "error":
                message = card.get("message") or card.get("detail") or card.get("description") or "The assistant ran into an issue."
                repaired.append(
                    {
                        "card_type": "error",
                        "title": card.get("title") or "Assistant response issue",
                        "message": self._sanitize_reply(message),
                        "recoverable": bool(card.get("recoverable", True)),
                        "retry_label": card.get("retry_label") or "Retry",
                    }
                )
                continue

            repaired.append(card)

        return repaired

    def _repair_person_card(self, card: dict[str, Any]) -> dict[str, Any] | None:
        people: list[dict[str, Any]] = []

        raw_people = card.get("people")
        if isinstance(raw_people, list) and raw_people:
            for person in raw_people:
                normalized = self._normalize_person_entry(person)
                if normalized is not None:
                    people.append(normalized)
        else:
            matches = card.get("matches")
            if isinstance(matches, list) and matches:
                for match in matches:
                    normalized = self._normalize_person_entry(match)
                    if normalized is not None:
                        people.append(normalized)
            else:
                normalized = self._normalize_person_entry(card)
                if normalized is not None:
                    people.append(normalized)

        if not people:
            return None

        title = str(card.get("title") or ("Directory match" if len(people) == 1 else "Possible matches")).strip()
        prompt = card.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            prompt = "Click a person to load their profile context." if len(people) >= 1 else None

        expanded_sections = card.get("expanded_sections")
        if not isinstance(expanded_sections, list):
            expanded_sections = []

        return {
            "card_type": "person",
            "title": title,
            "people": people,
            "prompt": prompt,
            "expanded_sections": [str(section) for section in expanded_sections if str(section).strip()],
            "risk_score": card.get("risk_score"),
        }

    def _normalize_person_entry(self, person: Any) -> dict[str, Any] | None:
        if not isinstance(person, dict):
            return None

        display_name = person.get("display_name") or person.get("name")
        email = person.get("email") or person.get("upn")
        if not display_name or not email:
            return None

        licences = person.get("licences") or person.get("licenses") or []
        if isinstance(licences, list):
            license_count = len(licences)
        else:
            license_count = None

        assigned_apps = person.get("assigned_apps") or []
        if isinstance(assigned_apps, list):
            app_count = len(assigned_apps)
        else:
            app_count = None

        evidence: list[str] = []
        if app_count:
            evidence.append(f"{app_count} apps")
        if license_count:
            evidence.append(f"{license_count} licences")
        office_location = person.get("office_location")
        if office_location:
            evidence.append(str(office_location))

        return {
            "id": person.get("id"),
            "display_name": str(display_name),
            "email": str(email),
            "job_title": person.get("job_title") or person.get("title"),
            "department": person.get("department"),
            "office_location": office_location,
            "account_enabled": person.get("account_enabled"),
            "evidence": evidence,
            "app_count": app_count,
            "license_count": license_count,
            "application_preview": [str(value) for value in person.get("application_preview") or [] if str(value).strip()],
            "license_preview": [str(value) for value in person.get("license_preview") or [] if str(value).strip()],
            "group_count": person.get("group_count"),
            "device_count": person.get("device_count"),
            "monthly_license_cost": person.get("monthly_license_cost"),
            "warnings": [str(value) for value in person.get("warnings") or [] if str(value).strip()],
        }

    def _inject_lookup_person_card(
        self,
        *,
        payload: dict[str, Any],
        raw_text: str,
        user_message: str | None,
        db: Session | None,
    ) -> None:
        if db is None:
            return

        cards = payload.get("cards")
        if any(isinstance(card, dict) and card.get("card_type") == "person" for card in cards or []):
            return

        status = str(payload.get("status") or "").strip().lower()
        action = str(payload.get("action") or "").strip().lower()
        if status in {"action_complete", "error"} or action in {"create_case", "approve", "reject"}:
            return

        query = self._derive_lookup_query(payload=payload, raw_text=raw_text, user_message=user_message)
        if not query:
            return
        if not self._looks_like_identity_query(query, user_message, payload, raw_text):
            return

        try:
            from app.tools import entitlements_tool_logic, search_user_tool_logic

            search_result = search_user_tool_logic(db, query)
        except Exception:
            return

        if not search_result.success or not search_result.matches:
            return

        people = [self._search_match_to_person(match) for match in search_result.matches]
        people = [person for person in people if person is not None]
        if not people:
            return

        if len(people) == 1:
            try:
                entitlements = entitlements_tool_logic(db, people[0]["email"])
            except Exception:
                entitlements = None
            if entitlements is not None and getattr(entitlements, "success", False):
                app_names = [str(value) for value in entitlements.assigned_apps if str(value).strip()]
                license_names = [str(item.name) for item in entitlements.licences if getattr(item, "name", None)]
                group_count = entitlements.groups_count if entitlements.groups_count is not None else len(entitlements.groups)
                device_count = entitlements.devices_count if entitlements.devices_count is not None else len(entitlements.devices)
                warnings: list[str] = []
                if device_count == 0:
                    warnings.append("No registered devices found")
                people[0]["app_count"] = len(app_names)
                people[0]["license_count"] = len(license_names)
                people[0]["application_preview"] = app_names[:10]
                people[0]["license_preview"] = license_names[:6]
                people[0]["group_count"] = group_count
                people[0]["device_count"] = device_count
                people[0]["monthly_license_cost"] = entitlements.licence_cost_monthly
                people[0]["warnings"] = warnings
                evidence = [
                    f"{len(app_names)} apps",
                    f"{len(license_names)} licences",
                    f"{group_count} groups",
                ]
                if device_count is not None:
                    evidence.append(f"{device_count} devices")
                if people[0].get("office_location"):
                    evidence.append(str(people[0]["office_location"]))
                people[0]["evidence"] = evidence

        synthesized_card = {
            "card_type": "person",
            "title": "Possible matches" if len(people) > 1 else "Directory match",
            "prompt": (
                "Choose the right person and I will load their full profile context."
                if len(people) > 1
                else "Select the person to load their profile context."
            ),
            "people": people,
            "expanded_sections": [],
        }

        payload["cards"] = [synthesized_card, *(cards or [])]
        if len(people) > 1:
            payload["status"] = "needs_clarification"
            payload["reply"] = f'I found {len(people)} matches for "{query}". Choose the right person and I will load their profile.'
            missing_fields = payload.get("missing_fields")
            if not isinstance(missing_fields, list):
                missing_fields = []
            if "employee_identity" not in missing_fields:
                missing_fields.append("employee_identity")
            payload["missing_fields"] = missing_fields
        else:
            payload["reply"] = f'Here is the access profile for {people[0]["display_name"]}.'

    def _looks_like_identity_query(self, query: str, user_message: str | None, payload: dict[str, Any], raw_text: str) -> bool:
        cleaned = re.sub(r"\s+", " ", (query or "")).strip(" .,'\"")
        if len(cleaned) < 2:
            return False

        lowered = cleaned.lower()
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", lowered):
            return True

        if payload.get("employee_query"):
            return True

        raw_sources = " ".join(
            str(value or "")
            for value in [payload.get("reply"), payload.get("reply_text"), raw_text]
        ).lower()
        if "matches for" in raw_sources or "directory match" in raw_sources:
            return True

        tokens = re.findall(r"[a-z0-9@.'-]+", lowered)
        if not tokens or len(tokens) > 5:
            return False

        blocked_terms = {
            "access",
            "app",
            "apps",
            "application",
            "applications",
            "permission",
            "permissions",
            "role",
            "roles",
            "group",
            "groups",
            "team",
            "teams",
            "department",
            "departments",
            "status",
            "stats",
            "dashboard",
            "approval",
            "approvals",
            "approve",
            "reject",
            "remove",
            "add",
            "create",
            "case",
            "cases",
            "request",
            "requests",
            "vdi",
            "intern",
            "interns",
            "student",
            "students",
            "employee",
            "employees",
            "all",
        }
        if any(token in blocked_terms for token in tokens):
            return False

        # A synthetic person-card fallback should only trigger for true identity lookups.
        # Generic "find access for X" and workflow prompts should stay as clarification text.
        if isinstance(user_message, str):
            normalized_message = re.sub(r"\s+", " ", user_message).strip().lower()
            workflow_patterns = [
                r"\b(find|show|get|check)\b.+\b(access|permission|permissions|apps?|status|vdi)\b",
                r"\b(add|remove|approve|reject|create)\b",
                r"\bfor\s+(interns?|students?|employees?|team|department)\b",
            ]
            if any(re.search(pattern, normalized_message) for pattern in workflow_patterns):
                return False

        return True

    def _derive_lookup_query(
        self,
        *,
        payload: dict[str, Any],
        raw_text: str,
        user_message: str | None,
    ) -> str | None:
        candidate = payload.get("employee_query")
        if isinstance(candidate, str):
            cleaned = re.sub(r"\s+", " ", candidate).strip(" '\"")
            if len(cleaned) >= 2:
                return cleaned

        raw_sources = [
            payload.get("reply"),
            payload.get("reply_text"),
            raw_text,
        ]
        quoted_patterns = [
            r'matches?\s+for\s+["\']([^"\']+)["\']',
            r'match(?:es)?\s+for\s+`([^`]+)`',
            r'found\s+\d+\s+matches?\s+for\s+([A-Za-z][A-Za-z .\'-]{1,80})',
        ]

        for source in raw_sources:
            if not isinstance(source, str):
                continue
            for pattern in quoted_patterns:
                match = re.search(pattern, source, re.IGNORECASE)
                if match:
                    cleaned = re.sub(r"\s+", " ", match.group(1)).strip(" .,'\"")
                    if len(cleaned) >= 2:
                        return cleaned

        if not isinstance(user_message, str):
            return None

        normalized = re.sub(r"\s+", " ", user_message).strip()
        extraction_patterns = [
            r"(?i)(?:find|fins|lookup|look up|show|get|fetch)\s+(?:me\s+)?(?:details?\s+of\s+)?(.+)$",
            r"(?i)(?:who\s+is|search\s+for)\s+(.+)$",
        ]
        for pattern in extraction_patterns:
            match = re.search(pattern, normalized)
            if not match:
                continue
            cleaned = re.sub(r"\s+", " ", match.group(1)).strip(" .,'\"")
            cleaned = re.sub(r"(?i)^(please|hey|help me)\s+", "", cleaned).strip(" .,'\"")
            if len(cleaned) >= 2:
                return cleaned
        return None

    def _search_match_to_person(self, match: Any) -> dict[str, Any] | None:
        if hasattr(match, "model_dump"):
            payload = match.model_dump()
        elif isinstance(match, dict):
            payload = match
        else:
            return None

        evidence: list[str] = []
        title = payload.get("title")
        department = payload.get("department")
        office_location = payload.get("office_location")
        if title:
            evidence.append(str(title))
        if department:
            evidence.append(str(department))
        if office_location:
            evidence.append(str(office_location))

        return {
            "id": None,
            "display_name": str(payload.get("name") or payload.get("upn") or "Unknown person"),
            "email": str(payload.get("upn") or ""),
            "job_title": title,
            "department": department,
            "office_location": office_location,
            "account_enabled": None,
            "evidence": evidence,
            "app_count": None,
            "license_count": None,
            "application_preview": [],
            "license_preview": [],
            "group_count": None,
            "device_count": None,
            "monthly_license_cost": payload.get("licence_cost_monthly"),
            "warnings": [],
        }

    def _compact_person_reply(self, reply: Any, cards: list[dict[str, Any]]) -> str:
        person_cards = [card for card in cards if isinstance(card, dict) and card.get("card_type") == "person"]
        if not person_cards:
            return str(reply or "")

        primary = person_cards[0]
        people = primary.get("people") or []
        if not isinstance(people, list) or not people:
            return str(reply or "")

        raw_reply = str(reply or "").strip()
        if len(people) > 1:
            return raw_reply if len(raw_reply) <= 220 else f'I found {len(people)} possible matches. Choose the right person below.'

        first = people[0]
        name = first.get("display_name") or "this user"
        if len(raw_reply) > 280 or "**" in raw_reply or "Assigned Applications" in raw_reply or "Licences" in raw_reply:
            return f"Here is the access summary for {name}."
        return raw_reply or f"Here is the access summary for {name}."

    def _legacy_payload_to_envelope_payload(self, payload: dict[str, Any], raw_text: str) -> dict[str, Any]:
        status = "ok"
        if payload.get("missing_fields"):
            status = "needs_clarification"
        if payload.get("action") in {"created", "approved", "rejected", "completed"} or payload.get("case_number"):
            status = "action_complete"
        if payload.get("error"):
            status = "error"

        cards: list[dict[str, Any]] = []
        for existing_card in payload.get("cards") or []:
            if isinstance(existing_card, dict) and existing_card.get("card_type"):
                cards.append(existing_card)

        case_number = payload.get("case_number")
        cases = payload.get("cases") or []
        if case_number and not any(card.get("card_type") == "case" for card in cards):
            cards.append(
                {
                    "card_type": "case",
                    "title": f"Case {case_number}",
                    "case_number": case_number,
                    "status": payload.get("action") or "pending",
                    "application": cases[0].get("application") if cases and isinstance(cases[0], dict) else None,
                    "jira_ticket_url": cases[0].get("jira_url") if cases and isinstance(cases[0], dict) else None,
                    "summary": "Case created through the IAM backend.",
                }
            )

        suggestions = [str(value) for value in payload.get("suggestions") or payload.get("suggested_apps") or [] if str(value).strip()]
        if suggestions and not any(card.get("card_type") == "suggestion" for card in cards):
            cards.append(
                {
                    "card_type": "suggestion",
                    "title": "Suggested follow-ups",
                    "items": [
                        {
                            "application": suggestion,
                            "permission_level": payload.get("permission_level") or "Review",
                            "confidence": "suggested",
                            "selected": False,
                        }
                        for suggestion in suggestions[:6]
                    ],
                    "based_on": "legacy-normalization",
                }
            )

        reply = payload.get("reply") or payload.get("reply_text") or raw_text
        return {
            "status": status,
            "reply": reply,
            "cards": cards,
            "risk_flags": [str(value) for value in payload.get("risk_flags") or [] if str(value).strip()],
            "suggestions": suggestions,
            "missing_fields": [str(value) for value in payload.get("missing_fields") or [] if str(value).strip()],
            "action": payload.get("action") or payload.get("intent"),
            "case_number": case_number,
        }

    def _error_envelope(
        self,
        message: str,
        *,
        session_id: str | None,
        conversation_id: int | None,
    ) -> AgentResponseEnvelope:
        safe_message = self._sanitize_reply(message)
        return AgentResponseEnvelope(
            status=AgentStatus.error,
            reply=safe_message,
            cards=[
                ErrorCard(
                    title="Assistant response issue",
                    message=safe_message,
                    recoverable=True,
                    retry_label="Retry",
                )
            ],
            session_id=session_id,
            conversation_id=conversation_id,
            source="verified_assistant",
        )

    def inject_context(self, message: str, session_id: str, user_email: str, db: Session) -> dict:
        context: dict[str, object] = {
            "org_apps": ORG_APPS,
            "requesting_user": user_email,
            "current_time": datetime.now(timezone.utc).isoformat(),
        }

        emails_found = re.findall(r"[\w.\-+]+@[\w.\-]+\.\w{2,}", message)
        case_numbers = [value.upper() for value in re.findall(r"EASYO-\d+", message, re.IGNORECASE)]

        if emails_found:
            context["detected_emails"] = emails_found

        if case_numbers:
            context["detected_case_numbers"] = case_numbers
            details = []
            for case_number in case_numbers[:3]:
                case = crud.get_access_request(db, case_number)
                if case is None:
                    continue
                details.append(
                    {
                        "case_number": case.case_number,
                        "employee_name": case.employee_name,
                        "employee_email": case.employee_email,
                        "application": case.application,
                        "permission_level": case.permission_level,
                        "status": case.status,
                        "priority": case.priority,
                    }
                )
            if details:
                context["case_details"] = details

        resolved_apps: list[str] = []
        lowered = message.lower()
        for alias, canonical in APP_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", lowered) and canonical not in resolved_apps:
                resolved_apps.append(canonical)
        if resolved_apps:
            context["detected_apps"] = resolved_apps

        try:
            context["dashboard_stats"] = crud.get_dashboard_stats(db)
        except Exception:
            pass

        conversation = (
            db.query(Conversation)
            .filter(Conversation.openclaw_session_id == session_id)
            .order_by(Conversation.started_at.desc())
            .first()
        )
        if conversation is not None:
            recent_messages = (
                db.query(ChatMessage)
                .filter(ChatMessage.conversation_id == conversation.id)
                .order_by(ChatMessage.created_at.desc())
                .limit(6)
                .all()
            )
            if recent_messages:
                context["conversation_history"] = [
                    {"role": message_row.role, "content": message_row.content[:300]}
                    for message_row in reversed(recent_messages)
                ]

        return context

    def build_prompt(self, message: str, context: dict) -> tuple[str, str]:
        system = """You are the IAM Governance assistant for an enterprise organization.
You help IT teams manage employee access requests, onboarding, offboarding, approvals, and status lookups.

You understand common abbreviations:
sf/sfdc=Salesforce, gh=GitHub Enterprise, ms teams=Microsoft Teams,
sp=SharePoint, od=OneDrive, wd=Workday, cc=Adobe Creative Cloud.

Important behavioral rules:
- The backend is the source of truth for employee existence, employee matching, approvals, case status, and case creation.
- Never claim a person was not found in the directory. If identity is uncertain, set employee_query and let the backend verify.
- Never claim a request or approval was completed. The backend decides and will format the final confirmation.
- If the user types a noisy or misspelled name, infer the most likely clean employee_query you can, but stay conservative.
- If the user asks to find, check, review, inspect, or show what someone has, prefer `lookup` unless they clearly asked to create or approve something.
- Preserve the best employee hint you can even when the text is noisy. Do not drop a plausible name just because spelling looks imperfect.
- If app, permission, or identity is ambiguous, leave that field unresolved and let the backend clarify.
- Use reply_text only for neutral follow-up guidance, not for definitive system outcomes the backend has not confirmed.

You ALWAYS return valid JSON matching this exact schema.
No prose. No explanation. Only JSON.

RETURN SCHEMA:
{
  "intent": "add_access|remove_access|approval|status_check|stats|lookup|general",
  "employee_query": "name or partial name mentioned, or null",
  "employee_email": "confirmed full email if explicitly provided, else null",
  "applications": ["resolved app names"],
  "permission_level": "Read|Write|Admin|Owner|null",
  "duration": "permanent|temporary|null",
  "justification": "business reason if provided, else null",
  "case_numbers": ["EASYO-xxx list if mentioned"],
  "approval_action": "approve|reject|null",
  "missing_fields": ["fields still needed before an action can be taken"],
  "risk_flags": ["anomalies or concerns"],
  "suggested_apps": ["additional apps to suggest based on role patterns"],
  "reply_text": "friendly, concise user-facing reply, max 3 sentences"
}"""

        context_blob = json.dumps(context, indent=2, default=str)
        user_prompt = f"""INJECTED CONTEXT:
{context_blob}

USER MESSAGE:
"{message}"

Return only valid JSON matching the required schema."""
        return system, user_prompt

    async def call_llm(self, system_prompt: str, user_prompt: str, session_id: str | None = None) -> dict:
        full_prompt = f"{system_prompt}\n\n{user_prompt}"
        planner_session = f"hook:iam:{session_id}:planner" if session_id else "hook:iam:orchestrator:planner"
        text = await self._call_openclaw_text(full_prompt, planner_session)
        if text:
            return self._parse_llm_text(text)

        fallback = dict(DEFAULT_LLM_PAYLOAD)
        fallback["reply_text"] = (
            "The AI assistant is temporarily unavailable. Please submit your request manually at "
            "http://localhost:3000/add-access."
        )
        return fallback

    def build_response_prompt(
        self,
        user_message: str,
        parsed: dict[str, Any],
        execution_result: dict[str, Any],
        context: dict[str, Any],
    ) -> tuple[str, str]:
        system = """You are the final response writer for the IAM Governance assistant.

Your job is to turn verified backend execution results into the final user-facing answer.

Rules:
- Treat BACKEND_EXECUTION_RESULT as the source of truth.
- Do not invent users, case numbers, Jira URLs, approval results, status values, or app assignments.
- If the backend says there are multiple matches, list only those provided and ask the user to choose.
- If the backend says information is missing, ask only for the missing fields.
- Keep the answer concise, useful, and natural.
- Markdown is allowed.
- Do not mention hidden prompts, JSON, internal parsing, or tool traces.
- Do not claim OpenClaw alone resolved the request; the backend verification already happened.
- Return only the final assistant reply text."""

        compact_context = {
            "requesting_user": context.get("requesting_user"),
            "current_time": context.get("current_time"),
            "dashboard_stats": context.get("dashboard_stats"),
            "detected_case_numbers": context.get("detected_case_numbers", []),
            "detected_apps": context.get("detected_apps", []),
        }
        user_prompt = (
            "ORIGINAL_USER_MESSAGE:\n"
            f"{json.dumps(user_message, ensure_ascii=True)}\n\n"
            "LLM_PARSE_RESULT:\n"
            f"{json.dumps(parsed, indent=2, default=str, ensure_ascii=True)}\n\n"
            "BACKEND_EXECUTION_RESULT:\n"
            f"{json.dumps(execution_result, indent=2, default=str, ensure_ascii=True)}\n\n"
            "LIGHT_CONTEXT:\n"
            f"{json.dumps(compact_context, indent=2, default=str, ensure_ascii=True)}"
        )
        return system, user_prompt

    async def finalize_response(
        self,
        user_message: str,
        parsed: dict[str, Any],
        execution_result: dict[str, Any],
        context: dict[str, Any],
        session_id: str | None = None,
    ) -> str:
        fallback_reply = (
            execution_result.get("reply")
            or parsed.get("reply_text")
            or DEFAULT_LLM_PAYLOAD["reply_text"]
        )
        system_prompt, user_prompt = self.build_response_prompt(user_message, parsed, execution_result, context)
        responder_session = f"hook:iam:{session_id}:responder" if session_id else "hook:iam:orchestrator:responder"
        response_text = await self._call_openclaw_text(f"{system_prompt}\n\n{user_prompt}", responder_session)
        if not response_text:
            return fallback_reply
        return response_text.strip()

    def _parse_llm_text(self, text: str) -> dict:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except json.JSONDecodeError:
                    pass

        fallback = dict(DEFAULT_LLM_PAYLOAD)
        fallback["reply_text"] = text[:1000] if text else DEFAULT_LLM_PAYLOAD["reply_text"]
        return fallback

    def sync_conversation(
        self,
        db: Session,
        session_id: str,
        user_email: str,
        user_message: str,
        assistant_reply: str,
        case_number: str | None = None,
    ) -> str:
        conversation = (
            db.query(Conversation)
            .filter(Conversation.openclaw_session_id == session_id)
            .order_by(Conversation.started_at.desc())
            .first()
        )

        if conversation is None:
            conversation = Conversation(
                openclaw_session_id=session_id,
                user_email=user_email,
                intent="iam_chat",
            )
            db.add(conversation)
            db.commit()
            db.refresh(conversation)

        db.add(
            ChatMessage(
                conversation_id=conversation.id,
                role="user",
                content=user_message,
            )
        )
        db.add(
            ChatMessage(
                conversation_id=conversation.id,
                role="assistant",
                content=assistant_reply,
                case_number=case_number,
            )
        )
        conversation.updated_at = datetime.utcnow()

        if case_number:
            case = (
                db.query(AccessRequest)
                .filter(AccessRequest.case_number == case_number)
                .first()
            )
            if case is not None and case.conversation_id is None:
                case.conversation_id = conversation.id

        db.commit()
        return str(conversation.id)
