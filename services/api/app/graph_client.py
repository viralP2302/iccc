from __future__ import annotations

from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import re
from urllib.parse import quote

import httpx
import msal

from app.config import settings

GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
USER_SELECT = "id,displayName,givenName,surname,mail,userPrincipalName,jobTitle,department,officeLocation,businessPhones,mobilePhone,accountEnabled"
GROUP_SELECT = "id,displayName,mailEnabled,securityEnabled,groupTypes"
APP_ROLE_SELECT = "id,appRoleId,resourceDisplayName,resourceId,principalDisplayName,createdDateTime"
DEVICE_SELECT = (
    "id,displayName,deviceId,operatingSystem,operatingSystemVersion,"
    "trustType,isManaged,isCompliant,approximateLastSignInDateTime,profileType"
)

CATEGORY_PATTERNS: dict[str, list[str]] = {
    "VDI": [r"\bvdi\b", r"\bavd\b", r"virtual desktop", r"remote desktop", r"cloud desktop", r"windows virtual", r"windows 365", r"\bw365\b"],
    "VPN": [r"\bvpn\b", r"\bzpa\b", r"zscaler", r"private access", r"network access"],
    "Azure Portal": [r"azure", r"subscription", r"tenant", r"entra", r"portal"],
    "AI Tools": [r"chatgpt", r"claude", r"copilot", r"openai", r"cursor", r"gemini"],
    "Internal Apps": [r"internal", r"tenant app", r"company app", r"openclaw"],
    "Helpdesk / Ticketing": [r"jira", r"service ?desk", r"helpdesk", r"servicenow", r"ticket"],
}

APP_PATTERNS: dict[str, list[str]] = {
    "Jira Cloud": [r"\bjira\b"],
    "Confluence": [r"confluence"],
    "Slack": [r"\bslack\b"],
    "Zoom": [r"\bzoom\b"],
    "GitHub Enterprise": [r"github"],
    "AWS": [r"\baws\b", r"amazon web services"],
    "Cursor": [r"\bcursor\b"],
    "ChatGPT": [r"chatgpt", r"openai"],
    "Claude": [r"\bclaude\b"],
    "Copilot": [r"copilot"],
    "ServiceNow": [r"servicenow"],
    "VPN": [r"\bvpn\b", r"\bzpa\b", r"zscaler"],
    "VDI Workspace": [r"\bvdi\b", r"\bavd\b", r"virtual desktop", r"windows 365", r"\bw365\b"],
}

SKU_FRIENDLY_NAMES: dict[str, str] = {
    "ENTERPRISEPACK": "Microsoft 365 E3",
    "ENTERPRISEPREMIUM": "Microsoft 365 E5",
    "AAD_PREMIUM": "Microsoft Entra ID P1",
    "AAD_PREMIUM_P2": "Microsoft Entra ID P2",
    "M365EDU_A5_FACULTY": "Microsoft 365 A5 Faculty",
    "M365EDU_A5_STUDENTUSEBENEFIT": "Microsoft 365 A5 Student",
    "M365EDU_A3_STUDENTUSEBENEFIT": "Microsoft 365 A3 Student",
    "WINDOWS_STORE": "Windows Store",
    "SPE_E5": "Microsoft 365 E5 Security",
}

# DEPRECATED: mock pricing kept as fallback only.
# Real cost now computed by LicenseResolver from SKU data.
MONTHLY_COST_PATTERNS: list[tuple[str, list[str], float]] = [
    ("Salesforce", [r"salesforce"], 150.0),
    ("GitHub Enterprise", [r"github"], 21.0),
    ("Jira Cloud", [r"\bjira\b"], 14.0),
    ("Confluence", [r"confluence"], 8.0),
    ("Slack", [r"\bslack\b"], 12.0),
    ("Zoom", [r"\bzoom\b", r"webex"], 18.0),
    ("AWS", [r"\baws\b", r"amazon web services"], 75.0),
    ("Adobe Creative Cloud", [r"adobe"], 56.0),
    ("Microsoft 365 A5", [r"microsoft 365 a5", r"m365.*a5", r"enterprisepremium student", r"studentusebenefit"], 32.0),
    ("Microsoft 365 E5", [r"microsoft 365 e5", r"enterprisepremium", r"\bspe_e5\b"], 57.0),
    ("Cursor", [r"\bcursor\b"], 20.0),
    ("ChatGPT", [r"chatgpt", r"openai"], 25.0),
    ("Canva", [r"canva"], 15.0),
    ("Oracle Fusion ERP", [r"oracle fusion", r"oracle eservice"], 35.0),
]


def _escape_odata_value(value: str) -> str:
    return value.replace("'", "''")


_MSAL_APP: msal.ConfidentialClientApplication | None = None
_TOKEN_CACHE: dict[str, tuple[str, datetime]] = {}


def _msal_app() -> msal.ConfidentialClientApplication:
    """Reuse a single MSAL app so its in-memory token cache actually works."""
    global _MSAL_APP
    if _MSAL_APP is None:
        authority = f"https://login.microsoftonline.com/{settings.azure_tenant_id}"
        _MSAL_APP = msal.ConfidentialClientApplication(
            settings.azure_client_id,
            authority=authority,
            client_credential=settings.azure_client_secret,
        )
    return _MSAL_APP


def get_token() -> str:
    if settings.graph_access_token:
        return settings.graph_access_token

    if not (settings.azure_tenant_id and settings.azure_client_id and settings.azure_client_secret):
        raise RuntimeError("Microsoft Graph credentials are not configured.")

    # Serve a still-valid cached token (with a 5-minute safety margin) instead of
    # re-authenticating on every Graph call — this is what kept snapshot builds slow.
    cached = _TOKEN_CACHE.get("graph")
    if cached and cached[1] > datetime.now(timezone.utc):
        return cached[0]

    result = _msal_app().acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])

    token = result.get("access_token")
    if token:
        expires_in = int(result.get("expires_in", 3600))
        expiry = datetime.now(timezone.utc) + timedelta(seconds=max(60, expires_in - 300))
        _TOKEN_CACHE["graph"] = (token, expiry)
        return token

    error_description = result.get("error_description") or result.get("error") or "Unknown Graph auth failure"
    raise RuntimeError(f"Microsoft Graph token acquisition failed: {error_description}")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _normalize_user(entry: dict) -> dict:
    return {
        "id": entry.get("id"),
        "display_name": entry.get("displayName") or entry.get("userPrincipalName") or entry.get("mail"),
        "email": entry.get("mail") or entry.get("userPrincipalName") or "",
        "job_title": entry.get("jobTitle"),
        "department": entry.get("department"),
        "office_location": entry.get("officeLocation"),
        "phone": ((entry.get("businessPhones") or [None])[0] if isinstance(entry.get("businessPhones"), list) else None)
        or entry.get("mobilePhone"),
        "account_enabled": entry.get("accountEnabled"),
    }


def _graph_get(path: str, token: str, params: dict[str, str] | None = None) -> dict:
    with httpx.Client(timeout=10.0) as client:
        response = client.get(f"{GRAPH_BASE_URL}{path}", headers=_headers(token), params=params)
        response.raise_for_status()
        return response.json()


def _graph_get_all(path: str, token: str, params: dict[str, str] | None = None) -> list[dict]:
    results: list[dict] = []
    next_url = f"{GRAPH_BASE_URL}{path}"
    next_params = dict(params or {})

    with httpx.Client(timeout=10.0) as client:
        while next_url:
            response = client.get(next_url, headers=_headers(token), params=next_params if next_url.endswith(path) else None)
            response.raise_for_status()
            payload = response.json()
            results.extend(payload.get("value", []))
            next_url = payload.get("@odata.nextLink")
            next_params = {}

    return results


def _graph_error_message(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code
        try:
            payload = exc.response.json()
            message = payload.get("error", {}).get("message") or exc.response.text
        except Exception:
            message = exc.response.text
        return f"HTTP {status_code}: {message[:500]}"
    return str(exc)[:500]


def _diagnostic_json_probe(
    token: str,
    name: str,
    path: str,
    params: dict[str, str] | None = None,
) -> dict:
    try:
        payload = _graph_get(path, token, params=params)
        rows = payload.get("value")
        sample_keys: list[str] = []
        if isinstance(rows, list) and rows:
            sample_keys = sorted(rows[0].keys())
        elif isinstance(payload, dict):
            sample_keys = sorted(payload.keys())
        return {
            "name": name,
            "ok": True,
            "status": "ok",
            "sample_count": len(rows) if isinstance(rows, list) else None,
            "sample_keys": sample_keys,
            "error": None,
        }
    except Exception as exc:
        return {
            "name": name,
            "ok": False,
            "status": "failed",
            "sample_count": None,
            "sample_keys": [],
            "error": _graph_error_message(exc),
        }


def _diagnostic_report_probe(token: str, name: str, path: str) -> dict:
    try:
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            response = client.get(
                f"{GRAPH_BASE_URL}{path}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "text/csv,application/json",
                },
            )
            response.raise_for_status()
            text = response.content.decode("utf-8-sig", errors="replace")
            first_line = ""
            for line in text.splitlines():
                if line.strip():
                    first_line = line.strip()
                    break
            return {
                "name": name,
                "ok": True,
                "status": "ok",
                "content_type": response.headers.get("content-type"),
                "sample_header": first_line[:300],
                "error": None,
            }
    except Exception as exc:
        return {
            "name": name,
            "ok": False,
            "status": "failed",
            "content_type": None,
            "sample_header": None,
            "error": _graph_error_message(exc),
        }


def run_graph_diagnostics() -> dict:
    configured_for_app_only = bool(settings.azure_tenant_id and settings.azure_client_id and settings.azure_client_secret)
    auth_mode = "delegated_token" if settings.graph_access_token else "app_only_client_credentials"
    if settings.graph_access_token and configured_for_app_only:
        auth_mode = "delegated_token_preferred_over_app_only"

    result = {
        "tenant_id_configured": bool(settings.azure_tenant_id),
        "client_id_configured": bool(settings.azure_client_id),
        "client_secret_configured": bool(settings.azure_client_secret),
        "graph_access_token_configured": bool(settings.graph_access_token),
        "auth_mode": auth_mode,
        "token_acquired": False,
        "connection_status": "not_checked",
        "probes": {},
        "notes": [
            "No secrets or access tokens are returned by this endpoint.",
            "Redirect URI is not required for backend app-only client credentials flow.",
        ],
    }

    try:
        token = get_token()
        result["token_acquired"] = True
        result["connection_status"] = "connected"
    except Exception as exc:
        result["connection_status"] = "auth_failed"
        result["auth_error"] = _graph_error_message(exc)
        return result

    json_probes = [
        (
            "users",
            "/users",
            {
                "$select": "id,displayName,userPrincipalName,mail,jobTitle,department,officeLocation,accountEnabled,createdDateTime,assignedLicenses",
                "$top": "1",
            },
        ),
        (
            "groups",
            "/groups",
            {
                "$select": "id,displayName,description,securityEnabled,mailEnabled,groupTypes,assignedLicenses",
                "$top": "1",
            },
        ),
        (
            "subscribed_skus",
            "/subscribedSkus",
            {"$select": "skuId,skuPartNumber,consumedUnits,prepaidUnits,servicePlans,capabilityStatus"},
        ),
        (
            "audit_signins",
            "/auditLogs/signIns",
            {"$select": "userPrincipalName,appDisplayName,createdDateTime,status,resourceDisplayName", "$top": "1"},
        ),
        (
            "service_principals",
            "/servicePrincipals",
            {"$select": "id,appId,displayName,servicePrincipalType,tags,appRoles,accountEnabled", "$top": "1"},
        ),
        (
            "applications",
            "/applications",
            {"$select": "id,appId,displayName,signInAudience", "$top": "1"},
        ),
    ]
    for name, path, params in json_probes:
        result["probes"][name] = _diagnostic_json_probe(token, name, path, params)

    result["probes"]["reports_office365_active_user_d90"] = _diagnostic_report_probe(
        token,
        "reports_office365_active_user_d90",
        "/reports/getOffice365ActiveUserDetail(period='D90')",
    )
    result["probes"]["reports_m365_app_user_d90"] = _diagnostic_report_probe(
        token,
        "reports_m365_app_user_d90",
        "/reports/getM365AppUserDetail(period='D90')",
    )

    return result


