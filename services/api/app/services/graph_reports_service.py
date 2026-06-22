from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
from typing import Any

import httpx

from app.graph_client import GRAPH_BASE_URL, get_token

_CACHE: dict[str, tuple[datetime, list[dict[str, str]]]] = {}
_TTL = timedelta(minutes=45)


def _fetch_report(path: str, cache_key: str) -> list[dict[str, str]]:
    now = datetime.now(timezone.utc)
    cached = _CACHE.get(cache_key)
    if cached and now - cached[0] < _TTL:
        return cached[1]

    token = get_token()
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        response = client.get(
            f"{GRAPH_BASE_URL}{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "text/csv"},
        )
        response.raise_for_status()
    text = response.content.decode("utf-8-sig", errors="replace")
    rows = [dict(row) for row in csv.DictReader(StringIO(text))]
    _CACHE[cache_key] = (now, rows)
    return rows


def _find_user_row(rows: list[dict[str, str]], upn: str) -> dict[str, str] | None:
    target = upn.strip().lower()
    for row in rows:
        candidate = (
            row.get("User Principal Name")
            or row.get("User Principal Name\r")
            or row.get("Principal Name")
            or row.get("UPN")
            or ""
        ).strip().lower()
        if candidate == target:
            return row
    return None


def get_office365_active_user_detail(upn: str, period: str = "D90") -> dict[str, Any]:
    rows = _fetch_report(f"/reports/getOffice365ActiveUserDetail(period='{period}')", f"office365-active-{period}")
    row = _find_user_row(rows, upn)
    fields = {
        "exchange_last_activity_date": "Exchange Last Activity Date",
        "onedrive_last_activity_date": "OneDrive Last Activity Date",
        "sharepoint_last_activity_date": "SharePoint Last Activity Date",
        "teams_last_activity_date": "Teams Last Activity Date",
        "yammer_last_activity_date": "Yammer Last Activity Date",
        "skype_last_activity_date": "Skype For Business Last Activity Date",
    }
    return {
        "period": period,
        "found": row is not None,
        "data_freshness_at": datetime.now(timezone.utc).isoformat(),
        **{key: (row or {}).get(column) or None for key, column in fields.items()},
    }


def get_m365_app_user_detail(upn: str, period: str = "D90") -> dict[str, Any]:
    rows = _fetch_report(f"/reports/getM365AppUserDetail(period='{period}')", f"m365-app-user-{period}")
    row = _find_user_row(rows, upn)
    indicators = [
        "Outlook",
        "Word",
        "Excel",
        "PowerPoint",
        "OneNote",
        "Teams",
        "Web",
        "Windows",
        "Mac",
        "Mobile",
    ]
    return {
        "period": period,
        "found": row is not None,
        "data_freshness_at": datetime.now(timezone.utc).isoformat(),
        "last_activation_date": (row or {}).get("Last Activation Date") or None,
        "last_activity_date": (row or {}).get("Last Activity Date") or None,
        "indicators": {name: (row or {}).get(name) for name in indicators if name in (row or {})},
    }
