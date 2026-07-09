from __future__ import annotations

from datetime import datetime, timezone
from html import escape
import json
from urllib.parse import urlencode

import httpx

from app.config import settings
from app.graph_client import GRAPH_BASE_URL, get_token
from app.models import AccessRequest
from app.schemas import CaseCreate


def _graph_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _resolve_graph_channel_id(token: str) -> str | None:
    if settings.teams_graph_channel_id:
        return settings.teams_graph_channel_id

    if not settings.teams_graph_team_id:
        return None

    channel_name = (settings.teams_graph_channel_name or "General").strip().lower()
    if not channel_name:
        channel_name = "general"

    with httpx.Client(timeout=10.0) as client:
        response = client.get(
            f"{GRAPH_BASE_URL}/teams/{settings.teams_graph_team_id}/channels",
            headers=_graph_headers(token),
            params={"$select": "id,displayName"},
        )
        response.raise_for_status()
        for item in response.json().get("value", []):
            if (item.get("displayName") or "").strip().lower() == channel_name:
                return item.get("id")

    return None


def _get_graph_user_identity(token: str, email: str, display_name: str | None = None) -> dict[str, str] | None:
    cleaned_email = email.strip()
    cleaned_name = (display_name or "").strip()
    if not cleaned_email and not cleaned_name:
        return None
    escaped_name = cleaned_name.replace("'", "''")

    with httpx.Client(timeout=10.0) as client:
        if cleaned_email:
            response = client.get(
                f"{GRAPH_BASE_URL}/users",
                headers=_graph_headers(token),
                params={
                    "$filter": f"mail eq '{cleaned_email}' or userPrincipalName eq '{cleaned_email}'",
                    "$select": "id,displayName,userPrincipalName,mail",
                    "$top": "1",
                },
            )
            response.raise_for_status()
            values = response.json().get("value", [])
            if values:
                user = values[0]
                return {
                    "id": user.get("id") or "",
                    "display_name": user.get("displayName") or cleaned_name or cleaned_email,
                    "email": user.get("userPrincipalName") or user.get("mail") or cleaned_email,
                }

        if cleaned_name:
            exact_response = client.get(
                f"{GRAPH_BASE_URL}/users",
                headers=_graph_headers(token),
                params={
                    "$filter": f"displayName eq '{escaped_name}'",
                    "$select": "id,displayName,userPrincipalName,mail",
                    "$top": "1",
                },
            )
            exact_response.raise_for_status()
            exact_values = exact_response.json().get("value", [])
            if exact_values:
                user = exact_values[0]
                return {
                    "id": user.get("id") or "",
                    "display_name": user.get("displayName") or cleaned_name,
                    "email": user.get("userPrincipalName") or user.get("mail") or cleaned_email,
                }

            startswith_response = client.get(
                f"{GRAPH_BASE_URL}/users",
                headers=_graph_headers(token),
                params={
                    "$filter": f"startswith(displayName,'{escaped_name}')",
                    "$select": "id,displayName,userPrincipalName,mail",
                    "$top": "5",
                },
            )
            startswith_response.raise_for_status()
            startswith_values = startswith_response.json().get("value", [])
            if startswith_values:
                user = startswith_values[0]
                return {
                    "id": user.get("id") or "",
                    "display_name": user.get("displayName") or cleaned_name,
                    "email": user.get("userPrincipalName") or user.get("mail") or cleaned_email,
                }

    return None