def search_users(query: str) -> list[dict]:
    token = get_token()
    cleaned_query = query.strip()
    escaped_query = _escape_odata_value(cleaned_query)

    if "@" in cleaned_query:
        filter_expression = f"mail eq '{escaped_query}' or userPrincipalName eq '{escaped_query}'"
        payload = _graph_get(
            "/users",
            token,
            params={"$filter": filter_expression, "$select": USER_SELECT, "$top": "10"},
        )
        return [_normalize_user(item) for item in payload.get("value", []) if _normalize_user(item).get("email")]

    seed_terms: list[tuple[str, str]] = []
    alnum_query = re.sub(r"[^a-z0-9]", "", cleaned_query.lower())
    alpha_tokens = [token for token in re.split(r"[^a-z0-9]+", cleaned_query.lower()) if token]
    normalized_phrase = " ".join(alpha_tokens)

    if normalized_phrase:
        seed_terms.append((normalized_phrase, "12"))
    elif cleaned_query:
        seed_terms.append((cleaned_query, "12"))

    if alpha_tokens:
        first_token = alpha_tokens[0]
        if len(first_token) >= 4:
            seed_terms.append((first_token[:4], "25"))
        if len(first_token) >= 3:
            seed_terms.append((first_token[:3], "60"))
        if len(alpha_tokens) > 1:
            last_token = alpha_tokens[-1]
            if len(last_token) >= 4:
                seed_terms.append((last_token[:4], "25"))
            if len(last_token) >= 3:
                seed_terms.append((last_token[:3], "40"))
    elif alnum_query:
        if len(alnum_query) >= 4:
            seed_terms.append((alnum_query[:4], "25"))
        if len(alnum_query) >= 3:
            seed_terms.append((alnum_query[:3], "60"))

    deduped_seed_terms: list[tuple[str, str]] = []
    seen_seeds: set[str] = set()
    for term, top in seed_terms:
        normalized = term.strip().lower()
        if not normalized or normalized in seen_seeds:
            continue
        deduped_seed_terms.append((term.strip(), top))
        seen_seeds.add(normalized)

    seen: set[str] = set()
    candidates: list[dict] = []
    for term, top in deduped_seed_terms:
        escaped_term = _escape_odata_value(term.strip())
        if not escaped_term:
            continue
        filter_expression = (
            f"startswith(displayName,'{escaped_term}') or "
            f"startswith(givenName,'{escaped_term}') or "
            f"startswith(surname,'{escaped_term}') or "
            f"startswith(mail,'{escaped_term}') or "
            f"startswith(userPrincipalName,'{escaped_term}')"
        )
        payload = _graph_get(
            "/users",
            token,
            params={"$filter": filter_expression, "$select": USER_SELECT, "$top": top},
        )
        for item in payload.get("value", []):
            normalized = _normalize_user(item)
            email = normalized.get("email")
            if not email or email in seen:
                continue
            seen.add(email)
            candidates.append(normalized)
        if candidates and term.lower() in {cleaned_query.lower(), normalized_phrase.lower()}:
            break

    def score(candidate: dict) -> tuple[int, int, float, float]:
        display_name = (candidate.get("display_name") or "").lower()
        email_value = (candidate.get("email") or "").lower()
        display = re.sub(r"[^a-z0-9]", "", display_name)
        email = re.sub(r"[^a-z0-9]", "", email_value)
        local_part = email_value.split("@", 1)[0]
        token_parts = re.split(r"[^a-z0-9]+", f"{display_name} {local_part}")
        tokens = [re.sub(r"[^a-z0-9]", "", token) for token in token_parts if token]
        query_tokens = [token for token in alpha_tokens if token]
        exact_prefix = int(
            any(token.startswith(alnum_query) for token in tokens if alnum_query)
            or any(any(token.startswith(part) for token in tokens) for part in query_tokens)
            or email.startswith(alnum_query)
        )
        close_prefix = int(
            any(token.startswith(alnum_query[:3]) for token in tokens if len(alnum_query) >= 3)
            or any(any(token.startswith(part[:3]) for token in tokens) for part in query_tokens if len(part) >= 3)
        )
        word_overlap = sum(1 for part in query_tokens if any(token.startswith(part[:3]) for token in tokens if len(part) >= 3))
        token_similarity = max((SequenceMatcher(None, alnum_query, token).ratio() for token in tokens), default=0.0)
        overall_similarity = max(
            SequenceMatcher(None, alnum_query, display).ratio(),
            SequenceMatcher(None, alnum_query, email).ratio(),
        )
        return (exact_prefix, close_prefix, word_overlap, token_similarity, overall_similarity)

    ranked = sorted(candidates, key=score, reverse=True)
    return ranked[:10]


def _get_user_by_email(email: str, token: str) -> dict | None:
    cleaned_email = email.strip()
    escaped_email = _escape_odata_value(cleaned_email)
    payload = _graph_get(
        "/users",
        token,
        params={
            "$filter": f"mail eq '{escaped_email}' or userPrincipalName eq '{escaped_email}'",
            "$select": USER_SELECT,
            "$top": "1",
        },
    )
    values = payload.get("value", [])
    return values[0] if values else None


def _get_user_by_id(user_id: str, token: str) -> dict:
    return _graph_get(f"/users/{user_id}", token, params={"$select": USER_SELECT})


def _manager_fallback_email(upn: str) -> str | None:
    normalized = (upn or "").strip().lower()
    if not normalized:
        return None
    for item in (settings.manager_fallback_map or "").split(","):
        if ":" not in item:
            continue
        user_email, manager_email = item.split(":", 1)
        if user_email.strip().lower() == normalized and manager_email.strip():
            return manager_email.strip()
    return (settings.default_manager_fallback_email or "").strip() or None


def _manager_from_fallback(upn: str, token: str) -> dict:
    fallback_email = _manager_fallback_email(upn)
    if not fallback_email:
        return {}
    manager = _get_user_by_email(fallback_email, token)
    if not manager:
        return {
            "display_name": fallback_email,
            "email": fallback_email,
            "job_title": None,
            "source": "configured_fallback",
        }
    email = manager.get("mail") or manager.get("userPrincipalName") or fallback_email
    return {
        "display_name": manager.get("displayName") or email,
        "email": email,
        "job_title": manager.get("jobTitle"),
        "source": "configured_fallback",
    }


def get_user_manager(upn: str) -> dict:
    token = get_token()
    try:
        user = _get_user_by_email(upn, token)
        user_id = user.get("id") if user else None
        if not user_id:
            return _manager_from_fallback(upn, token)

        manager = _graph_get(
            f"/users/{user_id}/manager",
            token,
            params={"$select": "displayName,mail,userPrincipalName,jobTitle"},
        )
        email = manager.get("mail") or manager.get("userPrincipalName") or ""
        if not email:
            return {}
        return {
            "display_name": manager.get("displayName") or email,
            "email": email,
            "job_title": manager.get("jobTitle"),
            "source": "graph",
        }
    except Exception:
        return _manager_from_fallback(upn, token)


def get_direct_reports(manager_upn: str) -> list[dict]:
    try:
        token = get_token()
        manager = _get_user_by_email(manager_upn, token)
        manager_id = manager.get("id") if manager else None
        if not manager_id:
            return []

        reports = _graph_get_all(
            f"/users/{manager_id}/directReports",
            token,
            params={"$select": "id,displayName,userPrincipalName,mail,jobTitle,department"},
        )
        normalized_reports: list[dict] = []
        for item in reports:
            email = item.get("mail") or item.get("userPrincipalName") or ""
            if not email:
                continue
            normalized_reports.append(
                {
                    "id": item.get("id"),
                    "display_name": item.get("displayName") or email,
                    "email": email,
                    "job_title": item.get("jobTitle"),
                    "department": item.get("department"),
                }
            )
        return normalized_reports
    except Exception:
        return []


def _try_graph_get_all(path: str, token: str, params: dict[str, str] | None = None) -> tuple[str, list[dict], str | None]:
    try:
        return ("ok", _graph_get_all(path, token, params=params), None)
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if status_code in {401, 403}:
            return ("not_accessible", [], f"Graph permission denied for {path} ({status_code}).")
        return ("failed", [], f"Graph request failed for {path}: {status_code}")
    except Exception as exc:  # pragma: no cover - external integration safety
        return ("failed", [], str(exc))


def _classify_categories(name: str) -> list[str]:
    lowered = name.lower()
    categories: list[str] = []
    for category, patterns in CATEGORY_PATTERNS.items():
        if any(re.search(pattern, lowered) for pattern in patterns):
            categories.append(category)
    return categories


def _detect_app_name(name: str) -> str | None:
    lowered = name.lower()
    for app_name, patterns in APP_PATTERNS.items():
        if any(re.search(pattern, lowered) for pattern in patterns):
            return app_name
    return None


def _normalize_group(entry: dict, source: str) -> dict:
    display_name = entry.get("displayName") or "Unnamed group"
    return {
        "id": entry.get("id"),
        "display_name": display_name,
        "source": source,
        "categories": _classify_categories(display_name),
        "app_name": _detect_app_name(display_name),
        "security_enabled": entry.get("securityEnabled"),
        "mail_enabled": entry.get("mailEnabled"),
    }


def _friendly_sku_name(raw_name: str | None) -> str:
    if not raw_name:
        return "Unknown License"
    return SKU_FRIENDLY_NAMES.get(raw_name, raw_name.replace("_", " ").title())


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _latest_datetime(values: list[datetime | None]) -> datetime | None:
    valid = [value for value in values if value is not None]
    return max(valid) if valid else None


def _normalize_app_name(name: str) -> str:
    lowered = name.lower()
    for canonical, patterns, _ in MONTHLY_COST_PATTERNS:
        if any(re.search(pattern, lowered) for pattern in patterns):
            return canonical
    return name


def _monthly_cost_for_app(name: str) -> float | None:
    lowered = name.lower()
    for _, patterns, cost in MONTHLY_COST_PATTERNS:
        if any(re.search(pattern, lowered) for pattern in patterns):
            return cost
    return None


