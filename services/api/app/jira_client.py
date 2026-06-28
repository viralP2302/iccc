from __future__ import annotations

import base64

import httpx

from app.config import settings


PRIORITY_MAP = {
    "critical": "Highest",
    "highest": "Highest",
    "high": "High",
    "medium": "Medium",
    "normal": "Medium",
    "low": "Low",
    "lowest": "Lowest",
}


def _headers() -> dict[str, str] | None:
    if not (settings.jira_base_url and settings.jira_email and settings.jira_api_token and settings.jira_project_key):
        return None

    raw = f"{settings.jira_email}:{settings.jira_api_token}".encode("utf-8")
    auth = base64.b64encode(raw).decode("utf-8")
    return {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _normalize_priority(priority: str | None) -> str:
    key = (priority or "Medium").strip().lower()
    return PRIORITY_MAP.get(key, "Medium")


def _payload(summary: str, description: str, priority: str | None, include_priority: bool = True) -> dict:
    fields = {
        "project": {"key": settings.jira_project_key},
        "summary": summary,
        "description": {
            "type": "doc",
            "version": 1,
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": description}],
                }
            ],
        },
        "issuetype": {"name": "Task"},
    }
    if include_priority:
        fields["priority"] = {"name": _normalize_priority(priority)}
    return {"fields": fields}


def create_ticket(summary: str, description: str, priority: str = "Medium") -> dict[str, str | None]:
    headers = _headers()
    if headers is None:
        return {"key": None, "id": None, "url": None}

    try:
        with httpx.Client(timeout=10.0) as client:
            attempts = (
                _payload(summary, description, priority, include_priority=True),
                _payload(summary, description, "Medium", include_priority=True),
                _payload(summary, description, None, include_priority=False),
            )
            for payload in attempts:
                response = client.post(f"{settings.jira_base_url}/rest/api/3/issue", json=payload, headers=headers)
                if response.is_success:
                    data = response.json()
                    return {
                        "key": data.get("key"),
                        "id": data.get("id"),
                        "url": f"{settings.jira_base_url}/browse/{data.get('key')}" if data.get("key") else None,
                    }
                if response.status_code != 400:
                    response.raise_for_status()
    except Exception as exc:  # pragma: no cover - external integration safety
        print(f"Jira ticket creation failed: {exc}")
        return {"key": None, "id": None, "url": None}

    return {"key": None, "id": None, "url": None}