def _send_graph_channel_message(
    title: str,
    text: str,
    facts: list[dict[str, str]],
    actions: list[tuple[str, str]],
    *,
    recipient_email: str | None = None,
    recipient_name: str | None = None,
    mention_recipient: bool = False,
) -> tuple[bool, str]:
    if not settings.teams_graph_team_id:
        return (False, "Teams Graph channel is not configured.")

    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Teams Graph auth failed: {exc}")

    try:
        channel_id = _resolve_graph_channel_id(token)
        if not channel_id:
            return (False, "Teams Graph channel could not be resolved.")

        facts_html = "".join(
            f"<li><strong>{escape(fact['name'])}:</strong> {escape(fact['value'] or '')}</li>"
            for fact in facts
        )
        actions_html = "".join(
            f'<li><a href="{escape(url, quote=True)}">{escape(label)}</a></li>'
            for label, url in actions
            if url
        )
        mentions: list[dict[str, object]] = []
        lead_html = ""
        if mention_recipient and recipient_email:
            mentioned_user = _get_graph_user_identity(token, recipient_email, recipient_name)
            if mentioned_user and mentioned_user["id"]:
                mention_text = mentioned_user["display_name"]
                mentions.append(
                    {
                        "id": 0,
                        "mentionText": mention_text,
                        "mentioned": {
                            "user": {
                                "id": mentioned_user["id"],
                                "displayName": mention_text,
                                "userIdentityType": "aadUser",
                            }
                        },
                    }
                )
                lead_html = (
                    f'<p><strong><at id="0">{escape(mention_text)}</at></strong> '
                    "this request is assigned to you.</p>"
                )
            else:
                lead_html = f"<p><strong>@{escape(recipient_email)}</strong> this request is assigned to you.</p>"
        body_html = (
            f"<h3>{escape(title)}</h3>"
            f"{lead_html}"
            f"<p>{escape(text)}</p>"
            f"<ul>{facts_html}</ul>"
            f"{f'<p>Links:</p><ul>{actions_html}</ul>' if actions_html else ''}"
        )

        payload = {
            "subject": title,
            "summary": text,
            "body": {
                "contentType": "html",
                "content": body_html,
            },
            "mentions": mentions,
        }

        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{GRAPH_BASE_URL}/teams/{settings.teams_graph_team_id}/channels/{channel_id}/messages",
                headers=_graph_headers(token),
                json=payload,
            )
            response.raise_for_status()
        return (True, "Teams Graph notification sent.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Teams Graph notification failed: {exc}")


def _send_graph_channel_adaptive_card(card: dict, title: str, summary: str) -> tuple[bool, str]:
    if not settings.teams_graph_team_id:
        return (False, "Teams Graph channel is not configured.")

    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Teams Graph auth failed: {exc}")

    try:
        channel_id = _resolve_graph_channel_id(token)
        if not channel_id:
            return (False, "Teams Graph channel could not be resolved.")

        attachment_id = "approvalCard"
        payload = {
            "subject": title,
            "summary": summary,
            "body": {
                "contentType": "html",
                "content": f'<attachment id="{attachment_id}"></attachment>',
            },
            "attachments": [
                {
                    "id": attachment_id,
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": json.dumps(card),
                }
            ],
        }

        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{GRAPH_BASE_URL}/teams/{settings.teams_graph_team_id}/channels/{channel_id}/messages",
                headers=_graph_headers(token),
                json=payload,
            )
            response.raise_for_status()
        return (True, "Teams Graph adaptive card sent.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Teams Graph adaptive card failed: {exc}")


def _dashboard_url() -> str:
    return (settings.dashboard_url or settings.next_public_app_url or "http://localhost:3000").rstrip("/")