def _dedupe_items(items: list[dict]) -> list[dict]:
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[dict] = []
    for item in items:
        key = (
            item.get("app", ""),
            item.get("level", ""),
            item.get("detail", ""),
            item.get("source", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _dedupe_group_derived_items(items: list[dict]) -> list[dict]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[dict] = []
    for item in items:
        key = (
            item.get("app", ""),
            item.get("level", ""),
            item.get("detail", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _application_items_from_groups(groups: list[dict]) -> list[dict]:
    items: list[dict] = []
    for group in groups:
        if not group["categories"] and not group["app_name"]:
            continue
        if any(category in group["categories"] for category in {"AI Tools", "Inception Apps", "Helpdesk / Ticketing"}) or group["app_name"]:
            items.append(
                {
                    "app": group["app_name"] or group["display_name"],
                    "level": "Group Membership",
                    "status": "Partially Verified",
                    "detail": group["display_name"],
                    "source": f"{group['source']}_group",
                    "confidence": "partial",
                    "reference_id": group.get("id"),
                }
            )
    return _dedupe_group_derived_items(items)


def _infrastructure_items_from_groups(groups: list[dict], registered_devices: list[dict], owned_devices: list[dict]) -> list[dict]:
    items: list[dict] = []
    for group in groups:
        categories = set(group["categories"])
        if "VDI" in categories:
            items.append(
                {
                    "app": "VDI Workspace",
                    "level": "Group Membership",
                    "status": "Partially Verified",
                    "detail": group["display_name"],
                    "source": f"{group['source']}_group",
                    "confidence": "partial",
                    "reference_id": group.get("id"),
                }
            )
        if "VPN" in categories:
            items.append(
                {
                    "app": "VPN",
                    "level": "Group Membership",
                    "status": "Partially Verified",
                    "detail": group["display_name"],
                    "source": f"{group['source']}_group",
                    "confidence": "partial",
                    "reference_id": group.get("id"),
                }
            )
        if "Azure Portal" in categories:
            items.append(
                {
                    "app": "Azure Portal",
                    "level": "Group Membership",
                    "status": "Partially Verified",
                    "detail": group["display_name"],
                    "source": f"{group['source']}_group",
                    "confidence": "partial",
                    "reference_id": group.get("id"),
                }
            )
    if registered_devices:
        items.append(
            {
                "app": "Registered Devices",
                "level": f"{len(registered_devices)} device(s)",
                "status": "Verified",
                "detail": "Registered to the user in Microsoft Graph",
                "source": "registeredDevices",
                "confidence": "verified",
            }
        )
    if owned_devices:
        items.append(
            {
                "app": "Owned Devices",
                "level": f"{len(owned_devices)} device(s)",
                "status": "Verified",
                "detail": "Owned by the user in Microsoft Graph",
                "source": "ownedDevices",
                "confidence": "verified",
            }
        )
    return _dedupe_group_derived_items(items)


def _license_items(license_details: list[dict]) -> list[dict]:
    items: list[dict] = []
    for entry in license_details:
        sku_name = _friendly_sku_name(entry.get("skuPartNumber"))
        service_plans = entry.get("servicePlans") or []
        active_plans = [plan.get("servicePlanName") for plan in service_plans if plan.get("provisioningStatus") == "Success"]
        items.append(
            {
                "app": sku_name,
                "level": "Assigned License",
                "status": "Verified",
                "detail": ", ".join(active_plans[:3]) if active_plans else "No active service plans returned",
                "source": "licenseDetails",
                "confidence": "verified",
                "sku_id": entry.get("skuId"),
                "sku_part_number": entry.get("skuPartNumber"),
                "service_plans": service_plans,
            }
        )
    return _dedupe_items(items)


def _friendly_service_plan_name(service_plan_name: str | None) -> str:
    if not service_plan_name:
        return "Unknown service"
    try:
        from app.license_resolver import SERVICE_PLAN_MAP

        return SERVICE_PLAN_MAP.get(service_plan_name, service_plan_name.replace("_", " ").title())
    except Exception:
        return service_plan_name.replace("_", " ").title()


def _get_subscribed_sku_catalog(token: str) -> dict[str, dict]:
    try:
        rows = _graph_get_all(
            "/subscribedSkus",
            token,
            params={"$select": "skuId,skuPartNumber,consumedUnits,prepaidUnits,servicePlans"},
        )
    except Exception:
        return {}

    catalog: dict[str, dict] = {}
    for row in rows:
        sku_id = row.get("skuId")
        if not sku_id:
            continue
        service_plans = row.get("servicePlans") or []
        catalog[str(sku_id).lower()] = {
            "sku_id": sku_id,
            "sku_part_number": row.get("skuPartNumber"),
            "consumed_units": row.get("consumedUnits"),
            "prepaid_units": row.get("prepaidUnits"),
            "service_plans": service_plans,
            "included_services": [
                {
                    "service_plan_id": plan.get("servicePlanId"),
                    "service_plan_name": plan.get("servicePlanName"),
                    "friendly_name": _friendly_service_plan_name(plan.get("servicePlanName")),
                    "provisioning_status": plan.get("provisioningStatus"),
                    "applies_to": plan.get("appliesTo"),
                }
                for plan in service_plans
            ],
        }
    return catalog


def _get_license_assignment_states(user_id: str, token: str) -> list[dict]:
    try:
        payload = _graph_get(
            f"/users/{user_id}",
            token,
            params={"$select": "id,displayName,userPrincipalName,assignedLicenses,licenseAssignmentStates"},
        )
    except Exception:
        return []
    return payload.get("licenseAssignmentStates") or []


def get_subscribed_skus() -> list[dict]:
    token = get_token()
    catalog = _get_subscribed_sku_catalog(token)
    rows: list[dict] = []
    for item in catalog.values():
        prepaid = item.get("prepaid_units") or {}
        enabled = prepaid.get("enabled") if isinstance(prepaid, dict) else None
        consumed = item.get("consumed_units") or 0
        try:
            available = int(enabled) - int(consumed) if enabled is not None else None
        except Exception:
            available = None
        rows.append(
            {
                "sku_id": item.get("sku_id"),
                "sku_part_number": item.get("sku_part_number"),
                "display_name": item.get("sku_part_number"),
                "consumed_units": consumed,
                "prepaid_enabled_units": enabled,
                "available_units": available,
                "service_plans": item.get("included_services") or [],
                "capability_status": item.get("capability_status"),
            }
        )
    return rows


def get_service_principals(limit: int = 250) -> list[dict]:
    token = get_token()
    rows = _graph_get_all(
        "/servicePrincipals",
        token,
        params={"$select": "id,appId,displayName,servicePrincipalType,tags,accountEnabled", "$top": str(max(1, min(limit, 999)))},
    )
    return [
        {
            "id": row.get("id"),
            "app_id": row.get("appId"),
            "display_name": row.get("displayName"),
            "service_principal_type": row.get("servicePrincipalType"),
            "account_enabled": row.get("accountEnabled"),
        }
        for row in rows
        if row.get("displayName")
    ]


def get_user_license_assignment_states(user_id_or_upn: str) -> list[dict]:
    token = get_token()
    user_key = quote(user_id_or_upn.strip(), safe="")
    states = _get_license_assignment_states(user_key, token)
    sku_catalog = _get_subscribed_sku_catalog(token)
    normalized: list[dict] = []
    for state in states:
        sku_id = str(state.get("skuId") or "")
        sku_meta = sku_catalog.get(sku_id.lower(), {})
        group_id = state.get("assignedByGroup")
        group_name = None
        if group_id:
            try:
                group_payload = _graph_get(f"/groups/{quote(str(group_id), safe='')}", token, params={"$select": "id,displayName"})
                group_name = group_payload.get("displayName")
            except Exception:
                group_name = None
        normalized.append(
            {
                "skuId": sku_id,
                "skuPartNumber": sku_meta.get("sku_part_number"),
                "assignment_type": "group" if group_id else "direct",
                "assigned_by_group_id": group_id,
                "assigned_by_group_name": group_name,
                "state": state.get("state"),
                "disabled_plans": state.get("disabledPlans") or [],
                "error": state.get("error"),
            }
        )
    return normalized


def _normalize_device(entry: dict, source: str) -> dict:
    return {
        "id": entry.get("id") or entry.get("deviceId"),
        "name": entry.get("displayName") or entry.get("deviceId") or "Unnamed device",
        "operating_system": entry.get("operatingSystem"),
        "operating_system_version": entry.get("operatingSystemVersion"),
        "trust_type": entry.get("trustType"),
        "is_managed": entry.get("isManaged"),
        "is_compliant": entry.get("isCompliant"),
        "last_sign_in_at": entry.get("approximateLastSignInDateTime"),
        "approximate_last_sign_in_at": entry.get("approximateLastSignInDateTime"),
        "profile_type": entry.get("profileType"),
        "source": source,
    }


def _device_count_summary(devices: list[dict]) -> str:
    names = [device["name"] for device in devices[:2]]
    if not names:
        return "No devices returned by Microsoft Graph."
    if len(devices) <= 2:
        return ", ".join(names)
    return f"{', '.join(names)} and {len(devices) - 2} more"


def _app_role_items(assignments: list[dict]) -> list[dict]:
    items: list[dict] = []
    for entry in assignments:
        resource_name = entry.get("resourceDisplayName") or "Unknown Application"
        items.append(
            {
                "app": resource_name,
                "level": "App Role Assignment",
                "status": "Verified",
                "detail": "Provisioned through Microsoft Entra app role assignment.",
                "source": "appRoleAssignments",
                "confidence": "verified",
                "recorded_at": entry.get("createdDateTime"),
                "assigned_to": entry.get("principalDisplayName"),
                "reference_id": entry.get("id") or entry.get("appRoleId"),
            }
        )
    return _dedupe_items(items)


def _try_group_member_count(group_id: str | None, token: str) -> int | None:
    if not group_id:
        return None
    try:
        with httpx.Client(timeout=10) as client:
            response = client.get(
                f"{GRAPH_BASE_URL}/groups/{group_id}/members/$count",
                # $count returns text/plain; the default Accept: application/json triggers HTTP 415.
                headers={**_headers(token), "ConsistencyLevel": "eventual", "Accept": "text/plain"},
            )
            response.raise_for_status()
            return int(response.text.strip())
    except Exception:
        return None


def _try_group_owners(group_id: str | None, token: str) -> list[dict]:
    if not group_id:
        return []
    try:
        owners = _graph_get_all(
            f"/groups/{group_id}/owners/microsoft.graph.user",
            token,
            params={"$select": "id,displayName,mail,userPrincipalName"},
        )
        return [
            {
                "display_name": owner.get("displayName") or owner.get("mail") or owner.get("userPrincipalName"),
                "email": owner.get("mail") or owner.get("userPrincipalName"),
            }
            for owner in owners
            if owner.get("displayName") or owner.get("mail") or owner.get("userPrincipalName")
        ]
    except Exception:
        return []


def _removal_source_type(item: dict, section: str, profile: dict) -> str:
    if section == "licenses":
        return "license_bundle"
    if section == "infrastructure":
        return "infrastructure_access"
    if (item.get("source") or "").endswith("_group"):
        return "group_inherited_access"
    if item.get("source") == "appRoleAssignments":
        assigned_to = (item.get("assigned_to") or "").strip().lower()
        display_name = (profile.get("display_name") or "").strip().lower()
        email = (profile.get("email") or "").strip().lower()
        return "direct_app_assignment" if assigned_to in {display_name, email, ""} else "group_inherited_access"
    return "direct_app_assignment"


def _removal_copy(item: dict, source_type: str) -> tuple[str, str, list[str]]:
    label = item.get("app") or "Selected access"
    group_name = item.get("detail") or item.get("assigned_to")
    if source_type == "license_bundle":
        return (
            f"Review license or service-plan removal for {label}.",
            "This entitlement is part of a Microsoft license bundle. Removing it may require changing the assigned license or disabling a service plan.",
            ["Do not treat this as a single standalone app removal."],
        )
    if source_type == "infrastructure_access":
        return (
            f"Review infrastructure access source for {label}.",
            f"This access is tied to platform or network access evidence{f' through {group_name}' if group_name else ''}. Removing the selected user from the source group affects this user only; changing the group itself can affect other members.",
            ["Validate operational impact before removing infrastructure access."],
        )
    if source_type == "group_inherited_access":
        return (
            f"Remove this user from group {group_name or label}.",
            f"This access is inherited through group membership{f': {group_name}' if group_name else ''}. Other members are not affected unless the group itself is changed.",
            ["Recommended action is user removal from the source group, not deleting or changing the group."],
        )
    return (
        f"Remove the Entra app role assignment for {label}.",
        "This is a verified Entra app role assignment for the selected user.",
        [],
    )


def _entitlement_source_type(item: dict, section: str, profile: dict) -> str:
    if section == "licenses":
        return "license_bundle"
    if section == "infrastructure":
        return "platform_access"
    if (item.get("source") or "").endswith("_group"):
        return "group_membership"
    if item.get("source") == "appRoleAssignments":
        assigned_to = (item.get("assigned_to") or "").strip().lower()
        display_name = (profile.get("display_name") or "").strip().lower()
        email = (profile.get("email") or "").strip().lower()
        return "direct_app_assignment" if assigned_to in {display_name, email, ""} else "group_membership"
    return "direct_app_assignment"


def _entitlement_source_copy(item: dict, source_type: str) -> tuple[str, str, str]:
    label = item.get("app") or "Selected access"
    group_name = item.get("detail") or item.get("assigned_to")
    if source_type == "license_bundle":
        assignment_source = item.get("assignment_source")
        assigned_group_name = item.get("assigned_by_group_name")
        if assignment_source == "group":
            return (
                f"Remove this user from licensing group {assigned_group_name or 'the assigned licensing group'} to review {label}.",
                "This Microsoft license is assigned through group-based licensing. Remove the user from the licensing group; do not modify the group or SKU assignment itself.",
                "Licensing group owner or IAM operations",
            )
        if assignment_source == "direct":
            return (
                f"Review direct license assignment for {label}.",
                "This Microsoft license appears directly assigned to the user. Review license or service-plan removal through the license administration process.",
                "License administrator or IAM operations",
            )
        return (
            f"Review license or service-plan removal for {label}.",
            "This entitlement is part of a Microsoft license bundle. Assignment source was not returned by Microsoft Graph, so removal needs license-owner review.",
            "License administrator or IAM operations",
        )
    if source_type == "platform_access":
        return (
            f"Ask the platform owner to remove this user from the source access path for {label}.",
            f"This platform or network access is tied to Graph evidence{f' through {group_name}' if group_name else ''}. Remove the user from the source group or assignment; do not modify the group itself.",
            "Platform owner, group owner, or IAM operations",
        )
    if source_type == "group_membership":
        return (
            f"Remove this user from group {group_name or label}.",
            f"User is member of this group; remove the user from the group, do not modify the group. Other members are not affected unless the group itself is changed.",
            "Group owner or IAM operations",
        )
    if source_type == "directory_role":
        return (
            f"Review privileged directory role removal for {label}.",
            "This is a privileged directory entitlement and should be handled by an Entra administrator.",
            "Privileged role administrator or security owner",
        )
    return (
        f"Remove the direct Entra app role assignment for {label}.",
        "This is a verified direct Entra app role assignment for the selected user.",
        "Application owner or IAM operations",
    )


def _group_context_for_item(item: dict, source_type: str, group_ids_by_name: dict[str, str | None]) -> tuple[str | None, str | None]:
    if source_type == "license_bundle" and item.get("assigned_by_group_id"):
        return item.get("assigned_by_group_name"), item.get("assigned_by_group_id")
    group_name = item.get("detail") if source_type in {"group_membership", "platform_access"} else None
    if item.get("source") == "appRoleAssignments" and source_type == "group_membership":
        group_name = item.get("assigned_to") or group_name
    group_id = item.get("reference_id") if (item.get("source") or "").endswith("_group") else None
    if not group_id and group_name:
        group_id = group_ids_by_name.get(group_name.strip().lower())
    return group_name, group_id


def _enrich_license_source_item(item: dict, license_assignment_states: list[dict], sku_catalog: dict[str, dict]) -> dict:
    enriched = dict(item)
    sku_id = item.get("sku_id")
    sku_key = str(sku_id).lower() if sku_id else ""
    catalog_entry = sku_catalog.get(sku_key, {})
    state = next((entry for entry in license_assignment_states if str(entry.get("skuId", "")).lower() == sku_key), None)

    assigned_by_group = state.get("assignedByGroup") if state else None
    if assigned_by_group:
        assignment_source = "group"
    elif state:
        assignment_source = "direct"
    else:
        assignment_source = "unknown"

    service_plans = item.get("service_plans") or catalog_entry.get("service_plans") or []
    disabled_plan_ids = {str(value).lower() for value in (state.get("disabledPlans") if state else []) or []}
    included_services = []
    for plan in service_plans:
        service_plan_id = str(plan.get("servicePlanId") or "").lower()
        included_services.append(
            {
                "service_plan_id": plan.get("servicePlanId"),
                "service_plan_name": plan.get("servicePlanName"),
                "friendly_name": _friendly_service_plan_name(plan.get("servicePlanName")),
                "provisioning_status": plan.get("provisioningStatus"),
                "applies_to": plan.get("appliesTo"),
                "disabled": bool(service_plan_id and service_plan_id in disabled_plan_ids),
            }
        )

    enriched.update(
        {
            "sku_id": sku_id or catalog_entry.get("sku_id"),
            "sku_part_number": item.get("sku_part_number") or catalog_entry.get("sku_part_number"),
            "assignment_source": assignment_source,
            "assigned_by_group_id": assigned_by_group,
            "disabled_plans": state.get("disabledPlans") if state else [],
            "included_services": included_services or catalog_entry.get("included_services") or [],
            "consumed_units": catalog_entry.get("consumed_units"),
            "prepaid_units": catalog_entry.get("prepaid_units"),
            "license_assignment_state": state or {},
        }
    )
    return enriched


def _entitlement_sources_from_entitlements(token: str, entitlements: dict) -> dict:
    profile = entitlements["profile"]
    sources: list[dict] = []
    counts: dict[str, int] = {
        "direct_app_assignment": 0,
        "group_membership": 0,
        "license_bundle": 0,
        "directory_role": 0,
        "platform_access": 0,
    }
    member_count_cache: dict[str, int | None] = {}
    group_owner_cache: dict[str, list[dict]] = {}
    raw_evidence = entitlements.get("raw_evidence") or {}
    license_assignment_states = raw_evidence.get("license_assignment_states") or []
    sku_catalog = raw_evidence.get("subscribed_sku_catalog") or {}
    group_ids_by_name = {
        (entry.get("displayName") or entry.get("detail") or entry.get("app") or "").strip().lower(): entry.get("id")
        for entry in raw_evidence.get("all_groups", [])
        if entry.get("id")
    }

    source_items = [
        ("applications", item) for item in entitlements.get("applications", [])
    ] + [
        ("infrastructure", item) for item in entitlements.get("infrastructure", [])
    ] + [
        ("licenses", item) for item in entitlements.get("licenses", [])
    ]

    for index, (section, item) in enumerate(source_items, start=1):
        if section == "licenses":
            item = _enrich_license_source_item(item, license_assignment_states, sku_catalog)
        source_type = _entitlement_source_type(item, section, profile)
        copy_item = dict(item)
        if item.get("source") == "appRoleAssignments" and source_type == "group_membership" and item.get("assigned_to"):
            copy_item["detail"] = item.get("assigned_to")
        recommended_action, impact_summary, approver_hint = _entitlement_source_copy(copy_item, source_type)
        group_name, group_id = _group_context_for_item(item, source_type, group_ids_by_name)
        if source_type == "license_bundle" and group_id and not group_name:
            try:
                group_payload = _graph_get(f"/groups/{group_id}", token, params={"$select": "id,displayName"})
                group_name = group_payload.get("displayName")
                item["assigned_by_group_name"] = group_name
            except Exception:
                pass
        if source_type == "license_bundle":
            copy_item = dict(item)
            recommended_action, impact_summary, approver_hint = _entitlement_source_copy(copy_item, source_type)
        if group_id and group_id not in member_count_cache:
            member_count_cache[group_id] = _try_group_member_count(group_id, token)
        if group_id and group_id not in group_owner_cache:
            group_owner_cache[group_id] = _try_group_owners(group_id, token)
        member_count = member_count_cache.get(group_id)
        group_owners = group_owner_cache.get(group_id) or []
        counts[source_type] += 1
        sources.append(
            {
                "id": f"{source_type}:{index}:{item.get('reference_id') or item.get('app')}",
                "resource_name": item.get("app") or "Selected access",
                "source_type": source_type,
                "source_name": group_name or item.get("source") or item.get("level"),
                "source_id": group_id or item.get("reference_id"),
                "is_directly_removable": source_type == "direct_app_assignment",
                "recommended_action": recommended_action,
                "impact_summary": impact_summary,
                "approver_hint": approver_hint,
                "group_owner_names": [owner["display_name"] for owner in group_owners if owner.get("display_name")],
                "group_owner_emails": [owner["email"] for owner in group_owners if owner.get("email")],
                "group_member_count": member_count,
                "graph_evidence": {
                    "source": item.get("source"),
                    "confidence": item.get("confidence"),
                    "reference_id": item.get("reference_id"),
                    "detail": item.get("detail") or item.get("level") or item.get("status"),
                    "assigned_to": item.get("assigned_to"),
                    "recorded_at": item.get("recorded_at"),
                    "group_name": group_name,
                    "group_id": group_id,
                    "sku_id": item.get("sku_id"),
                    "sku_part_number": item.get("sku_part_number"),
                    "assignment_source": item.get("assignment_source"),
                    "assigned_by_group_id": item.get("assigned_by_group_id"),
                    "assigned_by_group_name": group_name if item.get("assignment_source") == "group" else item.get("assigned_by_group_name"),
                    "included_services": item.get("included_services") or [],
                    "disabled_plans": item.get("disabled_plans") or [],
                    "consumed_units": item.get("consumed_units"),
                    "prepaid_units": item.get("prepaid_units"),
                },
            }
        )

    return {
        "profile": profile,
        "entitlements": sources,
        "summary": {"total": len(sources), **counts},
    }


def get_user_entitlement_sources(email: str) -> dict:
    token = get_token()
    entitlements = get_user_entitlements(email)
    return _entitlement_sources_from_entitlements(token, entitlements)


def _removal_source_type_from_entitlement(source_type: str) -> str:
    if source_type == "group_membership":
        return "group_inherited_access"
    if source_type == "platform_access":
        return "infrastructure_access"
    return source_type


def get_graph_capabilities() -> dict:
    """Probe the specific Graph permissions the access-insight features need.

    Returns a capability -> {available, message} map so the UI can show exactly
    what insight it can render with the current admin consent (and degrade
    gracefully for anything not yet granted)."""
    capabilities: dict[str, dict] = {}
    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - auth failure path
        message = _graph_error_message(exc)
        return {
            "token_acquired": False,
            "capabilities": {
                key: {"available": False, "message": message}
                for key in ("directory_read", "sign_in_activity", "audit_sign_in_logs", "usage_reports")
            },
        }

    def _probe(path: str, params: dict[str, str] | None = None) -> dict:
        try:
            _graph_get(path, token, params=params)
            return {"available": True, "message": None}
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if status_code in {401, 403}:
                return {"available": False, "message": f"Permission not consented ({status_code})."}
            return {"available": False, "message": f"Graph request failed ({status_code})."}
        except Exception as exc:  # pragma: no cover - external safety
            return {"available": False, "message": str(exc)[:200]}

    capabilities["directory_read"] = _probe("/users", {"$select": "id", "$top": "1"})
    capabilities["sign_in_activity"] = _probe("/users", {"$select": "signInActivity", "$top": "1"})
    capabilities["audit_sign_in_logs"] = _probe("/auditLogs/signIns", {"$select": "id", "$top": "1"})
    capabilities["usage_reports"] = _probe("/reports/getOffice365ActiveUserDetail(period='D7')")
    capabilities["service_principals"] = _probe("/servicePrincipals", {"$select": "id", "$top": "1"})
    return {"token_acquired": True, "capabilities": capabilities}


_DORMANT_THRESHOLD_DAYS = 60
_USAGE_LOOKBACK_DAYS = 90


def _attach_removal_usage(options: list[dict], profile: dict, token: str) -> dict:
    """Annotate each removal option with last-used / dormancy / revoke-priority.

    Best-effort: if the audit-sign-in or signInActivity permissions are missing,
    every option is left as usage_status='unknown' and the returned meta explains
    why, so the UI never shows a misleading 'dormant'."""
    meta = {
        "available": False,
        "source": None,
        "message": None,
        "lookback_days": _USAGE_LOOKBACK_DAYS,
        "dormant_threshold_days": _DORMANT_THRESHOLD_DAYS,
        "dormant_count": 0,
    }
    user_id = str(profile.get("id") or "")
    upn = str(profile.get("email") or profile.get("userPrincipalName") or "")

    app_status, app_details, app_error = _get_app_sign_in_details(
        user_id, upn, token, top=250, lookback_days=_USAGE_LOOKBACK_DAYS
    )
    signin_status, last_signin, signin_error = _get_sign_in_activity(user_id, token)

    # Build a compact-name -> most-recent-sign-in map from per-app audit rows.
    app_last_used: dict[str, datetime] = {}
    for row in app_details:
        ts = _parse_iso_datetime(row.get("lastSignInDateTime") or row.get("createdDateTime"))
        if not ts:
            continue
        for name in (row.get("appDisplayName"), row.get("resourceDisplayName")):
            key = _compact_match_name(name)
            if not key:
                continue
            if key not in app_last_used or ts > app_last_used[key]:
                app_last_used[key] = ts

    audit_ok = app_status == "ok"
    signin_ok = signin_status == "ok"
    meta["available"] = audit_ok or signin_ok
    if audit_ok:
        meta["source"] = "audit_sign_in_logs"
    elif signin_ok:
        meta["source"] = "sign_in_activity"
    if not meta["available"]:
        meta["message"] = (
            app_error
            or signin_error
            or "Usage data needs AuditLog.Read.All or User.Read.All (signInActivity)."
        )

    now = datetime.now(timezone.utc)

    def _days_since(ts: datetime | None) -> int | None:
        if not ts:
            return None
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return max((now - ts).days, 0)

    dormant_count = 0
    for option in options:
        last_used: datetime | None = None
        source: str | None = None

        if audit_ok:
            match = app_last_used.get(_compact_match_name(option.get("label")))
            if not match and option.get("group_name"):
                match = app_last_used.get(_compact_match_name(option.get("group_name")))
            if match:
                last_used = match
                source = "app_sign_in"

        # License bundles / infrastructure rarely show as a distinct app sign-in;
        # fall back to the account-level last sign-in as a coarse activity proxy.
        if last_used is None and option.get("source_type") in {"license_bundle", "infrastructure_access"} and last_signin:
            last_used = last_signin
            source = "account_sign_in"

        days_inactive = _days_since(last_used)

        if last_used is not None and days_inactive is not None:
            status = "dormant" if days_inactive >= _DORMANT_THRESHOLD_DAYS else "active"
        elif audit_ok and option.get("source_type") in {"direct_app_assignment", "group_inherited_access"}:
            # We have audit data but found no sign-in for this app in the window
            # => genuinely no usage in the lookback period.
            status = "dormant"
            days_inactive = None
        else:
            status = "unknown"

        if status == "dormant":
            if option.get("source_type") == "direct_app_assignment":
                priority = "high"
            else:
                priority = "medium"
        else:
            priority = "low"

        if status == "dormant":
            dormant_count += 1
            note = (
                f"No sign-in in the last {days_inactive} days." if days_inactive is not None
                else f"No sign-in found in the last {_USAGE_LOOKBACK_DAYS} days."
            )
        elif status == "active":
            note = f"Used {days_inactive} day(s) ago." if days_inactive is not None else "Recently used."
        else:
            note = meta["message"] or "Usage data unavailable for this item."

        option["last_used_at"] = last_used.isoformat() if last_used else None
        option["days_inactive"] = days_inactive
        option["usage_status"] = status
        option["usage_source"] = source
        option["usage_note"] = note
        option["revoke_priority"] = priority

    meta["dormant_count"] = dormant_count
    return meta


def get_user_removal_options(email: str) -> dict:
    token = get_token()
    sources_payload = _entitlement_sources_from_entitlements(token, get_user_entitlements(email))
    options: list[dict] = []
    counts: dict[str, int] = {
        "direct_app_assignment": 0,
        "group_inherited_access": 0,
        "license_bundle": 0,
        "infrastructure_access": 0,
    }
    for item in sources_payload["entitlements"]:
        source_type = _removal_source_type_from_entitlement(item["source_type"])
        counts[source_type] += 1
        evidence = item.get("graph_evidence") or {}
        warnings: list[str] = []
        if source_type == "license_bundle":
            warnings.append("Do not treat this as a single standalone app removal.")
        elif source_type in {"group_inherited_access", "infrastructure_access"}:
            warnings.append("Recommended action is user removal from the source group or assignment, not deleting or changing the group.")
        options.append(
            {
                "id": item["id"],
                "label": item["resource_name"],
                "source_type": source_type,
                "source": evidence.get("source"),
                "confidence": evidence.get("confidence"),
                "recommended_action": item["recommended_action"],
                "impact_summary": item["impact_summary"],
                "warnings": warnings,
                "graph_reference_id": evidence.get("reference_id") or item.get("source_id"),
                "group_name": evidence.get("group_name"),
                "group_id": evidence.get("group_id"),
                "group_owner_names": item.get("group_owner_names") or [],
                "group_owner_emails": item.get("group_owner_emails") or [],
                "group_member_count": item.get("group_member_count"),
                "raw_detail": evidence.get("detail"),
                "assignment_source": evidence.get("assignment_source"),
                "included_services": evidence.get("included_services") or [],
                "consumed_units": evidence.get("consumed_units"),
                "prepaid_units": evidence.get("prepaid_units"),
            }
        )

    usage_meta = _attach_removal_usage(options, sources_payload["profile"], token)

    # Surface the highest-priority (dormant, directly-removable) items first so the
    # reviewer's eye lands on the safest, highest-value revocations.
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    options.sort(
        key=lambda opt: (
            priority_rank.get(opt.get("revoke_priority"), 3),
            -(opt.get("days_inactive") or 0),
        )
    )

    return {
        "profile": sources_payload["profile"],
        "options": options,
        "summary": {"total": len(options), **counts},
        "usage": usage_meta,
    }


def get_user_entitlements(email: str) -> dict:
    token = get_token()
    user = _get_user_by_email(email, token)
    if user is None:
        raise LookupError("User not found in Microsoft Graph.")

    normalized_user = _normalize_user(user)
    user_id = user["id"]

    direct_status, direct_groups_raw, direct_error = _try_graph_get_all(
        f"/users/{user_id}/memberOf/microsoft.graph.group",
        token,
        params={"$select": GROUP_SELECT},
    )
    transitive_status, transitive_groups_raw, transitive_error = _try_graph_get_all(
        f"/users/{user_id}/transitiveMemberOf/microsoft.graph.group",
        token,
        params={"$select": GROUP_SELECT},
    )
    license_status, license_details_raw, license_error = _try_graph_get_all(f"/users/{user_id}/licenseDetails", token)
    license_assignment_states_raw = _get_license_assignment_states(user_id, token)
    subscribed_sku_catalog = _get_subscribed_sku_catalog(token)
    app_role_status, app_role_assignments_raw, app_role_error = _try_graph_get_all(
        f"/users/{user_id}/appRoleAssignments",
        token,
        params={"$select": APP_ROLE_SELECT},
    )
    registered_status, registered_devices_raw, registered_error = _try_graph_get_all(f"/users/{user_id}/registeredDevices", token)
    owned_status, owned_devices_raw, owned_error = _try_graph_get_all(f"/users/{user_id}/ownedDevices", token)

    if registered_status != "not_accessible":
        registered_status, registered_devices_raw, registered_error = _try_graph_get_all(
            f"/users/{user_id}/registeredDevices/microsoft.graph.device",
            token,
            params={"$select": DEVICE_SELECT},
        )
    if owned_status != "not_accessible":
        owned_status, owned_devices_raw, owned_error = _try_graph_get_all(
            f"/users/{user_id}/ownedDevices/microsoft.graph.device",
            token,
            params={"$select": DEVICE_SELECT},
        )

    direct_groups = [_normalize_group(item, "direct") for item in direct_groups_raw]
    transitive_groups = [_normalize_group(item, "transitive") for item in transitive_groups_raw]
    all_groups = _dedupe_items(
        [
            {
                "id": item.get("id"),
                "app": item["display_name"],
                "level": item["source"],
                "status": ", ".join(item["categories"]) or "Unclassified",
                "detail": item["display_name"],
                "source": item["source"],
                "displayName": item["display_name"],
            }
            for item in direct_groups + transitive_groups
        ]
    )

    registered_devices = [_normalize_device(item, "registeredDevices") for item in registered_devices_raw]
    owned_devices = [_normalize_device(item, "ownedDevices") for item in owned_devices_raw]

    applications = _dedupe_items(_app_role_items(app_role_assignments_raw) + _application_items_from_groups(direct_groups + transitive_groups))
    infrastructure = _infrastructure_items_from_groups(direct_groups + transitive_groups, registered_devices_raw, owned_devices_raw)
    for item in infrastructure:
        if item["source"] == "registeredDevices":
            item["detail"] = _device_count_summary(registered_devices)
            item["device_details"] = registered_devices
        if item["source"] == "ownedDevices":
            item["detail"] = _device_count_summary(owned_devices)
            item["device_details"] = owned_devices
    licenses = _license_items(license_details_raw)

    classified_group_keys = {
        item.get("id") or item["display_name"].lower()
        for item in direct_groups + transitive_groups
        if item["categories"]
    }
    warnings = [message for message in [direct_error, transitive_error, license_error, app_role_error, registered_error, owned_error] if message]
    evidence_summary = {
        "direct_group_count": len(direct_groups),
        "transitive_group_count": len(transitive_groups),
        "classified_group_count": len(classified_group_keys),
        "license_count": len(license_details_raw),
        "app_role_assignment_count": len(app_role_assignments_raw),
        "registered_device_count": len(registered_devices_raw),
        "owned_device_count": len(owned_devices_raw),
        "warnings": warnings,
        "statuses": {
            "direct_groups": direct_status,
            "transitive_groups": transitive_status,
            "licenses": license_status,
            "app_role_assignments": app_role_status,
            "registered_devices": registered_status,
            "owned_devices": owned_status,
        },
    }
    payload = {
        "profile": normalized_user,
        "applications": applications,
        "infrastructure": infrastructure,
        "licenses": licenses,
        "evidence_summary": evidence_summary,
        "raw_evidence": {
            "direct_groups": [
                {
                    "id": item.get("id"),
                    "app": item["display_name"],
                    "level": item["source"],
                    "status": ", ".join(item["categories"]) or "Unclassified",
                    "detail": item["display_name"],
                    "source": item["source"],
                    "displayName": item["display_name"],
                }
                for item in direct_groups
            ],
            "transitive_groups": [
                {
                    "id": item.get("id"),
                    "app": item["display_name"],
                    "level": item["source"],
                    "status": ", ".join(item["categories"]) or "Unclassified",
                    "detail": item["display_name"],
                    "source": item["source"],
                    "displayName": item["display_name"],
                }
                for item in transitive_groups
            ],
            "all_groups": all_groups,
            "evidence_summary": evidence_summary,
            "license_assignment_states": license_assignment_states_raw,
            "subscribed_sku_catalog": subscribed_sku_catalog,
        },
    }

    try:
        from app.license_resolver import LicenseResolver

        try:
            sign_in_payload = _graph_get(f"/users/{user_id}", token, params={"$select": "signInActivity,userPrincipalName"})
            sign_in_activity = sign_in_payload.get("signInActivity") or {}
        except Exception:
            sign_in_activity = {}
        resolver = LicenseResolver()
        intelligence = resolver.resolve(
            license_details=license_details_raw,
            assigned_apps=[
                {
                    "displayName": item.get("app"),
                    "name": item.get("app"),
                    "source": item.get("source") or "assignment",
                }
                for item in applications
            ],
            sign_in_activity=sign_in_activity,
        )
        payload["monthly_cost"] = intelligence["cost_summary"]["total_monthly_cost"]
        payload["license_bundles"] = intelligence["license_bundles"]
        payload["standalone_apps"] = intelligence["standalone_apps"]
        payload["cost_summary"] = intelligence["cost_summary"]
    except Exception as exc:
        print(f"[license_resolver] non-fatal: {exc}")

    return payload


def _get_sign_in_activity(user_id: str, token: str) -> tuple[str, datetime | None, str | None]:
    try:
        payload = _graph_get(f"/users/{user_id}", token, params={"$select": "signInActivity"})
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if status_code in {401, 403}:
            return ("not_accessible", None, f"Graph permission denied for signInActivity ({status_code}).")
        return ("failed", None, f"Graph request failed for signInActivity: {status_code}")
    except Exception as exc:  # pragma: no cover - external integration safety
        return ("failed", None, str(exc))

    activity = payload.get("signInActivity") or {}
    latest = _latest_datetime(
        [
            _parse_iso_datetime(activity.get("lastSignInDateTime")),
            _parse_iso_datetime(activity.get("lastNonInteractiveSignInDateTime")),
            _parse_iso_datetime(activity.get("lastSuccessfulSignInDateTime")),
        ]
    )
    return ("ok", latest, None)


def _compact_match_name(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _get_app_sign_in_details(user_id: str, user_principal_name: str, token: str, top: int = 100, lookback_days: int = 90) -> tuple[str, list[dict], str | None]:
    if not user_id and not user_principal_name:
        return ("unavailable", [], "User identifier is unavailable for app sign-in lookup.")

    filters: list[str] = []
    if user_id:
        filters.append(f"userId eq '{_escape_odata_value(user_id)}'")
    if user_principal_name:
        filters.append(f"userPrincipalName eq '{_escape_odata_value(user_principal_name)}'")
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(lookback_days, 730)))
    since_value = since.isoformat(timespec="seconds").replace("+00:00", "Z")

    last_error: str | None = None
    rows: list[dict] = []
    for base_filter in filters:
        try:
            with httpx.Client(timeout=20.0) as client:
                response = client.get(
                    f"{GRAPH_BASE_URL}/auditLogs/signIns",
                    headers=_headers(token),
                    params={
                        "$filter": f"{base_filter} and createdDateTime ge {since_value}",
                        "$select": "createdDateTime,appDisplayName,resourceDisplayName,status,userPrincipalName,userId",
                        "$top": str(max(1, min(top, 250))),
                    },
                )
                response.raise_for_status()
                rows = response.json().get("value", [])
                last_error = None
                break
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if status_code in {401, 403}:
                return ("not_accessible", [], f"Graph permission denied for audit sign-in logs ({status_code}).")
            last_error = f"Graph request failed for audit sign-in logs: {status_code}"
        except Exception as exc:  # pragma: no cover - external integration safety
            last_error = f"Graph request failed for audit sign-in logs: {exc}"

    if last_error and not rows:
        return ("failed", [], last_error)

    rows.sort(key=lambda row: _parse_iso_datetime(row.get("createdDateTime")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)

    details: list[dict] = []
    for row in rows:
        timestamp = row.get("createdDateTime")
        app_display_name = row.get("appDisplayName")
        resource_display_name = row.get("resourceDisplayName")
        if not timestamp or not (app_display_name or resource_display_name):
            continue
        details.append(
            {
                "appDisplayName": app_display_name,
                "resourceDisplayName": resource_display_name,
                "createdDateTime": timestamp,
                "lastSignInDateTime": timestamp,
            }
        )
    return ("ok", details, None)


def get_user_app_signins(upn: str, days: int = 90) -> dict:
    token = get_token()
    status, rows, error = _get_app_sign_in_details("", upn, token, top=100, lookback_days=days)
    grouped: dict[str, dict] = {}
    for row in rows:
        status_payload = row.get("status") or {}
        if isinstance(status_payload, dict) and status_payload.get("errorCode") not in {None, 0, "0"}:
            continue
        labels = [row.get("appDisplayName"), row.get("resourceDisplayName")]
        timestamp = _parse_iso_datetime(row.get("lastSignInDateTime") or row.get("createdDateTime"))
        if timestamp is None:
            continue
        for label in labels:
            key = _compact_match_name(label)
            if not key:
                continue
            existing = grouped.get(key)
            if existing is None:
                grouped[key] = {
                    "app_display_name": row.get("appDisplayName"),
                    "resource_display_name": row.get("resourceDisplayName"),
                    "last_successful_signin_at": timestamp,
                    "sign_in_count": 1,
                    "usage_source": "entra_signin",
                }
            else:
                existing["sign_in_count"] += 1
                if timestamp > existing["last_successful_signin_at"]:
                    existing["last_successful_signin_at"] = timestamp
            break
    return {
        "status": status,
        "items": [
            {
                **item,
                "last_successful_signin_at": item["last_successful_signin_at"].isoformat(),
            }
            for item in grouped.values()
        ],
        "warning": error,
    }


def _match_app_sign_in(app_name: str, sign_ins: list[dict]) -> tuple[datetime | None, str | None]:
    candidates = {
        _compact_match_name(app_name),
        _compact_match_name(_normalize_app_name(app_name)),
    }
    candidates = {candidate for candidate in candidates if candidate}
    if not candidates:
        return (None, None)

    matches: list[tuple[datetime, str]] = []
    for entry in sign_ins:
        timestamp = _parse_iso_datetime(entry.get("lastSignInDateTime") or entry.get("createdDateTime"))
        if timestamp is None:
            continue
        labels = [
            entry.get("appDisplayName"),
            entry.get("resourceDisplayName"),
        ]
        for label in labels:
            normalized_label = _compact_match_name(label)
            if not normalized_label:
                continue
            if any(candidate in normalized_label or normalized_label in candidate for candidate in candidates):
                matches.append((timestamp, label or "Microsoft Entra sign-in"))
                break
            if max((SequenceMatcher(None, candidate, normalized_label).ratio() for candidate in candidates), default=0.0) >= 0.9:
                matches.append((timestamp, label or "Microsoft Entra sign-in"))
                break

    if not matches:
        return (None, None)
    latest, matched_label = max(matches, key=lambda item: item[0])
    return (latest, matched_label)


def _match_entitlement_source(item: dict, entitlement_sources: list[dict]) -> dict | None:
    reference_id = item.get("reference_id")
    if reference_id:
        for source in entitlement_sources:
            evidence = source.get("graph_evidence") or {}
            if reference_id in {source.get("source_id"), evidence.get("reference_id")}:
                return source

    item_name = _compact_match_name(item.get("app"))
    item_source = item.get("source")
    best: dict | None = None
    best_score = 0.0
    for source in entitlement_sources:
        source_name = _compact_match_name(source.get("resource_name"))
        evidence = source.get("graph_evidence") or {}
        if item_source and evidence.get("source") and item_source != evidence.get("source"):
            continue
        if not item_name or not source_name:
            continue
        if item_name == source_name:
            return source
        score = SequenceMatcher(None, item_name, source_name).ratio()
        if score > best_score:
            best = source
            best_score = score
    return best if best_score >= 0.88 else None


def _build_cost_item(
    item: dict,
    last_used_at: datetime | None,
    inactivity_days: int | None,
    threshold_days: int,
    notes: str,
    entitlement_source: dict | None = None,
    usage_source: str | None = None,
    matched_app_name: str | None = None,
    matched_app_sign_in: bool | None = None,
) -> dict:
    monthly_cost = _monthly_cost_for_app(item["app"])
    normalized_name = _normalize_app_name(item["app"])
    inactive = inactivity_days is not None and inactivity_days >= threshold_days
    estimated_waste = float(monthly_cost) if monthly_cost is not None and inactive else 0.0
    status = "Inactive Candidate" if inactive else "Active or Recent"
    if inactivity_days is None:
        status = "Needs Review"
    if monthly_cost is None:
        status = "Unpriced Assignment" if inactivity_days is not None else "Needs Review"

    combined_notes = notes
    if monthly_cost is None:
        combined_notes = f"{combined_notes} Pricing is not mapped yet for this assignment.".strip()

    return {
        "app": normalized_name,
        "source": item.get("source"),
        "assigned_to": item.get("assigned_to"),
        "recorded_at": item.get("recorded_at"),
        "last_used_at": last_used_at,
        "days_inactive": inactivity_days,
        "monthly_cost_usd": monthly_cost,
        "estimated_monthly_waste_usd": estimated_waste,
        "status": status,
        "confidence": item.get("confidence"),
        "reference_id": item.get("reference_id"),
        "notes": combined_notes,
        "usage_source": usage_source,
        "matched_app_name": matched_app_name,
        "matched_app_sign_in": matched_app_sign_in,
        "usage_confidence": "matched" if matched_app_sign_in else "review_required" if matched_app_sign_in is False else "fallback",
        "detail": item.get("detail"),
        "device_details": item.get("device_details", []),
        "source_type": entitlement_source.get("source_type") if entitlement_source else None,
        "cleanup_path": entitlement_source.get("recommended_action") if entitlement_source else None,
        "is_directly_removable": bool(entitlement_source.get("is_directly_removable")) if entitlement_source else item.get("source") == "appRoleAssignments",
        "impact_summary": entitlement_source.get("impact_summary") if entitlement_source else None,
        "approver_hint": entitlement_source.get("approver_hint") if entitlement_source else None,
        "included_services": (entitlement_source.get("graph_evidence") or {}).get("included_services", []) if entitlement_source else [],
        "assignment_source": (entitlement_source.get("graph_evidence") or {}).get("assignment_source") if entitlement_source else None,
    }


def get_user_cost_optimization(email: str, inactive_days: int = 30) -> dict:
    entitlements = get_user_entitlements(email)
    token = get_token()
    entitlement_sources = _entitlement_sources_from_entitlements(token, entitlements).get("entitlements", [])
    user_id = entitlements["profile"]["id"]
    user_principal_name = entitlements["profile"].get("email") or email
    resolved_cost_summary = entitlements.get("cost_summary") or {}
    app_sign_in_lookback_days = max(inactive_days, 90)

    _, sign_in_at, sign_in_error = _get_sign_in_activity(user_id, token)
    app_sign_in_status, app_sign_ins, app_sign_in_error = _get_app_sign_in_details(
        user_id,
        user_principal_name,
        token,
        lookback_days=app_sign_in_lookback_days,
    )
    device_sign_in_at = _latest_datetime(
        [
            _parse_iso_datetime(device.get("last_sign_in_at"))
            for item in entitlements["infrastructure"]
            for device in item.get("device_details", [])
        ]
    )

    warnings = list(entitlements["evidence_summary"]["warnings"])
    usage_signal = "app_sign_in" if app_sign_in_status == "ok" else "direct_sign_in"
    last_used_at = sign_in_at
    usage_note = "Derived from Microsoft Entra sign-in activity."

    if app_sign_in_error:
        warnings.append(app_sign_in_error)

    if app_sign_in_status == "ok":
        if app_sign_ins:
            usage_note = "Using Microsoft Entra audit sign-in logs for app-specific last-used evidence."
        else:
            usage_note = "No app-specific Microsoft Entra sign-in records were found for this user in the recent audit log window."
            warnings.append("No app-specific sign-in records were found. Items without a matched app sign-in are marked for review instead of treated as active.")
    elif last_used_at is None and device_sign_in_at is not None:
        usage_signal = "device_proxy"
        last_used_at = device_sign_in_at
        usage_note = "Using the latest registered or owned device sign-in as a proxy for overall activity."
        warnings.append("Per-app sign-in data is unavailable. Device activity is being used as an overall activity proxy.")
    elif last_used_at is None:
        usage_signal = "unavailable"
        usage_note = "No usage signal is available from current Graph permissions."
        warnings.append("No sign-in or device activity signal is available. Costs are shown, but inactivity cannot be verified yet.")

    if sign_in_error:
        warnings.append(sign_in_error)

    now = datetime.now(timezone.utc)
    days_inactive = (now - last_used_at).days if last_used_at is not None else None

    source_items = entitlements["applications"] + entitlements["licenses"]
    cost_items: list[dict] = []
    for item in source_items:
        if app_sign_in_status == "ok":
            app_last_used_at, matched_app_name = _match_app_sign_in(item["app"], app_sign_ins)
            app_days_inactive = (now - app_last_used_at).days if app_last_used_at is not None else None
            entitlement_source = _match_entitlement_source(item, entitlement_sources)
            if app_last_used_at is not None:
                item_note = f"App-specific usage matched from Microsoft Entra sign-in logs for {matched_app_name}."
                matched = True
            elif item.get("source") != "licenseDetails":
                app_days_inactive = app_sign_in_lookback_days
                item_note = f"No matching app-specific sign-in was found in Microsoft Entra audit logs for the last {app_sign_in_lookback_days} days; review before cleanup."
                matched = False
            else:
                item_note = "No matching app-specific sign-in was found in Microsoft Entra audit logs; review before treating this as unused."
                matched = False
            cost_items.append(
                _build_cost_item(
                    item,
                    app_last_used_at,
                    app_days_inactive,
                    inactive_days,
                    item_note,
                    entitlement_source,
                    usage_source="Microsoft Entra app sign-in audit logs",
                    matched_app_name=matched_app_name,
                    matched_app_sign_in=matched,
                )
            )
        else:
            fallback_source = {
                "direct_sign_in": "Microsoft Entra user sign-in activity",
                "device_proxy": "Registered or owned device sign-in proxy",
                "unavailable": "No Graph usage signal available",
            }.get(usage_signal, "Microsoft Graph usage evidence")
            cost_items.append(
                _build_cost_item(
                    item,
                    last_used_at,
                    days_inactive,
                    inactive_days,
                    usage_note,
                    _match_entitlement_source(item, entitlement_sources),
                    usage_source=fallback_source,
                    matched_app_name=None,
                    matched_app_sign_in=None,
                )
            )
    cost_items.sort(
        key=lambda item: (
            item["estimated_monthly_waste_usd"],
            item["monthly_cost_usd"] or 0,
            item["app"],
        ),
        reverse=True,
    )

    unique_cost_items: dict[str, dict] = {}
    for item in cost_items:
        key = _compact_match_name(item["app"])
        if not key:
            continue
        existing = unique_cost_items.get(key)
        if existing is None or (item["estimated_monthly_waste_usd"], item["monthly_cost_usd"] or 0) > (
            existing["estimated_monthly_waste_usd"],
            existing["monthly_cost_usd"] or 0,
        ):
            unique_cost_items[key] = item

    fallback_monthly_total = round(sum(item["monthly_cost_usd"] or 0 for item in unique_cost_items.values()), 2)
    monthly_total = round(float(resolved_cost_summary.get("total_monthly_cost", fallback_monthly_total) or 0), 2)
    potential_monthly = round(sum(item["estimated_monthly_waste_usd"] for item in unique_cost_items.values()), 2)
    inactive_count = sum(1 for item in unique_cost_items.values() if item["estimated_monthly_waste_usd"] > 0)
    annual = round(potential_monthly * 12, 2)

    if potential_monthly >= 150:
        priority = "High"
    elif potential_monthly >= 50 or inactive_count >= 3:
        priority = "Medium"
    else:
        priority = "Low"

    deduped_warnings = list(dict.fromkeys(warnings))
    return {
        "profile": entitlements["profile"],
        "summary": {
            "monthly_cost_total": monthly_total,
            "potential_monthly_savings": potential_monthly,
            "potential_annual_savings": annual,
            "inactive_app_count": inactive_count,
            "assigned_app_count": len(cost_items),
            "warnings": deduped_warnings,
            "optimization_priority": priority,
            "usage_signal": usage_signal,
        },
        "apps": cost_items,
    }


# ---------------------------------------------------------------------------
# Application Access Review - read-only Graph helpers
# ---------------------------------------------------------------------------

# Service principal fields needed for app review: identity, SSO mode, and the
# appRoles catalogue so we can resolve appRoleId -> human role name.
ENTERPRISE_APP_SELECT = (
    "id,appId,displayName,servicePrincipalType,accountEnabled,preferredSingleSignOnMode,appRoles,tags,appOwnerOrganizationId"
)
# Well-known Microsoft first-party tenant that owns most built-in MS service principals.
_MICROSOFT_OWNER_TENANTS = {
    "f8cdef31-a31e-4b4a-93e4-5f571e91255a",
    "72f988bf-86f1-41af-91ab-2d7cd011db47",
}
APP_ASSIGNMENT_SELECT = "id,principalId,principalDisplayName,principalType,appRoleId,createdDateTime"
GROUP_MEMBER_SELECT = "id,displayName,mail,userPrincipalName"
_DEFAULT_ACCESS_ROLE_ID = "00000000-0000-0000-0000-000000000000"


_INTEGRATED_APP_TAG = "WindowsAzureActiveDirectoryIntegratedApp"


def _sso_type(sp: dict) -> str:
    """Classify how users sign into this enterprise app: saml | password | oidc | none.

    ``preferredSingleSignOnMode`` only captures SAML/password apps configured in the
    Enterprise Apps SSO blade. OIDC/OAuth apps leave it null but carry the integrated
    sign-in tag, so we treat those as ``oidc`` to reflect real Entra sign-in apps."""
    mode = (sp.get("preferredSingleSignOnMode") or "").strip().lower()
    if mode == "saml":
        return "saml"
    if mode == "password":
        return "password"
    if mode == "oidc":
        return "oidc"
    if mode and mode != "none":
        # notSupported / external / linked etc. -> still a real SSO configuration.
        return mode
    tags = sp.get("tags") or []
    if any(tag == _INTEGRATED_APP_TAG for tag in tags):
        return "oidc"
    return "none"


def _sso_enabled(sp: dict) -> bool:
    """True when users sign into this app via Entra (SAML, password, or OIDC/OAuth)."""
    return _sso_type(sp) != "none"


def _app_source(sp: dict) -> str:
    """Classify an app by where its registration lives: internal | microsoft | third_party.

    internal    -> registered in our own tenant (has an app registration here), e.g. our apps.
    microsoft   -> owned by a Microsoft first-party tenant (built-in MS apps).
    third_party -> external SaaS/gallery app; only a service principal exists in our tenant."""
    owner = (sp.get("appOwnerOrganizationId") or "").strip().lower()
    home = (settings.azure_tenant_id or "").strip().lower()
    if owner and home and owner == home:
        return "internal"
    if owner in _MICROSOFT_OWNER_TENANTS:
        return "microsoft"
    if not owner:
        # No owner org usually means a locally-created SP without a linked external app.
        return "internal"
    return "third_party"


def _app_role_map(sp: dict) -> dict[str, str]:
    """appRoleId -> display name map for a service principal (incl. Default Access)."""
    roles: dict[str, str] = {_DEFAULT_ACCESS_ROLE_ID: "Default Access"}
    for role in sp.get("appRoles") or []:
        role_id = str(role.get("id") or "")
        if role_id:
            roles[role_id] = role.get("displayName") or role.get("value") or "App role"
    return roles


def list_enterprise_apps(scope: str = "sso_enabled", limit: int = 500) -> list[dict]:
    """List enterprise applications (service principals) for an app review.

    scope="sso_enabled" keeps only apps with a configured SSO mode; scope="all_applications"
    keeps every Application-type enterprise app. Managed identities / legacy SPs are skipped."""
    token = get_token()
    rows = _graph_get_all(
        "/servicePrincipals",
        token,
        params={"$select": ENTERPRISE_APP_SELECT, "$top": "999"},
    )
    apps: list[dict] = []
    for row in rows:
        if not row.get("displayName"):
            continue
        if (row.get("servicePrincipalType") or "") != "Application":
            continue
        if scope == "sso_enabled" and not _sso_enabled(row):
            continue
        apps.append(
            {
                "sp_object_id": row.get("id"),
                "app_id": row.get("appId"),
                "display_name": row.get("displayName"),
                "sso_mode": row.get("preferredSingleSignOnMode"),
                "sso_type": _sso_type(row),
                "app_source": _app_source(row),
                "account_enabled": row.get("accountEnabled"),
                "service_principal_type": row.get("servicePrincipalType"),
                "app_roles": _app_role_map(row),
            }
        )
        if len(apps) >= limit:
            break
    return apps


def get_app_owners(sp_id: str) -> list[dict]:
    """Best-effort owners (users) of a service principal. Empty on missing permission."""
    if not sp_id:
        return []
    token = get_token()
    status, rows, _ = _try_graph_get_all(
        f"/servicePrincipals/{quote(str(sp_id), safe='')}/owners",
        token,
        params={"$select": "id,displayName,mail,userPrincipalName"},
    )
    if status != "ok":
        return []
    owners: list[dict] = []
    for owner in rows:
        name = owner.get("displayName") or owner.get("mail") or owner.get("userPrincipalName")
        if not name:
            continue
        owners.append({"display_name": name, "email": owner.get("mail") or owner.get("userPrincipalName")})
    return owners


def get_app_roles(sp_id: str) -> dict[str, str]:
    """appRoleId -> display name map for a single service principal.

    Used when snapshotting a hand-picked set of apps (scheduled reviews) where we
    don't have the full servicePrincipal row in hand. Best-effort: empty on error."""
    if not sp_id:
        return {}
    try:
        token = get_token()
        sp = _graph_get(
            f"/servicePrincipals/{quote(str(sp_id), safe='')}",
            token,
            params={"$select": "id,appRoles"},
        )
        return _app_role_map(sp)
    except Exception:  # pragma: no cover - external integration safety
        return {_DEFAULT_ACCESS_ROLE_ID: "Default Access"}


def get_app_assignments(sp_id: str, app_roles: dict[str, str] | None = None) -> dict:
    """Who is assigned to this app: split into direct users and group assignments.

    Returns {status, error, users[], groups[]} where status is ok|not_accessible|failed."""
    token = get_token()
    status, rows, error = _try_graph_get_all(
        f"/servicePrincipals/{quote(str(sp_id), safe='')}/appRoleAssignedTo",
        token,
        params={"$select": APP_ASSIGNMENT_SELECT},
    )
    roles = app_roles or {}
    users: list[dict] = []
    groups: list[dict] = []
    for row in rows:
        principal_type = (row.get("principalType") or "").lower()
        role_id = str(row.get("appRoleId") or "")
        entry = {
            "assignment_id": row.get("id"),
            "principal_id": row.get("principalId"),
            "principal_display_name": row.get("principalDisplayName"),
            "app_role_id": role_id or None,
            "app_role_name": roles.get(role_id, "Default Access" if role_id == _DEFAULT_ACCESS_ROLE_ID else "App role"),
            "created_at": row.get("createdDateTime"),
        }
        if principal_type == "user":
            users.append(entry)
        elif principal_type == "group":
            groups.append(entry)
        # servicePrincipal-to-servicePrincipal assignments are ignored for review.
    return {"status": status, "error": error, "users": users, "groups": groups}


def get_app_permissions(sp_id: str) -> dict:
    """API permissions (OAuth2) this app holds — delegated scopes + application permissions.

    - delegated_scopes: consented delegated scopes (e.g. User.Read, Mail.Read) from
      oauth2PermissionGrants — what the app can do on behalf of a signed-in user.
    - app_permissions: application-level permissions granted TO the app (appRoleAssignments),
      grouped by the resource API they target (e.g. Microsoft Graph).

    Read-only, best-effort. Returns {status, error, delegated_scopes[], app_permissions[]}."""
    if not sp_id:
        return {"status": "failed", "error": "Missing app id", "delegated_scopes": [], "app_permissions": []}
    token = get_token()
    delegated: set[str] = set()
    d_status, d_rows, d_err = _try_graph_get_all(
        f"/servicePrincipals/{quote(str(sp_id), safe='')}/oauth2PermissionGrants",
        token,
        params={"$select": "scope,consentType,resourceId"},
    )
    for row in d_rows:
        for scope in (row.get("scope") or "").split():
            if scope:
                delegated.add(scope)
    a_status, a_rows, a_err = _try_graph_get_all(
        f"/servicePrincipals/{quote(str(sp_id), safe='')}/appRoleAssignments",
        token,
        params={"$select": "resourceDisplayName,appRoleId,resourceId"},
    )
    app_perms: dict[str, int] = {}
    for row in a_rows:
        resource = row.get("resourceDisplayName") or "Resource"
        app_perms[resource] = app_perms.get(resource, 0) + 1

    if d_status == "ok" or a_status == "ok":
        status = "ok"
    elif "not_accessible" in {d_status, a_status}:
        status = "not_accessible"
    else:
        status = "failed"
    return {
        "status": status,
        "error": d_err or a_err,
        "delegated_scopes": sorted(delegated),
        "app_permissions": [{"resource": k, "count": v} for k, v in sorted(app_perms.items())],
    }


def get_group_members(group_id: str, limit: int = 200) -> dict:
    """List a group's members (users). Returns {status, error, members[], count}."""
    token = get_token()
    status, rows, error = _try_graph_get_all(
        f"/groups/{quote(str(group_id), safe='')}/members",
        token,
        params={"$select": GROUP_MEMBER_SELECT, "$top": "200"},
    )
    members: list[dict] = []
    for member in rows:
        name = member.get("displayName") or member.get("mail") or member.get("userPrincipalName")
        if not name:
            continue
        members.append(
            {
                "id": member.get("id"),
                "display_name": name,
                "email": member.get("mail") or member.get("userPrincipalName"),
            }
        )
    return {"status": status, "error": error, "members": members[: max(1, limit)], "count": len(rows)}


def get_group_member_count(group_id: str) -> int | None:
    """Cheap group member count via the /$count endpoint (no member list)."""
    if not group_id:
        return None
    return _try_group_member_count(group_id, get_token())


def _graph_count(resource: str, token: str, filter_expr: str | None = None) -> tuple[int | None, str | None]:
    """Authoritative one-shot count via Graph's /$count endpoint (ConsistencyLevel: eventual).

    Returns (count, error). error is populated (not swallowed) so census can report why."""
    try:
        params: dict[str, str] = {}
        if filter_expr:
            params["$filter"] = filter_expr
        with httpx.Client(timeout=15) as client:
            response = client.get(
                f"{GRAPH_BASE_URL}/{resource}/$count",
                # $count returns text/plain; the shared Accept: application/json triggers HTTP 415.
                headers={**_headers(token), "ConsistencyLevel": "eventual", "Accept": "text/plain"},
                params=params,
            )
            response.raise_for_status()
            return int(response.text.strip()), None
    except Exception as exc:
        return None, _graph_error_message(exc)


def tenant_app_census() -> dict:
    """One authoritative pass over the tenant to validate what Application Review shows.

    Uses Graph /$count (a single number per call, server-side) so we can cross-check the
    snapshot totals against the real tenant without paging every object."""
    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - auth failure path
        return {"ok": False, "message": _graph_error_message(exc)}

    errors: list[str] = []

    def _count(resource: str, filter_expr: str | None = None) -> int | None:
        value, error = _graph_count(resource, token, filter_expr)
        if error:
            errors.append(f"{resource}{f' [{filter_expr}]' if filter_expr else ''}: {error}")
        return value

    total_sps = _count("servicePrincipals")
    application_sps = _count("servicePrincipals", "servicePrincipalType eq 'Application'")
    enabled_application_sps = _count(
        "servicePrincipals", "servicePrincipalType eq 'Application' and accountEnabled eq true"
    )
    disabled_application_sps = _count(
        "servicePrincipals", "servicePrincipalType eq 'Application' and accountEnabled eq false"
    )
    managed_identities = _count("servicePrincipals", "servicePrincipalType eq 'ManagedIdentity'")
    app_registrations = _count("applications")

    return {
        "ok": total_sps is not None,
        "service_principals_total": total_sps,
        "enterprise_apps_total": application_sps,
        "enterprise_apps_enabled": enabled_application_sps,
        "enterprise_apps_disabled": disabled_application_sps,
        "managed_identities": managed_identities,
        "app_registrations_total": app_registrations,
        "errors": errors,
        "notes": (
            "enterprise_apps_total = Application-type service principals (what a security reviewer sees under "
            "'Enterprise applications'). app_registrations_total = objects under 'App registrations'. "
            "Managed identities are excluded from review."
        ),
    }


def resolve_user_emails_bulk(user_ids: list[str]) -> dict[str, str | None]:
    """Resolve many user emails in one shot via /directoryObjects/getByIds (up to 1000 ids/call).

    Replaces the per-user N+1 lookups that made large-app snapshots crawl. Best-effort:
    ids that fail to resolve simply map to None."""
    result: dict[str, str | None] = {}
    ids = [uid for uid in {u for u in user_ids if u}]
    if not ids:
        return result
    token = get_token()
    for start in range(0, len(ids), 1000):
        chunk = ids[start : start + 1000]
        try:
            with httpx.Client(timeout=20) as client:
                response = client.post(
                    f"{GRAPH_BASE_URL}/directoryObjects/getByIds",
                    headers={**_headers(token), "Content-Type": "application/json"},
                    json={"ids": chunk, "types": ["user"]},
                )
                response.raise_for_status()
                for row in response.json().get("value", []):
                    rid = row.get("id")
                    if rid:
                        result[rid] = row.get("mail") or row.get("userPrincipalName")
        except Exception:
            # Leave this chunk unresolved rather than failing the whole snapshot.
            continue
    return result


def get_app_user_signins(app_id: str, top: int = 1000) -> dict:
    """Last sign-in per user for one app, from the sign-in logs (read-only, best-effort).

    Fetched lazily (on drawer open) rather than during snapshot, so it never slows the
    campaign build. Returns {status, error, last_by_user: {user_id: iso_datetime}}.
    Requires AuditLog.Read.All + Entra ID P1; degrades gracefully when unavailable."""
    if not app_id:
        return {"status": "failed", "error": "Missing app id", "last_by_user": {}}
    token = get_token()
    try:
        with httpx.Client(timeout=25) as client:
            response = client.get(
                f"{GRAPH_BASE_URL}/auditLogs/signIns",
                headers=_headers(token),
                params={
                    "$filter": f"appId eq '{app_id}'",
                    "$top": str(max(1, min(top, 1000))),
                    "$orderby": "createdDateTime desc",
                },
            )
            response.raise_for_status()
            rows = response.json().get("value", [])
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in {401, 403}:
            return {"status": "not_accessible", "error": _graph_error_message(exc), "last_by_user": {}}
        return {"status": "failed", "error": _graph_error_message(exc), "last_by_user": {}}
    except Exception as exc:  # pragma: no cover - external integration safety
        return {"status": "failed", "error": str(exc)[:300], "last_by_user": {}}

    last_by_user: dict[str, str] = {}
    for row in rows:
        uid = row.get("userId")
        ts = row.get("createdDateTime")
        if not uid or not ts:
            continue
        if uid not in last_by_user or ts > last_by_user[uid]:
            last_by_user[uid] = ts
    return {"status": "ok", "error": None, "last_by_user": last_by_user}


# --- Directory role catalog + capability summarisation -----------------------

_ROLE_CATALOG_CACHE: dict[str, tuple[dict, datetime]] = {}

# Maps an allowedResourceAction prefix to a plain-English capability. Ordered
# most-specific first; the first matching rule wins per action so, e.g.,
# ".../users/password" reads as "Reset passwords" rather than generic "Manage users".
_CAPABILITY_RULES: list[tuple[str, str]] = [
    ("microsoft.directory/users/password", "Reset user passwords"),
    ("microsoft.directory/users/authenticationMethods", "Manage user MFA / auth methods"),
    ("microsoft.directory/users", "Manage users"),
    ("microsoft.directory/groups/members", "Change group membership"),
    ("microsoft.directory/groups", "Manage groups"),
    ("microsoft.directory/applications/credentials", "Manage app credentials / secrets"),
    ("microsoft.directory/applications", "Manage app registrations"),
    ("microsoft.directory/servicePrincipals/credentials", "Manage enterprise-app credentials"),
    ("microsoft.directory/servicePrincipals", "Manage enterprise apps"),
    ("microsoft.directory/roleAssignments", "Assign directory roles (privilege-escalation risk)"),
    ("microsoft.directory/roleDefinitions", "Modify role definitions (privilege-escalation risk)"),
    ("microsoft.directory/conditionalAccessPolicies", "Manage Conditional Access policies"),
    ("microsoft.directory/namedLocations", "Manage Conditional Access named locations"),
    ("microsoft.directory/policies", "Manage directory policies"),
    ("microsoft.directory/devices", "Manage devices"),
    ("microsoft.directory/domains", "Manage domains"),
    ("microsoft.directory/subscribedSkus", "Assign licenses"),
    ("microsoft.directory/auditLogs", "Read audit logs"),
    ("microsoft.directory/signInReports", "Read sign-in reports"),
    ("microsoft.directory/entitlementManagement", "Manage entitlement / access packages"),
    ("microsoft.directory/administrativeUnits", "Manage administrative units"),
]


# Read-only equivalents, used when a role only has read actions on a resource.
_READ_RULES: list[tuple[str, str]] = [
    ("microsoft.directory/users", "Read users"),
    ("microsoft.directory/groups", "Read groups"),
    ("microsoft.directory/applications", "Read app registrations"),
    ("microsoft.directory/servicePrincipals", "Read enterprise apps"),
    ("microsoft.directory/auditLogs", "Read audit logs"),
    ("microsoft.directory/signInReports", "Read sign-in reports"),
    ("microsoft.directory/conditionalAccessPolicies", "Read Conditional Access"),
    ("microsoft.directory/devices", "Read devices"),
    ("microsoft.directory/roleAssignments", "Read role assignments"),
]


def _is_write_action(action: str) -> bool:
    """A directory action grants change rights unless it's an explicit read.

    Graph encodes reads in the final segment as 'read' or variants like
    'restrictedRead' / 'limitedRead' / 'basicRead'; everything else
    (update/create/delete/manage/allTasks) is a write."""
    last_segment = action.rsplit("/", 1)[-1].lower()
    return not last_segment.endswith("read")


def _summarize_actions(actions: list[str]) -> list[str]:
    """Collapse raw allowedResourceActions into a short, ordered capability list.

    Write and read actions are treated separately so a read-only role (e.g. Global
    Reader) is never labelled with "Manage"/"Assign"/escalation capabilities."""
    write_actions = [a for a in actions if _is_write_action(a)]
    tenant_wide_write = any(a.startswith("microsoft.directory/allEntities") for a in write_actions)

    caps: list[str] = []
    seen: set[str] = set()
    for action in write_actions:
        for prefix, label in _CAPABILITY_RULES:
            if action.startswith(prefix):
                if label not in seen:
                    seen.add(label)
                    caps.append(label)
                break

    if tenant_wide_write and "Full directory control" not in caps:
        caps.insert(0, "Full directory control")

    if caps:
        return caps

    # No write actions -> read-only role. Summarise read breadth instead.
    if any(a.startswith("microsoft.directory/allEntities") for a in actions):
        return ["Read-only across the directory"]
    read_caps: list[str] = []
    for action in actions:
        for prefix, label in _READ_RULES:
            if action.startswith(prefix):
                if label not in read_caps:
                    read_caps.append(label)
                break
    return read_caps or ["Read-only access"]


# Capabilities that make a role "privileged" for at-a-glance risk flagging, used
# when Graph doesn't return isPrivileged (some tenants omit it).
_PRIVILEGED_CAPS = {
    "Full directory control",
    "Assign directory roles (privilege-escalation risk)",
    "Modify role definitions (privilege-escalation risk)",
    "Manage app credentials / secrets",
    "Manage enterprise-app credentials",
    "Reset user passwords",
    "Manage user MFA / auth methods",
    "Manage Conditional Access policies",
}


def _derive_privileged(is_privileged: bool | None, capabilities: list[str]) -> bool | None:
    if is_privileged is not None:
        return is_privileged
    if not capabilities:
        return None
    return any(cap in _PRIVILEGED_CAPS for cap in capabilities)


def get_role_catalog(force: bool = False) -> dict:
    """Cached map of directory role definitions -> capability metadata.

    Keyed by lower-cased displayName. Each value carries description, privileged/builtin
    flags, action_count and a plain-English `capabilities` summary. Cached ~15 min because
    the catalog (~145 roles) rarely changes and is reused across every user drill-down."""
    cached = _ROLE_CATALOG_CACHE.get("catalog")
    if cached and not force and cached[1] > datetime.now(timezone.utc):
        return cached[0]
    try:
        token = get_token()
        # No $select: some tenants reject `isPrivileged` in $select (HTTP 400); the default
        # projection already includes description, isPrivileged and rolePermissions.
        rows = _graph_get_all("/roleManagement/directory/roleDefinitions", token)
    except Exception:  # pragma: no cover - external integration safety
        return cached[0] if cached else {}
    index: dict = {}
    for row in rows:
        name = row.get("displayName")
        if not name:
            continue
        actions: list[str] = []
        for perm in row.get("rolePermissions") or []:
            actions.extend(perm.get("allowedResourceActions") or [])
        actions = sorted(set(a for a in actions if a))
        caps = _summarize_actions(actions)
        raw_privileged = bool(row.get("isPrivileged")) if row.get("isPrivileged") is not None else None
        index[name.lower()] = {
            "name": name,
            "description": row.get("description"),
            "privileged": _derive_privileged(raw_privileged, caps),
            "is_builtin": bool(row.get("isBuiltIn")) if row.get("isBuiltIn") is not None else None,
            "template_id": row.get("templateId"),
            "action_count": len(actions),
            "capabilities": caps,
        }
    _ROLE_CATALOG_CACHE["catalog"] = (index, datetime.now(timezone.utc) + timedelta(minutes=15))
    return index


def _role_details(role_names: list[str], sources_by_role: dict[str, list[str]] | None = None) -> list[dict]:
    """Attach capability metadata (from the cached catalog) to a list of role names.

    `sources_by_role` optionally maps a role name -> how it's assigned
    ("Direct" or "Group: <name>") so the UI can show the access path."""
    if not role_names:
        return []
    catalog = get_role_catalog()
    out: list[dict] = []
    for name in role_names:
        meta = catalog.get(str(name).lower())
        assigned_via = sorted(sources_by_role.get(name, [])) if sources_by_role else []
        if meta:
            out.append(
                {
                    "name": meta["name"],
                    "description": meta["description"],
                    "privileged": meta["privileged"],
                    "is_builtin": meta["is_builtin"],
                    "action_count": meta["action_count"],
                    "capabilities": meta["capabilities"],
                    "assigned_via": assigned_via,
                }
            )
        else:
            out.append(
                {
                    "name": name,
                    "description": None,
                    "privileged": None,
                    "is_builtin": None,
                    "action_count": 0,
                    "capabilities": [],
                    "assigned_via": assigned_via,
                }
            )
    return out


def _user_group_index(user_id: str, token: str) -> tuple[set[str], dict[str, str]]:
    """Transitive group memberships for a user -> (group_ids, {group_id: display_name}).

    Used to attribute directory roles a user holds *via* a role-assignable group."""
    ids: set[str] = set()
    names: dict[str, str] = {}
    status, rows, _err = _try_graph_get_all(
        f"/users/{quote(str(user_id), safe='')}/transitiveMemberOf/microsoft.graph.group",
        token,
        params={"$select": "id,displayName", "$top": "200"},
    )
    if status == "ok":
        for row in rows:
            gid = row.get("id")
            if gid:
                ids.add(gid)
                names[gid] = row.get("displayName") or "group"
    return ids, names


def _collect_role_assignments(
    path: str, user_id: str, group_ids: set[str], group_names: dict[str, str], token: str
) -> tuple[str, str | None, dict[str, set[str]]]:
    """List role schedule instances at `path` and return roles that apply to the user.

    Matches assignments made directly to the user OR to any of their groups, so
    group-derived roles surface. Returns (status, error, {role_name: {sources}})."""
    status, rows, err = _try_graph_get_all(
        path, token, params={"$expand": "principal,roleDefinition", "$top": "200"}
    )
    if status != "ok":
        return status, err, {}
    roles: dict[str, set[str]] = {}
    for row in rows:
        principal = row.get("principal") or {}
        pid = principal.get("id") or row.get("principalId")
        role = (row.get("roleDefinition") or {}).get("displayName")
        if not role or not pid:
            continue
        if pid == user_id:
            roles.setdefault(role, set()).add("Direct")
        elif pid in group_ids:
            roles.setdefault(role, set()).add(f"Group: {group_names.get(pid) or 'group'}")
    return status, err, roles


def get_privileged_principal_ids() -> set[str]:
    """Principal ids (users AND groups) that are eligible for or actively assigned a
    *privileged* directory role. Used at snapshot time to flag high-blast-radius access
    without a per-user Graph call. Best-effort: returns an empty set if PIM/role data
    isn't reachable (no P2 / missing RoleManagement.Read.Directory)."""
    try:
        token = get_token()
    except Exception:  # pragma: no cover - auth failure path
        return set()
    catalog = get_role_catalog()
    privileged_names = {name for name, meta in catalog.items() if meta.get("privileged")}
    if not privileged_names:
        return set()

    ids: set[str] = set()
    for path in (
        "/roleManagement/directory/roleEligibilityScheduleInstances",
        "/roleManagement/directory/roleAssignmentScheduleInstances",
    ):
        status, rows, _err = _try_graph_get_all(
            path, token, params={"$expand": "roleDefinition($select=displayName)", "$top": "200"}
        )
        if status != "ok":
            continue
        for row in rows:
            role = (row.get("roleDefinition") or {}).get("displayName")
            pid = row.get("principalId") or (row.get("principal") or {}).get("id")
            if pid and role and role.lower() in privileged_names:
                ids.add(pid)
    return ids


def get_user_activity(user_id: str, app_id: str | None = None) -> dict:
    """Deep per-user activity for the review drill-down (read-only, best-effort).

    Combines four independently-degrading sections:
      - user:               account status + overall last sign-in (signInActivity, durable
                            beyond the 30-day sign-in-log window).
      - app_signins:        sign-in count + recent events for THIS app (30-day log window).
      - directory_roles:    active Entra directory role assignments.
      - pim_eligible_roles: PIM-eligible (just-in-time) roles — needs RoleManagement.Read.Directory.

    Each section carries its own status so the UI can show partial data when a scope is missing."""
    if not user_id:
        return {"status": "failed", "error": "Missing user id"}
    token = get_token()
    result: dict = {
        "status": "ok",
        "user": None,
        "app_signins": {"status": "ok", "error": None, "count": 0, "capped": False, "last": None, "recent": []},
        "directory_roles": {"status": "ok", "error": None, "roles": []},
        "pim_eligible_roles": {"status": "ok", "error": None, "roles": []},
    }

    # 1a) Core user profile — needs only Directory.Read.All, so it must not be coupled to
    #     signInActivity (which needs AuditLog.Read.All). Keeping them separate means account
    #     status / roles still render even when sign-in telemetry is unavailable.
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get(
                f"{GRAPH_BASE_URL}/users/{quote(str(user_id), safe='')}",
                headers=_headers(token),
                params={"$select": "id,displayName,userPrincipalName,mail,accountEnabled,createdDateTime"},
            )
            resp.raise_for_status()
            u = resp.json()
        result["user"] = {
            "id": u.get("id"),
            "display_name": u.get("displayName"),
            "email": u.get("mail") or u.get("userPrincipalName"),
            "account_enabled": u.get("accountEnabled"),
            "created_at": u.get("createdDateTime"),
            "last_sign_in_overall": None,
            "last_non_interactive": None,
            "error": None,
        }
    except httpx.HTTPStatusError as exc:
        result["user"] = {"id": user_id, "error": _graph_error_message(exc)}
    except Exception as exc:  # pragma: no cover - external integration safety
        result["user"] = {"id": user_id, "error": str(exc)[:200]}

    # 1b) Durable overall last sign-in (signInActivity) — best-effort, AuditLog.Read.All + P1.
    if isinstance(result["user"], dict) and not result["user"].get("error"):
        try:
            with httpx.Client(timeout=20) as client:
                resp = client.get(
                    f"{GRAPH_BASE_URL}/users/{quote(str(user_id), safe='')}",
                    headers=_headers(token),
                    params={"$select": "id,signInActivity"},
                )
                resp.raise_for_status()
                sia = (resp.json() or {}).get("signInActivity") or {}
            result["user"]["last_sign_in_overall"] = sia.get("lastSignInDateTime")
            result["user"]["last_non_interactive"] = sia.get("lastNonInteractiveSignInDateTime")
        except Exception:  # pragma: no cover - signInActivity unavailable (perm/license)
            pass

    # 2) App-specific sign-ins for this user (single page, newest first).
    if app_id:
        try:
            with httpx.Client(timeout=25) as client:
                resp = client.get(
                    f"{GRAPH_BASE_URL}/auditLogs/signIns",
                    headers=_headers(token),
                    params={
                        "$filter": f"appId eq '{app_id}' and userId eq '{user_id}'",
                        "$top": "50",
                        "$orderby": "createdDateTime desc",
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
            rows = payload.get("value", [])
            recent = [
                {
                    "created_at": r.get("createdDateTime"),
                    "success": ((r.get("status") or {}).get("errorCode") == 0),
                    "ip": r.get("ipAddress"),
                    "client_app": r.get("clientAppUsed"),
                    "device": (r.get("deviceDetail") or {}).get("operatingSystem"),
                    "location": ", ".join(
                        p for p in [(r.get("location") or {}).get("city"), (r.get("location") or {}).get("countryOrRegion")] if p
                    ),
                }
                for r in rows[:20]
            ]
            result["app_signins"] = {
                "status": "ok",
                "error": None,
                "count": len(rows),
                "capped": bool(payload.get("@odata.nextLink")),
                "last": rows[0].get("createdDateTime") if rows else None,
                "recent": recent,
            }
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            result["app_signins"] = {
                "status": "not_accessible" if code in {401, 403} else "failed",
                "error": _graph_error_message(exc),
                "count": 0,
                "capped": False,
                "last": None,
                "recent": [],
            }
        except Exception as exc:  # pragma: no cover
            result["app_signins"] = {"status": "failed", "error": str(exc)[:200], "count": 0, "capped": False, "last": None, "recent": []}

    # Resolve the user's role-assignable group memberships once so both the active and
    # eligible sections can attribute group-derived roles (a big blind spot otherwise:
    # e.g. Global Admin granted to a group rather than directly to the user).
    group_ids, group_names = _user_group_index(user_id, token)

    # 3) Active directory roles — direct + group-derived (PIM-aware schedule instances).
    r_status, r_err, r_roles = _collect_role_assignments(
        "/roleManagement/directory/roleAssignmentScheduleInstances", user_id, group_ids, group_names, token
    )
    if r_status != "ok":
        # Fallback for non-P2 tenants: raw roleAssignments (direct-only, needs a $filter).
        fb_status, fb_rows, fb_err = _try_graph_get_all(
            "/roleManagement/directory/roleAssignments",
            token,
            params={"$filter": f"principalId eq '{user_id}'", "$expand": "roleDefinition"},
        )
        if fb_status == "ok":
            r_status, r_err = "ok", None
            r_roles = {}
            for row in fb_rows:
                role = (row.get("roleDefinition") or {}).get("displayName")
                if role:
                    r_roles.setdefault(role, set()).add("Direct")
    _dir_names = sorted(r_roles.keys())
    result["directory_roles"] = {
        "status": r_status,
        "error": r_err,
        "roles": _dir_names,
        "details": _role_details(_dir_names, {k: list(v) for k, v in r_roles.items()}),
    }

    # 4) PIM-eligible roles (just-in-time) — direct + group-derived.
    p_status, p_err, p_roles = _collect_role_assignments(
        "/roleManagement/directory/roleEligibilityScheduleInstances", user_id, group_ids, group_names, token
    )
    _pim_names = sorted(p_roles.keys())
    result["pim_eligible_roles"] = {
        "status": p_status,
        "error": p_err,
        "roles": _pim_names,
        "details": _role_details(_pim_names, {k: list(v) for k, v in p_roles.items()}),
    }

    return result


def get_directory_user(user_id: str) -> dict | None:
    """Resolve a user's display name + email by object id (best-effort)."""
    if not user_id:
        return None
    token = get_token()
    try:
        row = _graph_get(
            f"/users/{quote(str(user_id), safe='')}",
            token,
            params={"$select": "id,displayName,mail,userPrincipalName"},
        )
    except Exception:
        return None
    return {
        "id": row.get("id"),
        "display_name": row.get("displayName"),
        "email": row.get("mail") or row.get("userPrincipalName"),
    }


def probe_pim_access(sample_size: int = 3) -> dict:
    """Phase 0 read-only feasibility probe for Privileged Access / PIM.

    Confirms whether the currently-registered Azure app can read directory role
    definitions, active role-assignment schedule instances (standing + PIM-activated),
    and eligible (JIT) role-assignment schedule instances. Reports per-call status and
    the Graph permission each maps to. No writes, safe against the live tenant."""
    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - auth failure path
        return {"token_acquired": False, "message": _graph_error_message(exc)}

    def_status, role_defs, def_error = _try_graph_get_all(
        "/roleManagement/directory/roleDefinitions",
        token,
        params={"$select": "id,displayName,isBuiltIn,isPrivileged"},
    )
    if def_status == "failed":
        # Some tenants / Graph versions reject `isPrivileged` in $select (HTTP 400 —
        # not a permission problem). Retry with a leaner projection so the verdict
        # isn't falsely reported as NEEDS_PERMISSION.
        def_status, role_defs, def_error = _try_graph_get_all(
            "/roleManagement/directory/roleDefinitions",
            token,
            params={"$select": "id,displayName,isBuiltIn"},
        )

    active_status, active_rows, active_error = _try_graph_get_all(
        "/roleManagement/directory/roleAssignmentScheduleInstances",
        token,
        params={
            "$expand": "principal,roleDefinition",
            "$top": "100",
        },
    )

    eligible_status, eligible_rows, eligible_error = _try_graph_get_all(
        "/roleManagement/directory/roleEligibilityScheduleInstances",
        token,
        params={
            "$expand": "principal,roleDefinition",
            "$top": "100",
        },
    )

    # Fallback: raw standing assignments (works even without PIM/P2 licensing).
    assign_status, assign_rows, assign_error = _try_graph_get_all(
        "/roleManagement/directory/roleAssignments",
        token,
        params={"$expand": "principal,roleDefinition", "$top": "100"},
    )

    def _sample(rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        for row in rows[: max(1, sample_size)]:
            principal = row.get("principal") or {}
            role = row.get("roleDefinition") or {}
            out.append(
                {
                    "role": role.get("displayName"),
                    "is_privileged": role.get("isPrivileged"),
                    "principal": principal.get("displayName")
                    or principal.get("userPrincipalName")
                    or principal.get("appId"),
                    "principal_type": (principal.get("@odata.type") or "").split(".")[-1] or None,
                    "assignment_type": row.get("assignmentType"),
                    "member_type": row.get("memberType"),
                }
            )
        return out

    blocked: list[str] = []
    if def_status != "ok":
        blocked.append(f"roleDefinitions ({def_status})")
    if active_status != "ok" and assign_status != "ok":
        blocked.append(f"roleAssignmentScheduleInstances ({active_status})")
    blocked = list(dict.fromkeys(blocked))

    pim_licensed = eligible_status == "ok"

    return {
        "token_acquired": True,
        "verdict": "GO" if not blocked else "NEEDS_PERMISSION",
        "blocked_calls": blocked,
        "pim_p2_detected": pim_licensed,
        "permission_hint": (
            "Current consent can read privileged assignments."
            if not blocked
            else "Add RoleManagement.Read.Directory (or RoleManagement.Read.All) and re-consent."
        ),
        "role_definitions": {
            "status": def_status,
            "error": def_error,
            "count": len(role_defs),
            "privileged_count": len([r for r in role_defs if r.get("isPrivileged")]),
            "permission": "RoleManagement.Read.Directory",
        },
        "active_assignments": {
            "status": active_status,
            "error": active_error,
            "count": len(active_rows),
            "sample": _sample(active_rows),
            "note": "assignmentType 'Assigned' = standing/permanent, 'Activated' = PIM just-in-time.",
        },
        "eligible_assignments": {
            "status": eligible_status,
            "error": eligible_error,
            "count": len(eligible_rows),
            "sample": _sample(eligible_rows),
            "note": "Requires Entra ID P2 / PIM. Empty or 'forbidden' likely means no P2.",
        },
        "standing_assignments_fallback": {
            "status": assign_status,
            "error": assign_error,
            "count": len(assign_rows),
            "note": "Raw roleAssignments works without P2; use if schedule instances are unavailable.",
        },
        "graph_endpoints_used": [
            "GET /roleManagement/directory/roleDefinitions",
            "GET /roleManagement/directory/roleAssignmentScheduleInstances",
            "GET /roleManagement/directory/roleEligibilityScheduleInstances",
            "GET /roleManagement/directory/roleAssignments",
        ],
    }


def probe_app_review_access(sample_size: int = 2) -> dict:
    """Phase 0 read-only feasibility probe for Application Review.

    Confirms the currently-registered Azure app can read service principals, SP owners,
    app role assignments, and group members, and reports per-call status + the Graph
    permission each maps to. No database writes, safe to run against the live tenant."""
    try:
        token = get_token()
    except Exception as exc:  # pragma: no cover - auth failure path
        return {"token_acquired": False, "message": _graph_error_message(exc)}

    sp_status, sp_rows, sp_error = _try_graph_get_all(
        "/servicePrincipals",
        token,
        params={"$select": ENTERPRISE_APP_SELECT, "$top": "999"},
    )
    app_rows = [r for r in sp_rows if r.get("displayName") and (r.get("servicePrincipalType") == "Application")]
    sso_rows = [r for r in app_rows if _sso_enabled(r)]

    samples: list[dict] = []
    for sp in (sso_rows or app_rows)[: max(1, sample_size)]:
        sp_id = sp.get("id")
        roles = _app_role_map(sp)
        own_status, owners, own_error = _try_graph_get_all(
            f"/servicePrincipals/{quote(str(sp_id), safe='')}/owners",
            token,
            params={"$select": "id,displayName,mail,userPrincipalName"},
        )
        assignments = get_app_assignments(str(sp_id), roles)
        group_members = None
        if assignments["groups"]:
            first_group = assignments["groups"][0]
            gm = get_group_members(str(first_group.get("principal_id")), limit=5)
            group_members = {
                "group": first_group.get("principal_display_name"),
                "status": gm["status"],
                "error": gm["error"],
                "member_count": gm["count"],
                "sample_members": gm["members"][:3],
            }
        samples.append(
            {
                "app": sp.get("displayName"),
                "sp_object_id": sp_id,
                "sso_mode": sp.get("preferredSingleSignOnMode"),
                "owners": {"status": own_status, "error": own_error, "count": len(owners), "sample": owners[:3]},
                "assignments": {
                    "status": assignments["status"],
                    "error": assignments["error"],
                    "direct_user_count": len(assignments["users"]),
                    "group_count": len(assignments["groups"]),
                    "sample_users": assignments["users"][:3],
                    "sample_groups": assignments["groups"][:3],
                },
                "group_members": group_members,
            }
        )

    # Roll up a simple GO / NO-GO verdict from the per-call statuses observed.
    blocked: list[str] = []
    if sp_status != "ok":
        blocked.append(f"servicePrincipals ({sp_status})")
    for sample in samples:
        if sample["owners"]["status"] not in {"ok"}:
            blocked.append(f"owners ({sample['owners']['status']})")
        if sample["assignments"]["status"] not in {"ok"}:
            blocked.append(f"appRoleAssignedTo ({sample['assignments']['status']})")
        if sample["group_members"] and sample["group_members"]["status"] not in {"ok"}:
            blocked.append(f"group members ({sample['group_members']['status']})")
    blocked = list(dict.fromkeys(blocked))

    return {
        "token_acquired": True,
        "verdict": "GO" if not blocked else "NEEDS_PERMISSION",
        "blocked_calls": blocked,
        "permission_hint": (
            "Current consent is sufficient."
            if not blocked
            else "Add Application.Read.All (and re-consent) for SP owners/app config; "
            "Directory.Read.All / Group.Read.All cover the rest."
        ),
        "service_principals": {
            "status": sp_status,
            "error": sp_error,
            "total_application_count": len(app_rows),
            "sso_enabled_count": len(sso_rows),
            "permission": "Directory.Read.All",
        },
        "samples": samples,
        "graph_endpoints_used": [
            "GET /servicePrincipals",
            "GET /servicePrincipals/{id}/owners",
            "GET /servicePrincipals/{id}/appRoleAssignedTo",
            "GET /groups/{id}/members",
        ],
    }