def send_approval_email_notification(
    *,
    recipient_email: str,
    case_number: str,
    case: AccessRequest,
    apps: list[str] | None = None,
    action_type: str = "access",
    justification: str = "",
    jira_url: str = "",
) -> tuple[bool, str]:
    if not settings.approval_emails_enabled:
        return (False, "Approval email notifications are disabled.")

    sender = settings.approval_email_sender or settings.graph_user_email or settings.default_operator_email
    if not sender:
        return (False, "Approval email sender is not configured.")

    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Approval email auth failed: {exc}")

    base_url = _dashboard_url()
    approvals_url = f"{base_url}/approvals?{urlencode({'case': case_number})}"
    case_url = f"{base_url}/cases/{case_number}"
    access_items = [item for item in (apps or []) if item]
    if not access_items and case.application:
        access_items = [item.strip() for item in case.application.split(",") if item.strip()]
    access_html = "".join(f"<li>{escape(item)}</li>" for item in access_items[:20])
    if len(access_items) > 20:
        access_html += f"<li>+{len(access_items) - 20} more</li>"
    jira_link = ""
    if jira_url or case.jira_ticket_url:
        escaped_jira_url = escape(jira_url or case.jira_ticket_url or "", quote=True)
        jira_link = f' | <a href="{escaped_jira_url}">Open Jira ticket</a>'

    html = (
        f"<p>Hello,</p>"
        f"<p>An IAM approval request is assigned to you.</p>"
        f"<ul>"
        f"<li><strong>Case:</strong> {escape(case_number)}</li>"
        f"<li><strong>Request type:</strong> {escape(action_type.replace('_', ' '))}</li>"
        f"<li><strong>Employee:</strong> {escape(case.employee_name)} ({escape(case.employee_email)})</li>"
        f"<li><strong>Requested by:</strong> {escape(case.requested_by_name)} ({escape(case.requested_by_email)})</li>"
        f"<li><strong>Priority:</strong> {escape(case.priority.capitalize())}</li>"
        f"</ul>"
        f"{f'<p><strong>Selected access:</strong></p><ul>{access_html}</ul>' if access_html else ''}"
        f"<p><strong>Justification:</strong><br />{escape(justification or case.business_justification or 'Not provided')}</p>"
        f"<p><a href=\"{escape(approvals_url, quote=True)}\">Open approval</a> | "
        f"<a href=\"{escape(case_url, quote=True)}\">Open IAM case</a>"
        f"{jira_link}</p>"
    )

    payload = {
        "message": {
            "subject": f"Approval requested - {case_number}",
            "body": {"contentType": "HTML", "content": html},
            "toRecipients": [{"emailAddress": {"address": recipient_email}}],
        },
        "saveToSentItems": "true",
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(
                f"{GRAPH_BASE_URL}/users/{sender}/sendMail",
                headers=_graph_headers(token),
                json=payload,
            )
            response.raise_for_status()
        return (True, "Approval email sent.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Approval email failed: {exc}")


def _build_approval_card(
    *,
    case_number: str,
    recipient_email: str,
    case: AccessRequest,
    apps: list[str] | None = None,
    action_type: str = "access",
    justification: str = "",
    jira_url: str = "",
) -> dict:
    base_url = _dashboard_url()
    approve_url = f"{base_url}/approvals?{urlencode({'case': case_number, 'action': 'approve'})}"
    reject_url = f"{base_url}/approvals?{urlencode({'case': case_number, 'action': 'reject'})}"
    case_url = f"{base_url}/cases/{case_number}"
    app_list = [item for item in (apps or []) if item]
    if not app_list and case.application:
        app_list = [item.strip() for item in case.application.split(",") if item.strip()]
    app_summary = ", ".join(app_list[:8])
    if len(app_list) > 8:
        app_summary = f"{app_summary} + {len(app_list) - 8} more"

    actions = [
        {"type": "Action.OpenUrl", "title": "Approve", "url": approve_url, "style": "positive"},
        {"type": "Action.OpenUrl", "title": "Reject", "url": reject_url, "style": "destructive"},
        {"type": "Action.OpenUrl", "title": "Open IAM Case", "url": case_url},
    ]
    if jira_url or case.jira_ticket_url:
        actions.append({"type": "Action.OpenUrl", "title": "Open Jira Ticket", "url": jira_url or case.jira_ticket_url})

    return {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": f"Approval requested - {case_number}",
                "weight": "Bolder",
                "size": "Medium",
                "wrap": True,
            },
            {
                "type": "TextBlock",
                "text": f"{case.requested_by_name} requested {action_type.replace('_', ' ')} approval for {case.employee_name}.",
                "wrap": True,
            },
            {
                "type": "FactSet",
                "facts": [
                    {"title": "Approver", "value": recipient_email},
                    {"title": "Employee", "value": f"{case.employee_name} ({case.employee_email})"},
                    {"title": "Access", "value": app_summary or case.application or "Access request"},
                    {"title": "Priority", "value": case.priority.capitalize()},
                    {"title": "Justification", "value": justification or case.business_justification or "Not provided"},
                ],
            },
        ],
        "actions": actions,
    }


def send_owner_email(recipient_email: str, subject: str, html_body: str) -> tuple[bool, str]:
    """Send a one-off HTML email to any recipient via Graph sendMail (fail-soft).

    Reused by scheduled app-review notifications (reminder / finished / test)."""
    recipient = (recipient_email or "").strip()
    if not recipient:
        return (False, "No recipient email.")

    sender = settings.approval_email_sender or settings.graph_user_email or settings.default_operator_email
    if not sender:
        return (False, "Email sender is not configured (set APPROVAL_EMAIL_SENDER or GRAPH_USER_EMAIL).")

    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Email auth failed: {exc}")

    payload = {
        "message": {
            "subject": subject,
            "body": {"contentType": "HTML", "content": html_body},
            "toRecipients": [{"emailAddress": {"address": recipient}}],
        },
        "saveToSentItems": "true",
    }
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(
                f"{GRAPH_BASE_URL}/users/{sender}/sendMail",
                headers=_graph_headers(token),
                json=payload,
            )
            response.raise_for_status()
        return (True, f"Email sent to {recipient}.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Email failed: {exc}")


def _resolve_owner_mention(owner_email: str | None, owner_name: str | None) -> dict[str, str] | None:
    """Look up the owner's Entra identity so an Adaptive Card can @mention them.

    Returns {"id", "name"} for the mention entity, or None if unresolved (fail-soft).
    Note: a mention only pings if the owner is a member of the team; otherwise it
    renders as plain text."""
    email = (owner_email or "").strip()
    if not email:
        return None
    try:
        token = get_token()
        identity = _get_graph_user_identity(token, email, owner_name)
    except Exception:  # pragma: no cover - external integration safety
        return None
    if not identity or not identity.get("id"):
        return None
    return {"id": identity["id"], "name": identity.get("display_name") or owner_name or email}


def send_review_teams_notification(
    *,
    title: str,
    text: str,
    facts: list[dict[str, str]],
    actions: list[tuple[str, str]],
    owner_email: str | None = None,
    owner_name: str | None = None,
) -> tuple[bool, str]:
    """Post an app-review notification to Teams (fail-soft).

    Delivery order (all work app-only / for guest tenants):
      1. Power Automate "Workflows" webhook (Adaptive Card) — TEAMS_WORKFLOW_URL
      2. Legacy O365 Incoming Webhook (MessageCard) — TEAMS_WEBHOOK_URL
      3. Graph channel post with @mention (needs app consent; 403s for guests)."""
    workflow_url = settings.teams_workflow_url
    if workflow_url:
        body: list[dict[str, object]] = [
            {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True},
        ]

        # Resolve the owner so we can @mention them (fail-soft: skip mention on any error).
        mention = _resolve_owner_mention(owner_email, owner_name)
        if mention:
            at_tag = f"<at>{mention['name']}</at>"
            body.append(
                {
                    "type": "TextBlock",
                    "text": f"{at_tag} — you own the application(s) in this review.",
                    "wrap": True,
                    "spacing": "Small",
                }
            )

        body.append({"type": "TextBlock", "text": text, "wrap": True, "spacing": "Small"})
        body.append(
            {
                "type": "FactSet",
                "facts": [{"title": f["name"], "value": str(f.get("value", ""))} for f in facts],
            }
        )

        card: dict[str, object] = {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4",
            "body": body,
            "actions": [
                {"type": "Action.OpenUrl", "title": label, "url": url}
                for label, url in actions
                if url
            ],
        }
        if mention:
            card["msteams"] = {
                "entities": [
                    {
                        "type": "mention",
                        "text": f"<at>{mention['name']}</at>",
                        "mentioned": {"id": mention["id"], "name": mention["name"]},
                    }
                ]
            }

        payload = {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": card,
                }
            ],
        }
        try:
            with httpx.Client(timeout=10.0, verify=settings.teams_webhook_verify_ssl) as client:
                response = client.post(workflow_url, json=payload)
                response.raise_for_status()
            return (True, "Teams notification sent (workflow).")
        except Exception as exc:  # pragma: no cover - external integration safety
            return (False, f"Teams workflow webhook failed: {exc}")

    webhook_url = settings.teams_webhook_url
    if webhook_url:
        payload = {
            "@type": "MessageCard",
            "@context": "https://schema.org/extensions",
            "summary": title,
            "themeColor": "4f46e5",
            "title": title,
            "text": text,
            "sections": [{"facts": facts, "markdown": True}],
            "potentialAction": [
                {"@type": "OpenUri", "name": label, "targets": [{"os": "default", "uri": url}]}
                for label, url in actions
                if url
            ],
        }
        try:
            with httpx.Client(timeout=10.0, verify=settings.teams_webhook_verify_ssl) as client:
                response = client.post(webhook_url, json=payload)
                response.raise_for_status()
            return (True, "Teams notification sent (webhook).")
        except Exception as exc:  # pragma: no cover - external integration safety
            return (False, f"Teams webhook failed: {exc}")

    # No webhook configured: attempt the Graph channel post (needs app consent; will
    # 403 for guest/external app-only tokens).
    return _send_graph_channel_message(
        title=title,
        text=text,
        facts=facts,
        actions=actions,
        recipient_email=owner_email,
        recipient_name=owner_name,
        mention_recipient=bool(owner_email),
    )


def send_cost_teams_notification(
    *,
    title: str,
    text: str,
    facts: list[dict[str, str]],
    actions: list[tuple[str, str]],
) -> tuple[bool, str]:
    """Post a Cost Optimization alert (e.g. a spend anomaly) to its OWN dedicated
    Power Automate flow / Teams channel.

    Deliberately isolated from ``send_review_teams_notification``: it uses
    ``COST_TEAMS_WORKFLOW_URL`` only and never falls back to the access-review
    channel or the Graph channel, so cost alerts stay in their intended place.
    Fail-soft: returns ``(False, reason)`` when unconfigured or on any error."""
    workflow_url = settings.cost_teams_workflow_url
    if not workflow_url:
        return (False, "Cost Teams workflow URL is not configured (set COST_TEAMS_WORKFLOW_URL).")

    body: list[dict[str, object]] = [
        {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True},
        {"type": "TextBlock", "text": text, "wrap": True, "spacing": "Small"},
        {
            "type": "FactSet",
            "facts": [{"title": f["name"], "value": str(f.get("value", ""))} for f in facts],
        },
    ]
    card: dict[str, object] = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
        "actions": [
            {"type": "Action.OpenUrl", "title": label, "url": url}
            for label, url in actions
            if url
        ],
    }
    payload = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": card,
            }
        ],
    }
    try:
        with httpx.Client(timeout=10.0, verify=settings.teams_webhook_verify_ssl) as client:
            response = client.post(workflow_url, json=payload)
            response.raise_for_status()
        return (True, "Cost Teams notification sent (workflow).")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Cost Teams workflow webhook failed: {exc}")


def send_ticket_created_notification(case_number: str, body: CaseCreate, jira_ticket_key: str, jira_ticket_url: str) -> tuple[str, str]:
    webhook_url = settings.teams_webhook_url
    request_url = f"{settings.next_public_app_url}/cases/{case_number}"
    facts = [
        {"name": "Case", "value": case_number},
        {"name": "Jira Ticket", "value": f"[{jira_ticket_key}]({jira_ticket_url})"},
        {"name": "Employee", "value": f"{body.employee_name} ({body.employee_email})"},
        {"name": "Application", "value": body.application},
        {"name": "Permission", "value": body.permission_level},
        {"name": "Requested By", "value": f"{body.requested_by_name} ({body.requested_by_email})"},
        {"name": "Priority", "value": body.priority.capitalize()},
    ]

    payload = {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "summary": f"IAM request created: {case_number}",
        "themeColor": "4f46e5",
        "title": f"IAM request created for {body.employee_name}",
        "text": "A new IAM access request has been created and a Jira ticket is ready for follow-up.",
        "sections": [
            {
                "activityTitle": f"{body.requested_by_name} submitted a {body.request_type.replace('_', ' ')} request",
                "facts": facts,
                "markdown": True,
            }
        ],
        "potentialAction": [
            {
                "@type": "OpenUri",
                "name": "Open Jira Ticket",
                "targets": [{"os": "default", "uri": jira_ticket_url}],
            },
            {
                "@type": "OpenUri",
                "name": "Open IAM Case",
                "targets": [{"os": "default", "uri": request_url}],
            },
        ],
    }

    if not webhook_url:
        sent, message = _send_graph_channel_message(
            title=f"IAM request created for {body.employee_name}",
            text="A new IAM access request has been created and a Jira ticket is ready for follow-up.",
            facts=facts,
            actions=[("Open Jira Ticket", jira_ticket_url), ("Open IAM Case", request_url)],
        )
        if sent:
            return ("sent", message)
        if message == "Teams Graph channel is not configured.":
            return ("disabled", message)
        return ("failed", message)

    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(webhook_url, json=payload)
            response.raise_for_status()
        return ("sent", "Teams notification sent.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return ("failed", f"Teams notification failed: {exc}")


def send_case_notification(
    *,
    recipient_email: str,
    case_number: str,
    notification_type: str,
    escalation: bool,
    case: AccessRequest,
    apps: list[str] | None = None,
    action_type: str = "access",
    justification: str = "",
    jira_url: str = "",
) -> tuple[bool, str]:
    webhook_url = settings.teams_webhook_url
    case_url = f"{_dashboard_url()}/cases/{case_number}"
    title_map = {
        "approval_requested": "Approval requested",
        "sla_reminder": "SLA reminder",
        "escalation": "Escalation notice",
        "case_resolved": "Case resolved",
    }
    text_map = {
        "approval_requested": f"{case.requested_by_name} requested approval for {case.employee_name}.",
        "sla_reminder": f"{case_number} is approaching its SLA deadline.",
        "escalation": f"{case_number} has been escalated for faster attention.",
        "case_resolved": f"{case_number} has been resolved with status {case.status}.",
    }

    if notification_type == "approval_requested":
        adaptive_card = _build_approval_card(
            case_number=case_number,
            recipient_email=recipient_email,
            case=case,
            apps=apps,
            action_type=action_type,
            justification=justification,
            jira_url=jira_url,
        )
        sent, message = _send_graph_channel_adaptive_card(
            adaptive_card,
            title=f"Approval requested - {case_number}",
            summary=text_map.get(notification_type, "An IAM approval was requested."),
        )
        if sent:
            return (True, message)
        if not webhook_url:
            legacy_sent, legacy_message = _send_graph_channel_message(
                title=f"{title_map.get(notification_type, 'IAM notification')} - {case_number}",
                text=(
                    f"{text_map.get(notification_type, 'An IAM notification was generated.')} "
                    f"Please review case {case_number}."
                ),
                facts=[
                    {"name": "Recipient", "value": recipient_email},
                    {"name": "Case", "value": case_number},
                    {"name": "Employee", "value": f"{case.employee_name} ({case.employee_email})"},
                    {"name": "Application", "value": case.application or ""},
                    {"name": "Status", "value": case.status},
                    {"name": "Priority", "value": case.priority.capitalize()},
                    {"name": "Timestamp", "value": datetime.now(timezone.utc).isoformat()},
                ],
                actions=[("Open IAM Case", case_url), ("Open Jira Ticket", jira_url or case.jira_ticket_url or "")],
                recipient_email=recipient_email,
                recipient_name=case.assigned_to_name or case.requested_by_name,
                mention_recipient=True,
            )
            return (legacy_sent, legacy_message if legacy_sent else f"{message}; {legacy_message}")

    payload = {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "summary": f"IAM notification: {case_number}",
        "themeColor": "b91c1c" if escalation else "4f46e5",
        "title": f"{title_map.get(notification_type, 'IAM notification')} • {case_number}",
        "text": text_map.get(notification_type, "An IAM notification was generated."),
        "sections": [
            {
                "activityTitle": f"Recipient: {recipient_email}",
                "facts": [
                    {"name": "Case", "value": case_number},
                    {"name": "Employee", "value": f"{case.employee_name} ({case.employee_email})"},
                    {"name": "Application", "value": case.application},
                    {"name": "Status", "value": case.status},
                    {"name": "Priority", "value": case.priority.capitalize()},
                    {"name": "Timestamp", "value": datetime.now(timezone.utc).isoformat()},
                ],
                "markdown": True,
            }
        ],
        "potentialAction": [
            {
                "@type": "OpenUri",
                "name": "Open IAM Case",
                "targets": [{"os": "default", "uri": case_url}],
            }
        ],
    }

    if not webhook_url:
        sent, message = _send_graph_channel_message(
            title=f"{title_map.get(notification_type, 'IAM notification')} • {case_number}",
            text=(
                f"{text_map.get(notification_type, 'An IAM notification was generated.')} "
                f"Please review case {case_number}."
                if notification_type == "approval_requested"
                else text_map.get(notification_type, "An IAM notification was generated.")
            ),
            facts=[
                {"name": "Recipient", "value": recipient_email},
                {"name": "Case", "value": case_number},
                {"name": "Employee", "value": f"{case.employee_name} ({case.employee_email})"},
                {"name": "Application", "value": case.application or ""},
                {"name": "Status", "value": case.status},
                {"name": "Priority", "value": case.priority.capitalize()},
                {"name": "Timestamp", "value": datetime.now(timezone.utc).isoformat()},
            ],
            actions=[("Open IAM Case", case_url), ("Open Jira Ticket", jira_url or case.jira_ticket_url or "")],
            recipient_email=recipient_email,
            recipient_name=case.assigned_to_name or case.requested_by_name,
            mention_recipient=notification_type == "approval_requested",
        )
        return (sent, message)

    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(webhook_url, json=payload)
            response.raise_for_status()
        return (True, "Teams notification sent.")
    except Exception as exc:  # pragma: no cover - external integration safety
        return (False, f"Teams notification failed: {exc}")
