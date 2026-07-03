from __future__ import annotations

import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AzureResource,
    CostFact,
    CostSyncLog,
    LicenseSnapshot,
    SubscriptionCostHistory,
    SubscriptionRegistry,
    SubscriptionTag,
)
from app.services.cost_classification import (
    classify as auto_classify,
    is_waste_signal,
    waste_reason,
)


logger = logging.getLogger(__name__)


def upsert_cost_fact(
    db: Session,
    *,
    scope_type: str,
    scope_id: str,
    subscription_id: str | None,
    dimension: str,
    dimension_value: str,
    cost_usd: Any,
    billing_period,
    snapshot_date,
    fetched_at,
    currency: str = "USD",
) -> None:
    """Idempotently record one cost fact for a (scope, dimension, day).

    Used by both the org cost sync and the per-subscription topology sync so all
    analytics history funnels through a single, consistent table.
    """
    try:
        amount = round(float(cost_usd or 0), 4)
    except (TypeError, ValueError):
        amount = 0.0
    stmt = insert(CostFact).values(
        scope_type=scope_type,
        scope_id=scope_id,
        subscription_id=subscription_id,
        dimension=dimension,
        dimension_value=dimension_value[:255],
        cost_usd=amount,
        currency=currency,
        billing_period=billing_period,
        snapshot_date=snapshot_date,
        fetched_at=fetched_at,
    )
    db.execute(
        stmt.on_conflict_do_update(
            constraint="uq_cost_fact_scope_dimension_snapshot",
            set_={
                "cost_usd": stmt.excluded.cost_usd,
                "currency": stmt.excluded.currency,
                "subscription_id": stmt.excluded.subscription_id,
                "billing_period": stmt.excluded.billing_period,
                "fetched_at": stmt.excluded.fetched_at,
            },
        )
    )

MANAGEMENT_BASE = "https://management.azure.com"
GRAPH_BASE = "https://graph.microsoft.com"
TOKEN_SKEW_SECONDS = 120
REQUEST_TIMEOUT = 45
COST_QUERY_MAX_WORKERS = 1


class CostManagementThrottled(Exception):
    """Raised when a Cost Management call is rate-limited (HTTP 429) and our
    retry budget is exhausted. Callers distinguish this from a genuine empty
    result so a transient throttle never silently overwrites good cost data
    with zeros."""


class _CostRateGate:
    """Process-wide pacing gate for *all* Cost Management calls.

    Cost Management enforces a very low per-tenant rate limit. Without a single
    coordinator, independent call sites (org overview, per-subscription topology
    sync, per-resource refresh) burst past the budget and earn 429s. This gate
    serializes timing across every caller: it enforces a minimum interval
    between calls and, after a 429, pushes a global cooldown forward so *every*
    caller backs off for the server-requested duration.
    """

    def __init__(self, min_interval: float) -> None:
        self._lock = threading.Lock()
        self._min_interval = max(float(min_interval), 0.0)
        self._next_allowed = 0.0  # monotonic clock

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                if now >= self._next_allowed:
                    self._next_allowed = now + self._min_interval
                    return
                wait = self._next_allowed - now
            time.sleep(wait)

    def penalize(self, seconds: float) -> None:
        with self._lock:
            target = time.monotonic() + max(float(seconds), 0.0)
            if target > self._next_allowed:
                self._next_allowed = target


_cost_gate = _CostRateGate(settings.cost_api_min_interval_seconds)


def _parse_retry_after(value: str | None, attempt: int) -> float:
    try:
        delay = float(value) if value else 2.0 * attempt
    except (TypeError, ValueError):
        delay = 2.0 * attempt
    return max(delay, 1.0)


def _cost_post(url: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
    """Single choke-point for every Cost Management POST.

    Applies the global rate gate, honors Retry-After fully (capped by
    settings.cost_api_max_retry_wait_seconds, not the old hard 30s), and retries
    with jittered backoff on 429/5xx/network errors. Raises
    CostManagementThrottled when a throttle outlasts the retry budget.
    """
    attempts = max(int(settings.cost_query_max_attempts), 1)
    max_wait = float(settings.cost_api_max_retry_wait_seconds)
    headers = {**_management_headers(token), "Content-Type": "application/json"}
    last_throttle: CostManagementThrottled | None = None
    with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
        for attempt in range(1, attempts + 1):
            _cost_gate.acquire()
            try:
                response = client.post(url, headers=headers, json=body)
            except Exception:
                if attempt < attempts:
                    time.sleep(min(2.0 ** attempt + random.uniform(0, 1.0), max_wait))
                    continue
                raise
            if response.status_code == 429:
                retry_after = min(_parse_retry_after(response.headers.get("Retry-After"), attempt), max_wait)
                _cost_gate.penalize(retry_after)
                last_throttle = CostManagementThrottled(
                    f"429 Too Many Requests from Cost Management (retry-after≈{retry_after:.0f}s)"
                )
                if attempt < attempts:
                    continue
                raise last_throttle
            if response.status_code >= 500 and attempt < attempts:
                time.sleep(min(2.0 ** attempt + random.uniform(0, 1.0), max_wait))
                continue
            response.raise_for_status()
            return response.json()
    if last_throttle:
        raise last_throttle
    return {}

_MGMT_TOKEN: str | None = None
_MGMT_TOKEN_EXPIRES_AT: datetime | None = None
_GRAPH_TOKEN: str | None = None
_GRAPH_TOKEN_EXPIRES_AT: datetime | None = None
_SYNC_LOCK = threading.Lock()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _today() -> date:
    return _utc_now().date()


def _billing_period_start() -> date:
    today = _today()
    return date(today.year, today.month, 1)


def _as_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _token_is_valid(expires_at: datetime | None) -> bool:
    return bool(expires_at and expires_at > _utc_now() + timedelta(seconds=TOKEN_SKEW_SECONDS))


def _request_token(tenant_id: str, client_id: str, client_secret: str, scope: str) -> tuple[str, datetime]:
    """Client-credentials token for an arbitrary tenant + service principal."""
    token_url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
        response = client.post(
            token_url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "client_credentials",
                "scope": scope,
            },
        )
    if response.status_code >= 400:
        raise RuntimeError(f"Azure token request failed: {response.status_code} {response.text[:500]}")

    payload = response.json()
    token = payload.get("access_token")
    if not token:
        raise RuntimeError("Azure token response did not include access_token.")
    expires_in = int(payload.get("expires_in") or 3600)
    return token, _utc_now() + timedelta(seconds=expires_in)


def _get_token(scope: str) -> tuple[str, datetime]:
    if not settings.azure_tenant_id or not settings.azure_client_id or not settings.azure_client_secret:
        raise RuntimeError("AZURE_TENANT_ID, AZURE_CLIENT_ID, and AZURE_CLIENT_SECRET are required for cost sync.")
    return _request_token(
        settings.azure_tenant_id, settings.azure_client_id, settings.azure_client_secret, scope
    )


def get_azure_mgmt_token() -> str:
    global _MGMT_TOKEN, _MGMT_TOKEN_EXPIRES_AT
    if _MGMT_TOKEN and _token_is_valid(_MGMT_TOKEN_EXPIRES_AT):
        return _MGMT_TOKEN
    _MGMT_TOKEN, _MGMT_TOKEN_EXPIRES_AT = _get_token("https://management.azure.com/.default")
    return _MGMT_TOKEN


# Per-tenant management-token cache (keyed by tenant_key) for multi-tenant cost.
_TENANT_MGMT_TOKENS: dict[str, tuple[str, datetime]] = {}


def get_mgmt_token_for_tenant(tenant: dict[str, str | None]) -> str:
    """Cached management-API token for a specific configured tenant.

    The primary tenant reuses the existing global cache so behavior is unchanged
    in single-tenant deployments.
    """
    key = str(tenant.get("key") or "")
    if key == settings.azure_primary_tenant_key:
        return get_azure_mgmt_token()
    cached = _TENANT_MGMT_TOKENS.get(key)
    if cached and _token_is_valid(cached[1]):
        return cached[0]
    token, expires_at = _request_token(
        str(tenant["tenant_id"]),
        str(tenant["client_id"]),
        str(tenant["client_secret"]),
        "https://management.azure.com/.default",
    )
    _TENANT_MGMT_TOKENS[key] = (token, expires_at)
    return token


def cost_scope_for_tenant(tenant: dict[str, str | None]) -> str | None:
    """Cost Management scope (root management group) for a tenant config."""
    scope = tenant.get("scope")
    if scope:
        return str(scope).strip().strip("/")
    tenant_id = tenant.get("tenant_id")
    if tenant_id:
        return f"providers/Microsoft.Management/managementGroups/{tenant_id}"
    return None


def get_graph_token() -> str:
    global _GRAPH_TOKEN, _GRAPH_TOKEN_EXPIRES_AT
    if _GRAPH_TOKEN and _token_is_valid(_GRAPH_TOKEN_EXPIRES_AT):
        return _GRAPH_TOKEN
    _GRAPH_TOKEN, _GRAPH_TOKEN_EXPIRES_AT = _get_token("https://graph.microsoft.com/.default")
    return _GRAPH_TOKEN


def _management_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def fetch_all_subscriptions(token: str) -> list[dict[str, str]]:
    subscriptions: list[dict[str, str]] = []
    next_url: str | None = f"{MANAGEMENT_BASE}/subscriptions?api-version=2022-12-01"
    with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
        while next_url:
            response = client.get(next_url, headers=_management_headers(token))
            response.raise_for_status()
            payload = response.json()
            for item in payload.get("value", []):
                sub_id = item.get("subscriptionId")
                if not sub_id:
                    continue
                subscriptions.append(
                    {
                        "subscriptionId": str(sub_id),
                        "name": str(item.get("displayName") or sub_id),
                        "state": str(item.get("state") or "Unknown"),
                    }
                )
            next_url = payload.get("nextLink")
    logger.info("Fetched %s Azure subscriptions", len(subscriptions))
    return subscriptions


def _iso_start(value: date) -> str:
    return f"{value.isoformat()}T00:00:00Z"


def _iso_end(value: date) -> str:
    return f"{value.isoformat()}T23:59:59Z"


def _cost_query_body(group_by_service: bool = False, from_date: date | None = None, to_date: date | None = None) -> dict[str, Any]:
    dataset: dict[str, Any] = {
        "granularity": "None",
        "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
    }
    if group_by_service:
        dataset["grouping"] = [{"type": "Dimension", "name": "ServiceName"}]
    body: dict[str, Any] = {"type": "ActualCost", "timeframe": "BillingMonthToDate", "dataset": dataset}
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(from_date), "to": _iso_end(to_date)}
    return body


def _subscription_grouped_cost_query_body(from_date: date | None = None, to_date: date | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": "ActualCost",
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "None",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [{"type": "Dimension", "name": "SubscriptionId"}],
        },
    }
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(from_date), "to": _iso_end(to_date)}
    return body


def _dimension_grouped_cost_query_body(
    dimension_name: str,
    from_date: date | None = None,
    to_date: date | None = None,
    cost_type: str = "ActualCost",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": cost_type,
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "None",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [{"type": "Dimension", "name": dimension_name}],
        },
    }
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(from_date), "to": _iso_end(to_date)}
    return body


def _multi_dimension_cost_query_body(
    dimensions: list[str],
    from_date: date | None = None,
    to_date: date | None = None,
    cost_type: str = "ActualCost",
) -> dict[str, Any]:
    """Group by up to two Cost Management dimensions in a single query (the API
    cap). Used for the Service -> Meter drill-down."""
    body: dict[str, Any] = {
        "type": cost_type,
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "None",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [{"type": "Dimension", "name": name} for name in dimensions[:2]],
        },
    }
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(from_date), "to": _iso_end(to_date)}
    return body


def _resource_group_name_from_resource_id(resource_id: str) -> str | None:
    parts = [part for part in resource_id.strip("/").split("/") if part]
    for index, part in enumerate(parts):
        if part.lower() == "resourcegroups" and index + 1 < len(parts):
            return parts[index + 1]
    return None


def _resource_group_id(subscription_id: str, group_name: str | None) -> str | None:
    if not group_name:
        return None
    return f"/subscriptions/{subscription_id}/resourceGroups/{group_name}"


def _extract_cost_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    properties = payload.get("properties", {})
    columns = [str(column.get("name") or "") for column in properties.get("columns", [])]
    rows = properties.get("rows", [])
    return [dict(zip(columns, row)) for row in rows]


def _parse_iso_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def _post_cost_management(subscription_id: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    return _cost_post(url, token, body)


def _management_get_pages(url: str, token: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    next_url: str | None = url
    next_params = params
    with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
        while next_url:
            response = client.get(next_url, headers=_management_headers(token), params=next_params)
            response.raise_for_status()
            payload = response.json()
            items.extend(payload.get("value", []))
            next_url = payload.get("nextLink")
            next_params = None
    return items


def _default_cost_management_scope() -> str | None:
    if settings.azure_cost_management_scope:
        return settings.azure_cost_management_scope.strip().strip("/")
    if settings.azure_tenant_id:
        return f"providers/Microsoft.Management/managementGroups/{settings.azure_tenant_id}"
    return None


def fetch_subscription_costs_bulk(token: str, from_date: date | None = None, to_date: date | None = None, scope: str | None = None) -> tuple[dict[str, float], str | None]:
    scope = scope or _default_cost_management_scope()
    if not scope:
        return {}, "AZURE_COST_MANAGEMENT_SCOPE or AZURE_TENANT_ID is required for bulk cost query."

    url = f"{MANAGEMENT_BASE}/{scope}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    try:
        payload = _cost_post(url, token, _subscription_grouped_cost_query_body(from_date, to_date)).get("properties", {})
        columns = [str(column.get("name") or "") for column in payload.get("columns", [])]
        rows = payload.get("rows", [])
        cost_by_subscription: dict[str, float] = {}
        for row in rows:
            mapped = dict(zip(columns, row))
            subscription_id = str(
                mapped.get("SubscriptionId")
                or mapped.get("SubscriptionGuid")
                or mapped.get("Subscription")
                or ""
            ).strip()
            if subscription_id:
                cost_by_subscription[subscription_id] = _as_float(mapped.get("Cost"))
        if not cost_by_subscription:
            return {}, f"Bulk cost query at {scope} returned no subscription-level rows."
        return cost_by_subscription, None
    except Exception as exc:
        logger.warning("Bulk Cost Management query failed for scope %s: %s", scope, exc)
        return {}, str(exc)


def fetch_subscription_enrollment_accounts(token: str, scope: str | None = None) -> dict[str, str]:
    """Map subscription -> EA/MCA enrollment-account owner via a single org-scope
    Cost Management query (SubscriptionId x EnrollmentAccountName).

    Best-effort: enrollment accounts only exist on EA/MCA agreements, so on a
    pay-as-you-go (MOSP) tenant - or any transient failure - this returns an
    empty map and the sync simply leaves the owner unset."""
    scope = scope or _default_cost_management_scope()
    if not scope:
        return {}
    url = f"{MANAGEMENT_BASE}/{scope}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    body = _multi_dimension_cost_query_body(["SubscriptionId", "EnrollmentAccountName"])
    try:
        payload = _cost_post(url, token, body).get("properties", {})
        columns = [str(column.get("name") or "") for column in payload.get("columns", [])]
        out: dict[str, str] = {}
        for row in payload.get("rows", []):
            mapped = dict(zip(columns, row))
            sub_id = str(mapped.get("SubscriptionId") or mapped.get("SubscriptionGuid") or "").strip()
            name = str(mapped.get("EnrollmentAccountName") or "").strip()
            if sub_id and name and name not in {"--", "Unassigned", "N/A"}:
                out[sub_id] = name[:255]
        return out
    except Exception as exc:  # noqa: BLE001 - owner lookup is best-effort, never fatal
        logger.info("Enrollment-account lookup unavailable for scope %s: %s", scope, exc)
        return {}


def fetch_subscription_cost(subscription_id: str, token: str, from_date: date | None = None, to_date: date | None = None) -> tuple[bool, float, str | None]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    try:
        rows = _cost_post(url, token, _cost_query_body(from_date=from_date, to_date=to_date)).get("properties", {}).get("rows", [])
        return True, (_as_float(rows[0][0]) if rows else 0.0), None
    except Exception as exc:
        logger.warning("Cost query failed for subscription %s: %s", subscription_id, exc)
        return False, 0.0, str(exc)


def fetch_subscription_service_breakdown(subscription_id: str, token: str, from_date: date | None = None, to_date: date | None = None) -> list[dict[str, Any]]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    try:
        payload = _cost_post(url, token, _cost_query_body(True, from_date, to_date)).get("properties", {})
        columns = [column.get("name") for column in payload.get("columns", [])]
        rows = payload.get("rows", [])
        items: list[dict[str, Any]] = []
        for row in rows:
            mapped = dict(zip(columns, row))
            service_name = str(mapped.get("ServiceName") or mapped.get("Service") or "Unknown service")
            items.append({"service_name": service_name, "cost_usd": round(_as_float(mapped.get("Cost")), 2)})
        items.sort(key=lambda item: item["cost_usd"], reverse=True)
        return items[:10]
    except Exception as exc:
        logger.warning("Service breakdown failed for subscription %s: %s", subscription_id, exc)
        return []


def get_subscription_service_costs(
    subscription_id: str,
    token: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    """Full subscription spend, classified the way the Azure portal's invoice
    detail view classifies it:

    * ``services`` - grouped by ServiceName with a per-service **Meter**
      drill-down (the "why" behind each service, e.g. VMs -> H100 GPU SKU).
    * ``charge_types`` - the Usage vs Purchase/Reservation split. Purchases
      (reservations, savings plans) carry no ResourceId, so this is what
      explains the gap between the headline total and the resource-mapped sum.

    Uses the SAME basis as the headline subscription spend (``ActualCost`` /
    billing-month-to-date by default) so every figure reconciles to it.

    Raises ``CostManagementThrottled`` on a 429 so the caller can fall back to
    cached data instead of presenting an empty/partial breakdown.
    """
    token = token or get_azure_mgmt_token()
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"

    # 1) Service -> Meter (two-level drill-down).
    payload = _cost_post(
        url, token, _multi_dimension_cost_query_body(["ServiceName", "Meter"], from_date, to_date)
    ).get("properties", {})
    columns = [column.get("name") for column in payload.get("columns", [])]
    currency = "USD"
    svc_map: dict[str, dict[str, Any]] = {}
    for row in payload.get("rows", []):
        mapped = dict(zip(columns, row))
        cur = mapped.get("Currency") or mapped.get("BillingCurrency")
        if cur:
            currency = str(cur)
        cost = round(_as_float(mapped.get("Cost")), 2)
        if cost == 0:
            continue
        service_name = str(mapped.get("ServiceName") or mapped.get("Service") or "Unknown service")
        meter = (str(mapped.get("Meter") or mapped.get("MeterName") or "").strip()) or "Other"
        entry = svc_map.setdefault(service_name, {"service_name": service_name, "cost_usd": 0.0, "meters": {}})
        entry["cost_usd"] = round(entry["cost_usd"] + cost, 2)
        entry["meters"][meter] = round(entry["meters"].get(meter, 0.0) + cost, 2)

    services: list[dict[str, Any]] = []
    for entry in svc_map.values():
        meters = [{"meter": name, "cost_usd": value} for name, value in entry["meters"].items()]
        meters.sort(key=lambda item: item["cost_usd"], reverse=True)
        services.append(
            {"service_name": entry["service_name"], "cost_usd": entry["cost_usd"], "meters": meters}
        )
    services.sort(key=lambda item: item["cost_usd"], reverse=True)
    total = round(sum(item["cost_usd"] for item in services), 2)

    # 2) Charge-type split (Usage vs Purchase/Reservation). Best-effort: a 429
    # must still propagate (so the caller serves cache), but any other failure
    # just omits the split rather than dropping the whole breakdown.
    charge_types: list[dict[str, Any]] = []
    try:
        ct_payload = _cost_post(
            url, token, _dimension_grouped_cost_query_body("ChargeType", from_date, to_date)
        ).get("properties", {})
        ct_columns = [column.get("name") for column in ct_payload.get("columns", [])]
        ct_map: dict[str, float] = {}
        for row in ct_payload.get("rows", []):
            mapped = dict(zip(ct_columns, row))
            cost = round(_as_float(mapped.get("Cost")), 2)
            if cost == 0:
                continue
            label = str(mapped.get("ChargeType") or "Usage").strip() or "Usage"
            ct_map[label] = round(ct_map.get(label, 0.0) + cost, 2)
        charge_types = [{"charge_type": name, "cost_usd": value} for name, value in ct_map.items()]
        charge_types.sort(key=lambda item: item["cost_usd"], reverse=True)
    except CostManagementThrottled:
        raise
    except Exception as exc:  # noqa: BLE001 - charge-type split is best-effort
        logger.warning("Charge-type breakdown failed for subscription %s: %s", subscription_id, exc)

    return {
        "services": services,
        "charge_types": charge_types,
        "total_usd": total,
        "currency": currency,
    }


def fetch_resource_groups(subscription_id: str, token: str) -> list[dict[str, Any]]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/resourcegroups"
    try:
        items = _management_get_pages(url, token, {"api-version": "2021-04-01"})
        resource_groups: list[dict[str, Any]] = []
        for item in items:
            group_id = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not group_id or not name:
                continue
            resource_groups.append(
                {
                    "id": group_id,
                    "subscription_id": subscription_id,
                    "name": name,
                    "location": item.get("location"),
                    "tags": item.get("tags") or {},
                }
            )
        return resource_groups
    except Exception as exc:
        logger.warning("Resource group fetch failed for subscription %s: %s", subscription_id, exc)
        return []


def fetch_subscription_resources(subscription_id: str, token: str) -> list[dict[str, Any]]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/resources"
    try:
        items = _management_get_pages(url, token, {"api-version": "2021-04-01"})
        resources: list[dict[str, Any]] = []
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not resource_id or not name:
                continue
            group_name = _resource_group_name_from_resource_id(resource_id)
            sku = item.get("sku")
            resources.append(
                {
                    "id": resource_id,
                    "resource_group_id": _resource_group_id(subscription_id, group_name),
                    "resource_group_name": group_name,
                    "subscription_id": subscription_id,
                    "name": name,
                    "resource_type": item.get("type"),
                    "sku": (sku or {}).get("name") if isinstance(sku, dict) else sku,
                    "location": item.get("location"),
                    "tags": item.get("tags") or {},
                }
            )
        return resources
    except Exception as exc:
        logger.warning("Resource inventory fetch failed for subscription %s: %s", subscription_id, exc)
        return []


def fetch_saas_purchases(subscription_id: str, token: str) -> list[dict[str, Any]]:
    """List Marketplace / SaaS subscriptions (``Microsoft.SaaS/resources``) under
    an Azure subscription, enriched with the same "purchase" context the Azure
    SaaS blade shows: publisher, offer, plan, term, billing/payment model,
    auto-renew, status and dates.

    This is what turns a bare "SaaS = $43k" line into "a pay-as-you-go Compass
    API subscription from Core42". Fail-soft: returns [] if the SaaS RP isn't
    registered, the token lacks access, or the call errors."""
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.SaaS/resources"
    try:
        items = _management_get_pages(url, token, {"api-version": "2018-03-01-beta"})
    except Exception as exc:  # noqa: BLE001 - marketplace enrichment is best-effort
        logger.warning("SaaS purchases fetch failed for subscription %s: %s", subscription_id, exc)
        return []

    purchases: list[dict[str, Any]] = []
    for item in items:
        props = item.get("properties") or {}
        term = props.get("term") or {}
        resource_id = str(item.get("id") or "").strip()
        purchases.append(
            {
                "id": resource_id,
                "name": str(props.get("name") or item.get("name") or "SaaS subscription"),
                "publisher_id": props.get("publisherId"),
                "offer_id": props.get("offerId"),
                "plan_id": props.get("planId") or props.get("plan"),
                "status": props.get("saasSubscriptionStatus") or props.get("status"),
                "term_unit": term.get("termUnit"),
                "term_start": term.get("startDate"),
                "term_end": term.get("endDate"),
                "auto_renew": props.get("autoRenew"),
                "payment_channel": props.get("paymentChannelType"),
                "is_free_trial": props.get("isFreeTrial"),
                "quantity": props.get("quantity"),
                "created": props.get("created"),
                "last_modified": props.get("lastModified"),
                "resource_group": _resource_group_name_from_resource_id(resource_id),
            }
        )
    purchases.sort(key=lambda p: (p.get("created") or ""), reverse=True)
    return purchases


def fetch_resource_group_costs(subscription_id: str, token: str, from_date: date | None = None, to_date: date | None = None) -> list[dict[str, Any]]:
    try:
        payload = _post_cost_management(subscription_id, token, _dimension_grouped_cost_query_body("ResourceGroupName", from_date, to_date))
        items: list[dict[str, Any]] = []
        for mapped in _extract_cost_rows(payload):
            group_name = str(mapped.get("ResourceGroupName") or mapped.get("ResourceGroup") or "").strip()
            if not group_name:
                continue
            items.append(
                {
                    "resource_group_name": group_name,
                    "resource_group_id": _resource_group_id(subscription_id, group_name),
                    "subscription_id": subscription_id,
                    "cost_usd": round(_as_float(mapped.get("Cost")), 4),
                }
            )
        items.sort(key=lambda item: item["cost_usd"], reverse=True)
        return items
    except Exception as exc:
        logger.warning("Resource group cost query failed for subscription %s: %s", subscription_id, exc)
        return []


def fetch_resource_costs(subscription_id: str, token: str, from_date: date | None = None, to_date: date | None = None) -> list[dict[str, Any]]:
    try:
        payload = _post_cost_management(subscription_id, token, _dimension_grouped_cost_query_body("ResourceId", from_date, to_date))
        items: list[dict[str, Any]] = []
        for mapped in _extract_cost_rows(payload):
            resource_id = str(mapped.get("ResourceId") or mapped.get("Resource") or "").strip()
            if not resource_id:
                continue
            items.append(
                {
                    "resource_id": resource_id,
                    "resource_group_id": _resource_group_id(subscription_id, _resource_group_name_from_resource_id(resource_id)),
                    "subscription_id": subscription_id,
                    "cost_usd": round(_as_float(mapped.get("Cost")), 4),
                }
            )
        items.sort(key=lambda item: item["cost_usd"], reverse=True)
        return items
    except Exception as exc:
        logger.warning("Resource cost query failed for subscription %s: %s", subscription_id, exc)
        return []


def fetch_subscription_forecast(subscription_id: str, token: str, from_date: date | None = None, to_date: date | None = None) -> list[dict[str, Any]]:
    body: dict[str, Any] = {
        "type": "ActualCost",
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "Monthly",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
        },
    }
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(from_date), "to": _iso_end(to_date)}

    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/forecast?api-version=2023-03-01"
    try:
        return _extract_cost_rows(_cost_post(url, token, body))
    except Exception as exc:
        logger.warning("Subscription forecast failed for subscription %s: %s", subscription_id, exc)
        return []


def fetch_vm_power_states(subscription_id: str, token: str) -> dict[str, str]:
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Compute/virtualMachines"
    try:
        items = _management_get_pages(url, token, {"api-version": "2023-09-01", "statusOnly": "true"})
        states: dict[str, str] = {}
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            if not resource_id:
                continue
            statuses = ((item.get("properties") or {}).get("instanceView") or {}).get("statuses") or []
            for status in statuses:
                code = str((status or {}).get("code") or "")
                if code.lower().startswith("powerstate/"):
                    states[resource_id] = code.split("/", 1)[1].replace("VM ", "").title()
                    break
        return states
    except Exception as exc:
        logger.warning("VM power state fetch failed for subscription %s: %s", subscription_id, exc)
        return {}


def list_vm_details(subscription_id: str, token: str) -> dict[str, dict[str, Any]]:
    """Map lowercased VM id -> {power_state, vm_size, os_type}.

    The subscription-wide "List All" endpoint does NOT support
    ``$expand=instanceView`` (it returns HTTP 400); run-time status must be
    fetched with ``statusOnly=true`` instead. So we make two cheap, paged calls:
    a plain List for the static model (size/OS) and ``fetch_vm_power_states``
    (statusOnly) for power, then merge them by id.
    """
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Compute/virtualMachines"
    details: dict[str, dict[str, Any]] = {}
    try:
        items = _management_get_pages(url, token, {"api-version": "2023-09-01"})
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            if not resource_id:
                continue
            properties = item.get("properties") or {}
            hardware = properties.get("hardwareProfile") or {}
            os_disk = (properties.get("storageProfile") or {}).get("osDisk") or {}
            details[resource_id.lower()] = {
                "power_state": None,
                "vm_size": hardware.get("vmSize"),
                "os_type": os_disk.get("osType"),
                "license_type": properties.get("licenseType"),
            }
    except Exception as exc:
        logger.warning("VM list fetch failed for subscription %s: %s", subscription_id, exc)

    try:
        for resource_id, power in fetch_vm_power_states(subscription_id, token).items():
            entry = details.setdefault(
                resource_id.lower(), {"power_state": None, "vm_size": None, "os_type": None, "license_type": None}
            )
            entry["power_state"] = power
    except Exception as exc:
        logger.warning("VM power state fetch failed for subscription %s: %s", subscription_id, exc)

    return details


def list_managed_disks(subscription_id: str, token: str) -> dict[str, dict[str, Any]]:
    """Map lowercased managed-disk id -> {disk_state, managed_by, size_gb}.

    ``diskState == "Unattached"`` (or a null ``managedBy``) means the disk is
    orphaned and still billed - a prime waste signal.
    """
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Compute/disks"
    try:
        items = _management_get_pages(url, token, {"api-version": "2023-04-02"})
        disks: dict[str, dict[str, Any]] = {}
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            if not resource_id:
                continue
            properties = item.get("properties") or {}
            disks[resource_id.lower()] = {
                "disk_state": properties.get("diskState"),
                "managed_by": item.get("managedBy"),
                "size_gb": properties.get("diskSizeGB"),
            }
        return disks
    except Exception as exc:
        logger.warning("Managed disk fetch failed for subscription %s: %s", subscription_id, exc)
        return {}


def list_public_ips(subscription_id: str, token: str) -> dict[str, dict[str, Any]]:
    """Map lowercased public-IP id -> {attached, sku}. An unattached public IP
    (no ``ipConfiguration``) on a Standard SKU is billed for nothing."""
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Network/publicIPAddresses"
    try:
        items = _management_get_pages(url, token, {"api-version": "2023-09-01"})
        ips: dict[str, dict[str, Any]] = {}
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            if not resource_id:
                continue
            properties = item.get("properties") or {}
            ips[resource_id.lower()] = {
                "attached": bool(properties.get("ipConfiguration")),
                "sku": ((item.get("sku") or {}).get("name")) if isinstance(item.get("sku"), dict) else item.get("sku"),
            }
        return ips
    except Exception as exc:
        logger.warning("Public IP fetch failed for subscription %s: %s", subscription_id, exc)
        return {}


def list_snapshots(subscription_id: str, token: str) -> dict[str, dict[str, Any]]:
    """Map lowercased snapshot id -> {time_created, size_gb} so we can flag
    snapshots that have outlived their usefulness."""
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Compute/snapshots"
    try:
        items = _management_get_pages(url, token, {"api-version": "2023-04-02"})
        snapshots: dict[str, dict[str, Any]] = {}
        for item in items:
            resource_id = str(item.get("id") or "").strip()
            if not resource_id:
                continue
            properties = item.get("properties") or {}
            snapshots[resource_id.lower()] = {
                "time_created": properties.get("timeCreated"),
                "size_gb": properties.get("diskSizeGB"),
            }
        return snapshots
    except Exception as exc:
        logger.warning("Snapshot fetch failed for subscription %s: %s", subscription_id, exc)
        return {}


def fetch_resource_metrics(resource_id: str, token: str, metric_names: list[str], days: int = 30) -> dict[str, float | None]:
    if not resource_id or not metric_names:
        return {}
    end_at = _utc_now()
    start_at = end_at - timedelta(days=max(days, 1))
    url = f"{MANAGEMENT_BASE}/{resource_id.strip('/')}/providers/microsoft.insights/metrics"
    params = {
        "api-version": "2018-01-01",
        "metricnames": ",".join(metric_names),
        "timespan": f"{start_at.isoformat()}Z/{end_at.isoformat()}Z",
        "interval": "P1D",
        "aggregation": "Average",
    }
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(url, headers=_management_headers(token), params=params)
        response.raise_for_status()
        averages: dict[str, float | None] = {}
        for metric in response.json().get("value", []):
            name = str(((metric.get("name") or {}).get("value")) or "")
            values: list[float] = []
            for series in metric.get("timeseries", []):
                for point in series.get("data", []):
                    if point.get("average") is not None:
                        values.append(_as_float(point.get("average")))
            averages[name] = round(sum(values) / len(values), 2) if values else None
        return averages
    except Exception as exc:
        logger.warning("Metric fetch failed for resource %s: %s", resource_id, exc)
        return {}


def fetch_resource_activity(resource_id: str, token: str, days: int = 30) -> list[dict[str, Any]]:
    parts = [part for part in resource_id.strip("/").split("/") if part]
    try:
        subscription_id = parts[parts.index("subscriptions") + 1]
    except (ValueError, IndexError):
        return []

    end_at = _utc_now()
    start_at = end_at - timedelta(days=max(days, 1))
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/microsoft.insights/eventtypes/management/values"
    params = {
        "api-version": "2015-04-01",
        "$filter": f"eventTimestamp ge '{start_at.isoformat()}Z' and eventTimestamp le '{end_at.isoformat()}Z' and resourceUri eq '{resource_id}'",
    }
    try:
        events = _management_get_pages(url, token, params)
        return [
            {
                "event_name": ((event.get("operationName") or {}).get("value")) or event.get("operationName"),
                "caller": event.get("caller"),
                "event_timestamp": event.get("eventTimestamp"),
                "status": ((event.get("status") or {}).get("value")) or event.get("status"),
                "resource_id": event.get("resourceId") or resource_id,
            }
            for event in events
        ]
    except Exception as exc:
        logger.warning("Activity fetch failed for resource %s: %s", resource_id, exc)
        return []


def fetch_resource_role_assignments(resource_id: str, token: str) -> list[dict[str, Any]]:
    url = f"{MANAGEMENT_BASE}/{resource_id.strip('/')}/providers/Microsoft.Authorization/roleAssignments"
    try:
        items = _management_get_pages(url, token, {"api-version": "2022-04-01"})
        assignments: list[dict[str, Any]] = []
        for item in items:
            properties = item.get("properties") or {}
            assignments.append(
                {
                    "id": item.get("id"),
                    "scope": properties.get("scope"),
                    "principal_id": properties.get("principalId"),
                    "principal_type": properties.get("principalType"),
                    "role_definition_id": properties.get("roleDefinitionId"),
                    "created_on": properties.get("createdOn"),
                    "updated_on": properties.get("updatedOn"),
                }
            )
        return assignments
    except Exception as exc:
        logger.warning("Role assignment fetch failed for resource %s: %s", resource_id, exc)
        return []


def list_resource_groups(subscription_id: str, token: str | None = None) -> list[dict[str, Any]]:
    token = token or get_azure_mgmt_token()
    groups = fetch_resource_groups(subscription_id, token)
    return [{"id": group.get("id"), "name": group.get("name"), "location": group.get("location")} for group in groups]


def list_resources(subscription_id: str, resource_group_name: str, token: str | None = None) -> list[dict[str, Any]]:
    token = token or get_azure_mgmt_token()
    encoded_group = quote(resource_group_name, safe="")
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/resourceGroups/{encoded_group}/resources"
    try:
        items = _management_get_pages(url, token, {"api-version": "2021-04-01", "$expand": "createdTime,changedTime"})
        resources: list[dict[str, Any]] = []
        for item in items:
            sku = item.get("sku")
            properties = item.get("properties") or {}
            resources.append(
                {
                    "id": item.get("id"),
                    "name": item.get("name"),
                    "type": item.get("type"),
                    "sku": item.get("kind") or ((sku or {}).get("name") if isinstance(sku, dict) else sku),
                    "location": item.get("location"),
                    "tags": item.get("tags") or {},
                    "changed_time": item.get("changedTime") or properties.get("changedTime"),
                    "created_time": item.get("createdTime") or properties.get("createdTime"),
                }
            )
        return resources
    except Exception as exc:
        logger.warning("Resource list failed for subscription %s resource group %s: %s", subscription_id, resource_group_name, exc)
        return []


def get_resource_costs(
    subscription_id: str,
    from_date: str | date | None = None,
    to_date: str | date | None = None,
    token: str | None = None,
) -> list[dict[str, Any]]:
    """Per-resource spend grouped by ResourceId.

    Uses the SAME basis as the headline subscription spend and the by-service
    breakdown - ``ActualCost`` and, when no explicit range is given,
    ``BillingMonthToDate`` - so per-resource costs reconcile with the total.

    Previously this used ``type: "Usage"`` over a *calendar* month, which did
    not match the ActualCost/billing-month headline and made resource costs look
    far smaller than the real bill (e.g. VM spend showing a fraction of the
    actual Virtual Machines service charge).
    """
    token = token or get_azure_mgmt_token()
    start = _parse_iso_date(from_date) if from_date else None
    end = _parse_iso_date(to_date) if to_date else None
    # AmortizedCost (not ActualCost): spreads reservation / savings-plan
    # commitments back onto the resources that consumed them, so VMs covered by a
    # plan show their real monthly cost instead of $0. Identical to ActualCost
    # when no reservations exist.
    body = _dimension_grouped_cost_query_body("ResourceId", start, end, cost_type="AmortizedCost")
    try:
        payload = _post_cost_management(subscription_id, token, body)
        costs: list[dict[str, Any]] = []
        for mapped in _extract_cost_rows(payload):
            resource_id = str(mapped.get("ResourceId") or mapped.get("Resource") or "").strip()
            if resource_id:
                costs.append({"resource_id": resource_id, "cost_usd": round(_as_float(mapped.get("Cost")), 4)})
        costs.sort(key=lambda item: item["cost_usd"], reverse=True)
        return costs
    except CostManagementThrottled:
        # Propagate so the caller preserves last-good costs instead of wiping
        # them to zero on a transient throttle.
        raise
    except Exception as exc:
        logger.warning("Prompt-compatible resource cost query failed for subscription %s: %s", subscription_id, exc)
        return []


def get_resource_cost(
    subscription_id: str,
    resource_id: str,
    from_date: str | date | None = None,
    to_date: str | date | None = None,
    token: str | None = None,
) -> float | None:
    """Month-to-date cost for a single resource via a filtered Cost Management query.

    Uses ``ActualCost`` and, when no explicit range is given, ``BillingMonthToDate``
    so a single-resource refresh matches the resource table and the subscription
    headline. Returns ``None`` (not 0.0) when the query is throttled so the caller
    can keep the existing value rather than overwriting a real cost with a zero.
    """
    token = token or get_azure_mgmt_token()
    body: dict[str, Any] = {
        "type": "AmortizedCost",
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "None",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
            "grouping": [{"type": "Dimension", "name": "ResourceId"}],
            "filter": {"dimensions": {"name": "ResourceId", "operator": "In", "values": [resource_id]}},
        },
    }
    if from_date and to_date:
        body["timeframe"] = "Custom"
        body["timePeriod"] = {"from": _iso_start(_parse_iso_date(from_date)), "to": _iso_end(_parse_iso_date(to_date))}
    try:
        payload = _post_cost_management(subscription_id, token, body)
        total = 0.0
        for mapped in _extract_cost_rows(payload):
            total += _as_float(mapped.get("Cost"))
        return round(total, 4)
    except CostManagementThrottled:
        logger.warning("Single-resource cost query throttled for %s; keeping existing value", resource_id)
        return None
    except Exception as exc:
        logger.warning("Single-resource cost query failed for %s: %s", resource_id, exc)
        return 0.0


def _usage_date_to_iso(raw: Any) -> str | None:
    """Normalize a Cost Management date cell to YYYY-MM-DD.

    Daily granularity returns an int like ``20260131``; monthly granularity
    returns a first-of-month timestamp like ``2026-01-01T00:00:00``.
    """
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None
    digits = text.split("T", 1)[0].replace("-", "")
    if len(digits) >= 8 and digits[:8].isdigit():
        d = digits[:8]
        return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
    return None


def fetch_subscription_cost_timeseries(
    subscription_id: str,
    token: str | None = None,
    daily_days: int = 90,
    monthly_months: int = 13,
) -> dict[str, Any]:
    """Pull a subscription's actual-cost timeline from Cost Management.

    Runs a single daily-granularity query through the global rate gate over the
    last ~12 months (the Query API rejects "Monthly" granularity and caps daily
    ranges near a year), then derives the 90-day daily chart and the monthly
    rollup from it. Powers the Disabled Subscriptions billing view, which shows
    when a subscription billed, the trend, and when it effectively stopped.

    Raises ``CostManagementThrottled`` if Azure rate-limits beyond our retry
    budget so the caller can surface that instead of a misleading empty timeline.
    """
    token = token or get_azure_mgmt_token()
    today = _today()

    # The Cost Management *Query* API only supports "Daily" / "None" granularity
    # ("Monthly" returns 400) and caps daily ranges at ~1 year. So we pull a
    # single daily series over the last ~12 months and derive both the 90-day
    # daily chart and the monthly rollup from it in one call.
    months_back = max(int(monthly_months), 1)
    anchor = _billing_period_start()
    year = anchor.year
    month = anchor.month - (months_back - 1)
    while month <= 0:
        month += 12
        year -= 1
    monthly_start = date(year, month, 1)
    window_start = max(monthly_start, today - timedelta(days=363))

    body: dict[str, Any] = {
        "type": "ActualCost",
        "timeframe": "Custom",
        "timePeriod": {"from": _iso_start(window_start), "to": _iso_end(today)},
        "dataset": {
            "granularity": "Daily",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
        },
    }

    payload = _post_cost_management(subscription_id, token, body)
    currency = "USD"
    points: list[tuple[str, float]] = []
    for mapped in _extract_cost_rows(payload):
        iso = _usage_date_to_iso(mapped.get("UsageDate") or mapped.get("UsageDateTime") or mapped.get("Date"))
        if not iso:
            continue
        currency = str(mapped.get("Currency") or currency)
        points.append((iso, round(_as_float(mapped.get("Cost")), 4)))
    points.sort(key=lambda item: item[0])

    daily_cutoff = (today - timedelta(days=max(int(daily_days), 1))).isoformat()
    daily = [{"date": day, "cost_usd": cost} for day, cost in points if day >= daily_cutoff]

    monthly_totals: dict[str, float] = {}
    for day, cost in points:
        key = day[:7]
        monthly_totals[key] = round(monthly_totals.get(key, 0.0) + cost, 4)
    monthly = [{"billing_period": key, "cost_usd": value} for key, value in sorted(monthly_totals.items())]

    billed_days = [day for day, cost in points if cost > 0]
    total_in_window = round(sum(cost for _, cost in points), 4)
    return {
        "daily": daily,
        "monthly": monthly,
        "last_billed_date": billed_days[-1] if billed_days else None,
        "first_billed_date": billed_days[0] if billed_days else None,
        "total_in_window_usd": total_in_window,
        "currency": currency,
    }


def _power_state_from_instance_view(instance_view: dict[str, Any]) -> str | None:
    for status in (instance_view or {}).get("statuses") or []:
        code = str((status or {}).get("code") or "")
        if code.lower().startswith("powerstate/"):
            return code.split("/", 1)[1].replace("VM ", "").title()
    return None


_RESOURCE_DETAIL_API_VERSIONS = {
    "microsoft.compute/disks": "2023-04-02",
    "microsoft.compute/snapshots": "2023-04-02",
    "microsoft.network/publicipaddresses": "2023-09-01",
    "microsoft.compute/virtualmachines": "2023-09-01",
}


def fetch_resource_detail(resource_id: str, resource_type: str, token: str) -> dict[str, Any]:
    """Type-aware ARM GET that returns a normalized property map for the four
    high-value waste types. Keys match what `_classify_waste` expects so the
    result can be fed straight into a single-resource WasteContext.

    Returns ``{}`` for any other type (cost/activity still refresh)."""
    normalized_type = (resource_type or "").lower()
    api_version = _RESOURCE_DETAIL_API_VERSIONS.get(normalized_type)
    if not api_version:
        return {}
    params = {"api-version": api_version}
    if normalized_type == "microsoft.compute/virtualmachines":
        params["$expand"] = "instanceView"
    url = f"{MANAGEMENT_BASE}/{resource_id.strip('/')}"
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(url, headers=_management_headers(token), params=params)
        response.raise_for_status()
        item = response.json()
        properties = item.get("properties") or {}
        if normalized_type == "microsoft.compute/disks":
            return {
                "disk_state": properties.get("diskState"),
                "managed_by": item.get("managedBy"),
                "size_gb": properties.get("diskSizeGB"),
            }
        if normalized_type == "microsoft.compute/snapshots":
            return {
                "time_created": properties.get("timeCreated"),
                "size_gb": properties.get("diskSizeGB"),
            }
        if normalized_type == "microsoft.network/publicipaddresses":
            sku = item.get("sku")
            return {
                "attached": bool(properties.get("ipConfiguration")),
                "sku": (sku or {}).get("name") if isinstance(sku, dict) else sku,
            }
        if normalized_type == "microsoft.compute/virtualmachines":
            hardware = properties.get("hardwareProfile") or {}
            os_disk = (properties.get("storageProfile") or {}).get("osDisk") or {}
            return {
                "power_state": _power_state_from_instance_view(properties.get("instanceView") or {}),
                "vm_size": hardware.get("vmSize"),
                "os_type": os_disk.get("osType"),
                "license_type": properties.get("licenseType"),
            }
        return {}
    except Exception as exc:
        logger.warning("Resource detail fetch failed for %s: %s", resource_id, exc)
        return {}


def get_vm_metrics(subscription_id: str, resource_id: str, token: str | None = None) -> dict[str, Any]:
    """Fetch 30 days of VM CPU at daily granularity.

    Returns ``cpu_avg`` (mean of daily averages), ``cpu_max`` (peak daily
    maximum), ``cpu_series`` (list of ``{date, cpu}`` daily averages for a trend
    chart) and ``memory_avg_bytes``. Daily (P1D) granularity gives ~30 clean
    points for the UI and lets the caller compute consecutive idle days.
    """
    token = token or get_azure_mgmt_token()
    end_at = _utc_now()
    start_at = end_at - timedelta(days=30)
    url = f"{MANAGEMENT_BASE}/{resource_id.strip('/')}/providers/Microsoft.Insights/metrics"
    params = {
        "api-version": "2023-10-01",
        "metricnames": "Percentage CPU,Available Memory Bytes",
        "timespan": f"{start_at.isoformat()}Z/{end_at.isoformat()}Z",
        "interval": "P1D",
        "aggregation": "Average,Maximum",
    }
    result: dict[str, Any] = {"cpu_avg": None, "cpu_max": None, "memory_avg_bytes": None, "cpu_series": []}
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(url, headers=_management_headers(token), params=params)
        response.raise_for_status()
        for metric in response.json().get("value", []):
            metric_name = str(((metric.get("name") or {}).get("value")) or "").lower()
            if metric_name == "percentage cpu":
                avg_by_day: dict[str, list[float]] = {}
                max_by_day: dict[str, list[float]] = {}
                for series in metric.get("timeseries", []):
                    for point in series.get("data", []):
                        day = str(point.get("timeStamp") or "")[:10]
                        if not day:
                            continue
                        if point.get("average") is not None:
                            avg_by_day.setdefault(day, []).append(_as_float(point.get("average")))
                        if point.get("maximum") is not None:
                            max_by_day.setdefault(day, []).append(_as_float(point.get("maximum")))
                cpu_series = [
                    {"date": day, "cpu": round(sum(vals) / len(vals), 2)}
                    for day, vals in sorted(avg_by_day.items())
                ]
                all_avgs = [v for vals in avg_by_day.values() for v in vals]
                all_maxs = [v for vals in max_by_day.values() for v in vals]
                result["cpu_series"] = cpu_series
                result["cpu_avg"] = round(sum(all_avgs) / len(all_avgs), 2) if all_avgs else None
                result["cpu_max"] = (
                    round(max(all_maxs), 2) if all_maxs else (round(max(all_avgs), 2) if all_avgs else None)
                )
            elif metric_name == "available memory bytes":
                mem_values = [
                    _as_float(point.get("average"))
                    for series in metric.get("timeseries", [])
                    for point in series.get("data", [])
                    if point.get("average") is not None
                ]
                result["memory_avg_bytes"] = round(sum(mem_values) / len(mem_values), 2) if mem_values else None
        return result
    except Exception as exc:
        logger.warning("Prompt-compatible VM metric fetch failed for resource %s: %s", resource_id, exc)
        return result


_GUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _looks_like_guid(value: str | None) -> bool:
    """True for a bare object/app id like ``2ab73172-0216-43ad-b31d-980b6d380032``.

    The Activity Log ``caller`` is a UPN/email for interactive users but a raw
    GUID for service principals / managed identities (automation, Terraform,
    AKS, etc.). We use this to decide when a Graph lookup is worth doing.
    """
    return bool(value and _GUID_RE.fullmatch(value.strip()))


def get_activity_log_last_caller(
    subscription_id: str,
    resource_id: str,
    token: str | None = None,
    graph_token: str | None = None,
) -> dict[str, Any]:
    token = token or get_azure_mgmt_token()
    start_at = _utc_now() - timedelta(days=30)
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.Insights/eventtypes/management/values"
    params = {
        "api-version": "2015-04-01",
        "$filter": f"resourceId eq '{resource_id}' and eventTimestamp ge '{start_at.isoformat()}Z'",
        "$select": "eventTimestamp,caller,operationName",
        "$top": "1",
        "$orderby": "eventTimestamp desc",
    }
    empty = {"caller_upn": None, "caller_name": None, "is_automation": False, "last_action_at": None, "last_action": None}
    try:
        # IMPORTANT: do a single request, not _management_get_pages. The activity
        # log API returns many (often empty) continuation pages across the time
        # range even with $top=1, and following every nextLink can stall the sync
        # for minutes per VM. We only need the most recent event ($orderby desc).
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(url, headers=_management_headers(token), params=params)
        response.raise_for_status()
        events = response.json().get("value") or []
        if not events:
            return empty
        event = events[0]
        operation = event.get("operationName") or {}
        caller = event.get("caller")
        caller_upn = caller
        caller_name: str | None = None
        is_automation = _looks_like_guid(caller)
        if is_automation:
            # Non-human identity: resolve the GUID to a friendly display name via
            # Graph so the UI never shows a raw object id. Cached + best-effort -
            # a single lookup, unlike the (removed) per-principal RBAC resolution.
            try:
                gtok = graph_token or get_graph_token()
            except Exception:
                gtok = None
            if gtok:
                resolved = _resolve_directory_object(str(caller), gtok)
                caller_name = resolved.get("user_name")
                caller_upn = resolved.get("user_upn") or caller
        return {
            "caller_upn": caller_upn,
            "caller_name": caller_name,
            "is_automation": is_automation,
            "last_action_at": event.get("eventTimestamp"),
            "last_action": operation.get("value") if isinstance(operation, dict) else operation,
        }
    except Exception as exc:
        logger.warning("Prompt-compatible activity lookup failed for resource %s: %s", resource_id, exc)
        return empty


_ROLE_DEFINITION_NAMES = {
    "8e3af657-a8ff-443c-a75c-2fe8c4bcb635": "Owner",
    "b24988ac-6180-42a0-ab88-20f7382dd24c": "Contributor",
    "acdd72a7-3385-48ef-bd42-f606fba81ae7": "Reader",
}


def _role_name_from_definition_id(role_definition_id: str | None) -> str | None:
    if not role_definition_id:
        return None
    role_guid = role_definition_id.strip("/").split("/")[-1].lower()
    return _ROLE_DEFINITION_NAMES.get(role_guid) or role_guid


# Process-wide cache of Graph directory lookups. The same subscription/RG-scoped
# principals (service principals, group ids, deleted identities) are attached to
# many resources via inherited role assignments, so without this every resource
# would re-resolve the same id - including hammering Graph with identical 404s for
# principals that no longer exist. Negative results are cached too.
_DIRECTORY_OBJECT_CACHE: dict[str, dict[str, Any]] = {}


def _resolve_directory_object(principal_id: str, graph_token: str) -> dict[str, Any]:
    cached = _DIRECTORY_OBJECT_CACHE.get(principal_id)
    if cached is not None:
        return cached

    url = f"{GRAPH_BASE}/v1.0/directoryObjects/{quote(principal_id, safe='')}"
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(url, headers={"Authorization": f"Bearer {graph_token}", "Accept": "application/json"})
        response.raise_for_status()
        payload = response.json()
        result = {
            "user_upn": payload.get("userPrincipalName") or payload.get("mail") or payload.get("appId"),
            "user_name": payload.get("displayName"),
        }
    except httpx.HTTPStatusError as exc:
        # A 404 just means the principal no longer exists in the directory (deleted
        # user/SP). That is expected and not actionable - cache it quietly so we
        # never look it up again. Other status errors are logged once.
        if exc.response.status_code != 404:
            logger.warning("Directory object lookup failed for principal %s: %s", principal_id, exc)
        result = {"user_upn": None, "user_name": None}
    except Exception as exc:
        logger.warning("Directory object lookup failed for principal %s: %s", principal_id, exc)
        result = {"user_upn": None, "user_name": None}

    _DIRECTORY_OBJECT_CACHE[principal_id] = result
    return result


def get_role_assignments(subscription_id: str, resource_id: str, token: str | None = None, graph_token: str | None = None) -> list[dict[str, Any]]:
    token = token or get_azure_mgmt_token()
    try:
        graph_token = graph_token or get_graph_token()
    except Exception as exc:
        logger.warning("Graph token unavailable for role principal resolution: %s", exc)
        graph_token = None

    url = f"{MANAGEMENT_BASE}/{resource_id.strip('/')}/providers/Microsoft.Authorization/roleAssignments"
    try:
        items = _management_get_pages(url, token, {"api-version": "2022-04-01", "$filter": "atScope()"})
        assignments: list[dict[str, Any]] = []
        for item in items:
            properties = item.get("properties") or {}
            principal_id = properties.get("principalId")
            principal = _resolve_directory_object(str(principal_id), graph_token) if principal_id and graph_token else {"user_upn": None, "user_name": None}
            role_definition_id = properties.get("roleDefinitionId")
            assignments.append(
                {
                    "principal_id": principal_id,
                    "user_upn": principal.get("user_upn"),
                    "user_name": principal.get("user_name"),
                    "role_definition_id": role_definition_id,
                    "role": _role_name_from_definition_id(role_definition_id),
                }
            )
        return assignments
    except Exception as exc:
        logger.warning("Prompt-compatible role assignment fetch failed for resource %s: %s", resource_id, exc)
        return []


def get_subscription_forecast(subscription_id: str, token: str | None = None) -> dict[str, Any]:
    token = token or get_azure_mgmt_token()
    body: dict[str, Any] = {
        "type": "Usage",
        "timeframe": "BillingMonthToDate",
        "dataset": {
            "granularity": "Daily",
            "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
        },
        "includeActualCost": False,
        "includeFreshPartialCost": False,
    }
    url = f"{MANAGEMENT_BASE}/subscriptions/{subscription_id}/providers/Microsoft.CostManagement/forecast?api-version=2023-03-01"
    try:
        total = sum(_as_float(mapped.get("Cost")) for mapped in _extract_cost_rows(_cost_post(url, token, body)))
        return {"forecast_eom_usd": round(total, 4), "method": "azure_forecast_api"}
    except Exception as exc:
        logger.warning("Prompt-compatible forecast failed for subscription %s: %s", subscription_id, exc)
        return {"forecast_eom_usd": None, "method": "unavailable"}


def fetch_license_skus(graph_token: str) -> list[dict[str, Any]]:
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            response = client.get(f"{GRAPH_BASE}/v1.0/subscribedSkus", headers={"Authorization": f"Bearer {graph_token}", "Accept": "application/json"})
        response.raise_for_status()
        items = []
        for sku in response.json().get("value", []):
            total = int((sku.get("prepaidUnits") or {}).get("enabled") or 0)
            consumed = int(sku.get("consumedUnits") or 0)
            items.append(
                {
                    "sku_id": str(sku.get("skuId") or ""),
                    "sku_name": str(sku.get("skuPartNumber") or sku.get("skuId") or "Unknown SKU"),
                    "total": total,
                    "consumed": consumed,
                    "unused": max(total - consumed, 0),
                }
            )
        return items
    except Exception as exc:
        logger.warning("License SKU fetch failed: %s", exc)
        return []


def run_cost_sync(db: Session, triggered_by: str = "scheduler") -> CostSyncLog:
    _SYNC_LOCK.acquire()
    now = _utc_now()
    sync_log = CostSyncLog(started_at=now, status="running", triggered_by=triggered_by)
    db.add(sync_log)
    db.commit()
    db.refresh(sync_log)
    try:
        tenants = settings.cost_tenants
        if not tenants:
            raise RuntimeError("AZURE_TENANT_ID, AZURE_CLIENT_ID, and AZURE_CLIENT_SECRET are required for cost sync.")
        primary_key = settings.azure_primary_tenant_key

        tags = {tag.subscription_id: tag for tag in db.query(SubscriptionTag).all()}
        existing = {row.subscription_id: row for row in db.query(SubscriptionRegistry).all()}
        new_count = 0
        cost_failures: list[tuple[str, str]] = []

        # --- Discover subscriptions per tenant (each tagged with its tenant_key) ---
        # A dev-tenant failure must never break the primary sync, so non-primary
        # tenant errors are recorded and skipped; a primary failure still raises.
        subscriptions: list[dict[str, Any]] = []
        enrollment_accounts: dict[str, str] = {}
        tenant_tokens: dict[str, str] = {}
        tenant_scopes: dict[str, str | None] = {}
        synced_tenant_keys: set[str] = set()

        for tenant in tenants:
            tkey = str(tenant["key"])
            try:
                ttoken = get_mgmt_token_for_tenant(tenant)
                tscope = cost_scope_for_tenant(tenant)
                tsubs = fetch_all_subscriptions(ttoken)
            except Exception as exc:
                if tkey == primary_key:
                    raise
                cost_failures.append((f"tenant:{tkey}", str(exc)))
                logger.warning("Tenant %s subscription discovery failed: %s", tkey, exc)
                continue
            tenant_tokens[tkey] = ttoken
            tenant_scopes[tkey] = tscope
            synced_tenant_keys.add(tkey)
            for sub in tsubs:
                sub["tenant_key"] = tkey
                subscriptions.append(sub)
            try:
                enrollment_accounts.update(fetch_subscription_enrollment_accounts(ttoken, scope=tscope))
            except Exception as exc:  # noqa: BLE001 - owner lookup is best-effort
                logger.info("Enrollment lookup failed for tenant %s: %s", tkey, exc)

        current_ids = {item["subscriptionId"] for item in subscriptions}

        # Deactivate only subscriptions whose tenant we actually synced this run,
        # so a skipped/failed tenant never wrongly marks its subscriptions inactive.
        for row in existing.values():
            row_tenant = row.tenant_key or primary_key
            if row.is_active and row_tenant in synced_tenant_keys and row.subscription_id not in current_ids:
                row.is_active = False
                row.last_seen_at = now

        for item in subscriptions:
            sub_id = item["subscriptionId"]
            tag = tags.get(sub_id)
            product_group, environment = (tag.product_group, tag.environment) if tag else auto_classify(item["name"])
            is_new = sub_id not in existing
            existing_row = existing.get(sub_id)
            previous_state = existing_row.state if existing_row else None
            state_changed_at = (
                now
                if is_new or previous_state != item["state"] or not existing_row or not existing_row.state_changed_at
                else existing_row.state_changed_at
            )
            disabled_since_at = None
            if item["state"] == "Disabled":
                disabled_since_at = (
                    existing_row.disabled_since_at
                    if existing_row and previous_state == "Disabled" and existing_row.disabled_since_at
                    else now
                )
            if is_new:
                new_count += 1
            enrollment_name = enrollment_accounts.get(sub_id)
            registry_stmt = insert(SubscriptionRegistry).values(
                subscription_id=sub_id,
                tenant_key=item["tenant_key"],
                name=item["name"],
                state=item["state"],
                product_group=product_group,
                environment=environment,
                is_tagged=bool(tag),
                first_seen_at=now,
                last_seen_at=now,
                state_changed_at=state_changed_at,
                disabled_since_at=disabled_since_at,
                is_active=True,
                enrollment_account_name=enrollment_name,
            )
            registry_set: dict[str, Any] = {
                "tenant_key": registry_stmt.excluded.tenant_key,
                "name": registry_stmt.excluded.name,
                "state": registry_stmt.excluded.state,
                "product_group": registry_stmt.excluded.product_group,
                "environment": registry_stmt.excluded.environment,
                "is_tagged": registry_stmt.excluded.is_tagged,
                "last_seen_at": registry_stmt.excluded.last_seen_at,
                "state_changed_at": registry_stmt.excluded.state_changed_at,
                "disabled_since_at": registry_stmt.excluded.disabled_since_at,
                "is_active": True,
            }
            # Only overwrite the owner when we actually resolved one this run, so a
            # transient lookup miss never wipes a previously-known account owner.
            if enrollment_name:
                registry_set["enrollment_account_name"] = registry_stmt.excluded.enrollment_account_name
            db.execute(
                registry_stmt.on_conflict_do_update(
                    index_elements=[SubscriptionRegistry.subscription_id],
                    set_=registry_set,
                )
            )
        db.commit()

        # --- Costs per tenant (bulk query at each tenant's scope), merged ---
        cost_results: dict[str, float] = {}
        for tkey in synced_tenant_keys:
            ttoken = tenant_tokens[tkey]
            tscope = tenant_scopes[tkey]
            tenant_sub_ids = {s["subscriptionId"] for s in subscriptions if s["tenant_key"] == tkey}
            tenant_costs, bulk_error = fetch_subscription_costs_bulk(ttoken, scope=tscope)
            for sub_id, cost in tenant_costs.items():
                cost_results[sub_id] = cost
            missing_cost_ids = sorted(tenant_sub_ids - set(tenant_costs))
            if missing_cost_ids and not bulk_error:
                # Bulk query succeeded; absent subscriptions simply have no billed
                # spend, so record $0 rather than re-querying each (which is what
                # previously triggered Azure throttling / "partial sync" warnings).
                for sub_id in missing_cost_ids:
                    cost_results[sub_id] = 0.0
            elif missing_cost_ids:
                # Bulk query failed - fall back to per-subscription queries.
                cost_failures.append((f"bulk:{tkey}", bulk_error))
                missing_items = [s for s in subscriptions if s["subscriptionId"] in missing_cost_ids]
                with ThreadPoolExecutor(max_workers=COST_QUERY_MAX_WORKERS) as executor:
                    futures = {executor.submit(fetch_subscription_cost, s["subscriptionId"], ttoken): s["subscriptionId"] for s in missing_items}
                    for future in as_completed(futures):
                        sub_id = futures[future]
                        try:
                            ok, cost, error = future.result()
                        except Exception as exc:
                            ok, cost, error = False, 0.0, str(exc)
                        if ok:
                            cost_results[sub_id] = cost
                        else:
                            cost_failures.append((sub_id, error or "Cost query failed"))

        billing_period = _billing_period_start()
        snapshot_date = _today()
        fetched_at = _utc_now()
        for sub_id, cost in cost_results.items():
            cost_stmt = insert(SubscriptionCostHistory).values(
                subscription_id=sub_id,
                cost_usd=round(cost, 4),
                currency="USD",
                billing_period=billing_period,
                snapshot_date=snapshot_date,
                fetched_at=fetched_at,
            )
            db.execute(
                cost_stmt.on_conflict_do_update(
                    constraint="uq_subscription_cost_history_subscription_snapshot",
                    set_={"cost_usd": cost_stmt.excluded.cost_usd, "currency": "USD", "billing_period": billing_period, "fetched_at": fetched_at},
                )
            )

        graph_token = get_graph_token()
        for sku in fetch_license_skus(graph_token):
            license_stmt = insert(LicenseSnapshot).values(
                sku_id=sku["sku_id"],
                sku_name=sku["sku_name"],
                total_units=sku["total"],
                consumed_units=sku["consumed"],
                unused_units=sku["unused"],
                snapshot_date=snapshot_date,
                fetched_at=fetched_at,
            )
            db.execute(
                license_stmt.on_conflict_do_update(
                    constraint="uq_license_snapshot_sku_snapshot",
                    set_={
                        "sku_name": license_stmt.excluded.sku_name,
                        "total_units": license_stmt.excluded.total_units,
                        "consumed_units": license_stmt.excluded.consumed_units,
                        "unused_units": license_stmt.excluded.unused_units,
                        "fetched_at": fetched_at,
                    },
                )
            )

        sync_log.status = "completed"
        sync_log.completed_at = _utc_now()
        sync_log.subscriptions_fetched = len(subscriptions)
        sync_log.new_subscriptions = new_count
        if cost_failures:
            preview = "; ".join(f"{sub_id}: {error}" for sub_id, error in cost_failures[:10])
            suffix = "" if len(cost_failures) <= 10 else f"; +{len(cost_failures) - 10} more"
            sync_log.error_message = f"Cost query failed for {len(cost_failures)} subscription(s). Preserved previous cost snapshots. {preview}{suffix}"[:2000]
        db.commit()

        # Analytics facts are best-effort: a missing/broken cost_fact table must
        # never roll back the committed cost snapshot above.
        try:
            for sub_id, cost in cost_results.items():
                upsert_cost_fact(
                    db,
                    scope_type="subscription",
                    scope_id=sub_id,
                    subscription_id=sub_id,
                    dimension="total",
                    dimension_value="total",
                    cost_usd=cost,
                    billing_period=billing_period,
                    snapshot_date=snapshot_date,
                    fetched_at=fetched_at,
                )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Cost-fact write failed during cost sync - cost snapshot preserved; "
                "run 'alembic upgrade head' if the cost_fact table is missing."
            )

        db.refresh(sync_log)
        return sync_log
    except Exception as exc:
        sync_log.status = "failed"
        sync_log.completed_at = _utc_now()
        sync_log.error_message = str(exc)[:2000]
        db.commit()
        raise
    finally:
        _SYNC_LOCK.release()


def get_cost_trend(subscription_id: str, months: int, db: Session) -> list[dict[str, Any]]:
    rows = (
        db.query(SubscriptionCostHistory.billing_period, func.max(SubscriptionCostHistory.cost_usd))
        .filter(SubscriptionCostHistory.subscription_id == subscription_id)
        .group_by(SubscriptionCostHistory.billing_period)
        .order_by(SubscriptionCostHistory.billing_period.desc())
        .limit(months)
        .all()
    )
    return [
        {"billing_period": period.isoformat(), "cost_usd": round(_as_float(cost), 2)}
        for period, cost in reversed(rows)
    ]


def _trend_projection(trend: list[dict[str, Any]], current_cost: float) -> dict[str, Any]:
    """Shared month-to-date run-rate projection used by both the per-subscription
    and the org-wide trend. ``trend`` is the ascending list of monthly snapshots
    (``billing_period``/``cost_usd``); ``current_cost`` is the live month-to-date
    total for the same scope."""
    current_period = _billing_period_start().isoformat()
    previous_rows = [item for item in trend if item["billing_period"] != current_period]
    previous_cost = previous_rows[-1]["cost_usd"] if previous_rows else None
    today = _today()
    elapsed_days = max(today.day, 1)
    days_in_month = monthrange(today.year, today.month)[1]
    projected_month_end = round((current_cost / elapsed_days) * days_in_month, 2) if current_cost else 0.0
    change_amount = round(current_cost - previous_cost, 2) if previous_cost is not None else None
    change_percent = round((change_amount / previous_cost) * 100, 1) if previous_cost and change_amount is not None else None
    projected_delta = round(projected_month_end - previous_cost, 2) if previous_cost is not None else None
    warnings: list[str] = []
    if len(trend) < 2:
        warnings.append("Trend confidence is limited until more monthly snapshots accumulate.")
    if previous_cost is None:
        warnings.append("Previous billing period is not available for comparison.")
    if projected_month_end > 0 and previous_cost and projected_month_end > previous_cost * 1.25:
        warnings.append("Current run rate is more than 25% above the previous available period.")

    confidence = "medium" if previous_cost is not None and len(trend) >= 2 else "low"
    return {
        "current_cost": round(current_cost, 2),
        "previous_cost": previous_cost,
        "change_amount": change_amount,
        "change_percent": change_percent,
        "projected_month_end": projected_month_end,
        "projected_delta": projected_delta,
        "projection_method": "month_to_date_run_rate",
        "confidence": confidence,
        "warnings": warnings,
    }


def get_trend_insights(subscription_id: str, current_cost: float, db: Session) -> dict[str, Any]:
    return _trend_projection(get_cost_trend(subscription_id, 6, db), current_cost)


def get_org_cost_trend(months: int, db: Session) -> list[dict[str, Any]]:
    """Org-wide monthly spend history.

    Each subscription can have several snapshots per billing period, so we first
    collapse to one row per (subscription, period) using the period max - the
    same convention as ``get_cost_trend`` - then sum across subscriptions for the
    org total per period. Reads only from the stored history table, so this never
    calls Azure."""
    sub_period_max = (
        db.query(
            SubscriptionCostHistory.subscription_id.label("subscription_id"),
            SubscriptionCostHistory.billing_period.label("billing_period"),
            func.max(SubscriptionCostHistory.cost_usd).label("cost_usd"),
        )
        .group_by(SubscriptionCostHistory.subscription_id, SubscriptionCostHistory.billing_period)
        .subquery()
    )
    rows = (
        db.query(sub_period_max.c.billing_period, func.sum(sub_period_max.c.cost_usd))
        .group_by(sub_period_max.c.billing_period)
        .order_by(sub_period_max.c.billing_period.desc())
        .limit(months)
        .all()
    )
    return [
        {"billing_period": period.isoformat(), "cost_usd": round(_as_float(cost), 2)}
        for period, cost in reversed(rows)
    ]


def get_org_trend_insights(current_cost: float, db: Session) -> dict[str, Any]:
    return _trend_projection(get_org_cost_trend(6, db), current_cost)


def _history_rows_from_monthly(monthly: list[dict[str, Any]], current_period: date) -> list[dict[str, Any]]:
    """Convert a Cost Management monthly rollup ([{"billing_period": "YYYY-MM",
    "cost_usd": ...}]) into history rows for *completed* months only.

    The current (partial) billing month and any future entry are skipped - the
    live sync owns the current month. Each completed month gets ``snapshot_date``
    set to its month-end, which is stable and never collides with the live daily
    snapshots (which use today's date), so the backfill is idempotent."""
    rows: list[dict[str, Any]] = []
    for item in monthly or []:
        parts = str(item.get("billing_period") or "").split("-")
        if len(parts) < 2:
            continue
        try:
            year, month = int(parts[0]), int(parts[1])
            period = date(year, month, 1)
        except ValueError:
            continue
        if period >= current_period:
            continue
        last_day = monthrange(year, month)[1]
        rows.append(
            {
                "billing_period": period,
                "snapshot_date": date(year, month, last_day),
                "cost_usd": round(_as_float(item.get("cost_usd")), 4),
            }
        )
    return rows


def backfill_cost_history(db: Session, months: int = 13) -> dict[str, Any]:
    """One-time historical backfill of monthly spend per subscription from Azure
    Cost Management (~13 months retention) into ``subscription_cost_history``.

    For each active subscription we pull the monthly rollup and upsert one row per
    *completed* month, leaving the current partial month to the live sync.
    Idempotent (re-running updates existing rows) and throttle-aware (a
    rate-limited subscription is skipped and reported, not fatal). Commits per
    subscription so partial progress survives a later throttle."""
    token = get_azure_mgmt_token()
    registries = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.is_active.is_(True)).all()
    current_period = _billing_period_start()
    fetched_at = _utc_now()

    subscriptions_processed = 0
    rows_written = 0
    throttled: list[str] = []
    failed: list[tuple[str, str]] = []

    for registry in registries:
        sub_id = registry.subscription_id
        try:
            series = fetch_subscription_cost_timeseries(sub_id, token, monthly_months=months)
        except CostManagementThrottled:
            throttled.append(sub_id)
            continue
        except Exception as exc:  # noqa: BLE001 - one bad subscription must not abort the run
            failed.append((sub_id, str(exc)))
            continue

        currency = series.get("currency", "USD")
        for row in _history_rows_from_monthly(series.get("monthly", []), current_period):
            stmt = insert(SubscriptionCostHistory).values(
                subscription_id=sub_id,
                cost_usd=row["cost_usd"],
                currency=currency,
                billing_period=row["billing_period"],
                snapshot_date=row["snapshot_date"],
                fetched_at=fetched_at,
            )
            db.execute(
                stmt.on_conflict_do_update(
                    constraint="uq_subscription_cost_history_subscription_snapshot",
                    set_={
                        "cost_usd": stmt.excluded.cost_usd,
                        "currency": stmt.excluded.currency,
                        "billing_period": row["billing_period"],
                        "fetched_at": fetched_at,
                    },
                )
            )
            rows_written += 1
        subscriptions_processed += 1
        db.commit()

    logger.info(
        "Cost-history backfill complete: %s subscriptions, %s rows, %s throttled, %s failed",
        subscriptions_processed,
        rows_written,
        len(throttled),
        len(failed),
    )
    return {
        "subscriptions_processed": subscriptions_processed,
        "rows_written": rows_written,
        "throttled": throttled,
        "failed": failed,
        "months_requested": months,
    }


def _latest_cost_rows(db: Session) -> dict[str, SubscriptionCostHistory]:
    latest_dates = (
        db.query(SubscriptionCostHistory.subscription_id, func.max(SubscriptionCostHistory.snapshot_date).label("snapshot_date"))
        .group_by(SubscriptionCostHistory.subscription_id)
        .subquery()
    )
    rows = (
        db.query(SubscriptionCostHistory)
        .join(
            latest_dates,
            (SubscriptionCostHistory.subscription_id == latest_dates.c.subscription_id)
            & (SubscriptionCostHistory.snapshot_date == latest_dates.c.snapshot_date),
        )
        .all()
    )
    return {row.subscription_id: row for row in rows}


def get_org_overview_from_db(db: Session, tenant_key: str | None = None) -> dict[str, Any]:
    registry_query = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.is_active.is_(True))
    if tenant_key:
        registry_query = registry_query.filter(SubscriptionRegistry.tenant_key == tenant_key)
    registries = registry_query.all()
    latest_costs = _latest_cost_rows(db)
    subscriptions: list[dict[str, Any]] = []
    group_totals: dict[str, dict[str, Any]] = {}
    env_totals: dict[str, dict[str, Any]] = {}
    last_synced: datetime | None = None

    for registry in registries:
        cost_row = latest_costs.get(registry.subscription_id)
        cost = _as_float(cost_row.cost_usd if cost_row else 0)
        fetched_at = cost_row.fetched_at if cost_row else None
        disabled_days = None
        if registry.state == "Disabled" and registry.disabled_since_at:
            disabled_days = max((_utc_now().date() - registry.disabled_since_at.date()).days, 0)
        if fetched_at and (last_synced is None or fetched_at > last_synced):
            last_synced = fetched_at
        waste = is_waste_signal(registry.name, registry.state, cost, registry.environment)
        item = {
            "subscription_id": registry.subscription_id,
            "tenant_key": registry.tenant_key,
            "name": registry.name,
            "state": registry.state,
            "product_group": registry.product_group,
            "environment": registry.environment,
            "is_tagged": registry.is_tagged,
            "is_active": registry.is_active,
            "first_seen_at": registry.first_seen_at.isoformat() if registry.first_seen_at else None,
            "last_seen_at": registry.last_seen_at.isoformat() if registry.last_seen_at else None,
            "state_changed_at": registry.state_changed_at.isoformat() if registry.state_changed_at else None,
            "disabled_since_at": registry.disabled_since_at.isoformat() if registry.disabled_since_at else None,
            "disabled_days": disabled_days,
            "cost_snapshot_at": fetched_at.isoformat() if fetched_at else None,
            "cost_usd": round(cost, 2),
            "currency": cost_row.currency if cost_row else "USD",
            "is_waste_signal": waste,
            "waste_reason": waste_reason(registry.name, registry.state, cost, registry.environment) if waste else None,
            "potential_savings": round(_as_float(registry.potential_savings_usd), 2) if registry.potential_savings_usd is not None else None,
            "waste_resource_count": registry.waste_resource_count,
            "enrollment_account_name": registry.enrollment_account_name,
        }
        subscriptions.append(item)
        group = group_totals.setdefault(registry.product_group, {"group": registry.product_group, "total_cost": 0.0, "sub_count": 0})
        group["total_cost"] += cost
        group["sub_count"] += 1
        env = env_totals.setdefault(registry.environment, {"env": registry.environment, "total_cost": 0.0, "sub_count": 0})
        env["total_cost"] += cost
        env["sub_count"] += 1

    subscriptions.sort(key=lambda item: item["cost_usd"], reverse=True)
    total_cost = round(sum(item["cost_usd"] for item in subscriptions), 2)
    by_product_group = sorted(
        (
            {
                "group": item["group"],
                "total_cost": round(item["total_cost"], 2),
                "sub_count": item["sub_count"],
            }
            for item in group_totals.values()
        ),
        key=lambda item: item["total_cost"],
        reverse=True,
    )
    by_environment = sorted(
        ({"env": item["env"], "total_cost": round(item["total_cost"], 2), "sub_count": item["sub_count"]} for item in env_totals.values()),
        key=lambda item: item["total_cost"],
        reverse=True,
    )
    return {
        "total_cost_usd": total_cost,
        "enabled_count": sum(1 for item in subscriptions if item["state"] == "Enabled"),
        "disabled_count": sum(1 for item in subscriptions if item["state"] == "Disabled"),
        "untagged_count": sum(1 for item in subscriptions if not item["is_tagged"]),
        "subscriptions": subscriptions,
        "by_product_group": by_product_group,
        "by_environment": by_environment,
        "waste_signals": [item for item in subscriptions if item["is_waste_signal"]],
        "last_synced": last_synced.isoformat() if last_synced else None,
        "currency": "USD",
        "potential_savings_usd": round(
            sum(_as_float(item["potential_savings"]) for item in subscriptions if item["potential_savings"] is not None), 2
        ),
        "analyzed_subscription_count": sum(1 for item in subscriptions if item["potential_savings"] is not None),
    }


def get_org_overview_live(token: str, from_date: date, to_date: date, db: Session) -> dict[str, Any]:
    subscriptions_raw = fetch_all_subscriptions(token)
    cost_results, bulk_error = fetch_subscription_costs_bulk(token, from_date, to_date)
    if bulk_error:
        raise RuntimeError(f"Azure Cost Management range query failed: {bulk_error}")

    tags = {tag.subscription_id: tag for tag in db.query(SubscriptionTag).all()}
    existing = {row.subscription_id: row for row in db.query(SubscriptionRegistry).all()}
    subscriptions: list[dict[str, Any]] = []
    group_totals: dict[str, dict[str, Any]] = {}
    env_totals: dict[str, dict[str, Any]] = {}

    for item in subscriptions_raw:
        sub_id = item["subscriptionId"]
        tag = tags.get(sub_id)
        existing_row = existing.get(sub_id)
        product_group, environment = (tag.product_group, tag.environment) if tag else auto_classify(item["name"])
        cost = _as_float(cost_results.get(sub_id, 0))
        disabled_days = None
        if item["state"] == "Disabled" and existing_row and existing_row.disabled_since_at:
            disabled_days = max((_utc_now().date() - existing_row.disabled_since_at.date()).days, 0)
        waste = is_waste_signal(item["name"], item["state"], cost, environment)
        subscription = {
            "subscription_id": sub_id,
            "name": item["name"],
            "state": item["state"],
            "product_group": product_group,
            "environment": environment,
            "is_tagged": bool(tag),
            "is_active": True,
            "first_seen_at": existing_row.first_seen_at.isoformat() if existing_row and existing_row.first_seen_at else None,
            "last_seen_at": existing_row.last_seen_at.isoformat() if existing_row and existing_row.last_seen_at else None,
            "state_changed_at": existing_row.state_changed_at.isoformat() if existing_row and existing_row.state_changed_at else None,
            "disabled_since_at": existing_row.disabled_since_at.isoformat() if existing_row and existing_row.disabled_since_at else None,
            "disabled_days": disabled_days,
            "cost_snapshot_at": None,
            "cost_usd": round(cost, 2),
            "currency": "USD",
            "is_waste_signal": waste,
            "waste_reason": waste_reason(item["name"], item["state"], cost, environment) if waste else None,
            "potential_savings": round(_as_float(existing_row.potential_savings_usd), 2) if existing_row and existing_row.potential_savings_usd is not None else None,
            "waste_resource_count": existing_row.waste_resource_count if existing_row else None,
            "enrollment_account_name": existing_row.enrollment_account_name if existing_row else None,
        }
        subscriptions.append(subscription)
        group = group_totals.setdefault(product_group, {"group": product_group, "total_cost": 0.0, "sub_count": 0})
        group["total_cost"] += cost
        group["sub_count"] += 1
        env = env_totals.setdefault(environment, {"env": environment, "total_cost": 0.0, "sub_count": 0})
        env["total_cost"] += cost
        env["sub_count"] += 1

    subscriptions.sort(key=lambda entry: entry["cost_usd"], reverse=True)
    by_product_group = sorted(
        (
            {
                "group": item["group"],
                "total_cost": round(item["total_cost"], 2),
                "sub_count": item["sub_count"],
            }
            for item in group_totals.values()
        ),
        key=lambda entry: entry["total_cost"],
        reverse=True,
    )
    by_environment = sorted(
        ({"env": item["env"], "total_cost": round(item["total_cost"], 2), "sub_count": item["sub_count"]} for item in env_totals.values()),
        key=lambda entry: entry["total_cost"],
        reverse=True,
    )
    return {
        "total_cost_usd": round(sum(item["cost_usd"] for item in subscriptions), 2),
        "enabled_count": sum(1 for item in subscriptions if item["state"] == "Enabled"),
        "disabled_count": sum(1 for item in subscriptions if item["state"] == "Disabled"),
        "untagged_count": sum(1 for item in subscriptions if not item["is_tagged"]),
        "subscriptions": subscriptions,
        "by_product_group": by_product_group,
        "by_environment": by_environment,
        "waste_signals": [item for item in subscriptions if item["is_waste_signal"]],
        "last_synced": None,
        "currency": "USD",
        "potential_savings_usd": round(
            sum(_as_float(item["potential_savings"]) for item in subscriptions if item["potential_savings"] is not None), 2
        ),
        "analyzed_subscription_count": sum(1 for item in subscriptions if item["potential_savings"] is not None),
    }


# Azure GPU VM families are the N-series: NC (CUDA/compute), ND (deep learning),
# NV (visualization), NG (cloud gaming). NP is FPGA (not GPU) and is excluded.
_GPU_VM_SIZE_RE = re.compile(r"standard_n[cdvg]", re.IGNORECASE)


def _is_gpu_vm_size(vm_size: str | None) -> bool:
    return bool(vm_size and _GPU_VM_SIZE_RE.search(vm_size))


def _gpu_idle_assessment(power_state: str | None, cpu_avg: float | None, waste_signal: str | None) -> tuple[bool, str | None]:
    """Decide whether a GPU VM looks wasteful, with a human reason.

    The expensive failure modes for GPUs: left allocated while stopped (still
    billed), or running near-idle (paying for an H100 doing nothing).
    """
    state = (power_state or "").lower()
    if "dealloc" in state:
        return False, "Deallocated — not billed for GPU compute"
    if "stop" in state:
        return True, "Stopped but still allocated — may still bill"
    if cpu_avg is not None and cpu_avg < 5:
        return True, f"Running but ~idle (avg CPU {cpu_avg:.0f}%)"
    if waste_signal:
        return True, "Flagged as waste"
    return False, None


def get_gpu_inventory(db: Session) -> dict[str, Any]:
    """Org-wide inventory of GPU (N-series) VMs across every subscription.

    Reuses already-synced resource data (no live Azure calls). Answers
    "which GPU is running, under which subscription, and where (region)",
    and flags idle/stopped GPUs as the top waste signal.
    """
    names = {r.subscription_id: r.name for r in db.query(SubscriptionRegistry).all()}
    # resource_type is persisted raw from Azure (mixed case, e.g.
    # "Microsoft.Compute/virtualMachines"), so match case-insensitively.
    vms = (
        db.query(AzureResource)
        .filter(func.lower(AzureResource.resource_type) == "microsoft.compute/virtualmachines")
        .all()
    )

    items: list[dict[str, Any]] = []
    for vm in vms:
        props = vm.properties or {}
        vm_size = props.get("vm_size")
        if not _is_gpu_vm_size(vm_size):
            continue
        cost = round(_as_float(vm.cost_mtd), 2)
        cpu_avg = _as_float(vm.cpu_avg_30d) if vm.cpu_avg_30d is not None else None
        state = (vm.power_state or "").lower()
        is_running = "running" in state or "starting" in state
        is_idle, idle_reason = _gpu_idle_assessment(vm.power_state, cpu_avg, vm.waste_signal)
        items.append(
            {
                "resource_id": vm.id,
                "name": vm.name,
                "subscription_id": vm.subscription_id,
                "subscription_name": names.get(vm.subscription_id) or vm.subscription_id,
                "location": vm.location,
                "vm_size": vm_size,
                "power_state": vm.power_state,
                "is_running": is_running,
                "is_idle": is_idle,
                "idle_reason": idle_reason,
                "cost_mtd": cost,
                "cpu_avg_30d": round(cpu_avg, 1) if cpu_avg is not None else None,
                "days_idle": vm.days_idle,
            }
        )

    items.sort(key=lambda x: x["cost_mtd"], reverse=True)

    by_region: dict[str, float] = {}
    by_sub: dict[str, float] = {}
    for item in items:
        region = item["location"] or "unknown"
        sub = item["subscription_name"]
        by_region[region] = round(by_region.get(region, 0.0) + item["cost_mtd"], 2)
        by_sub[sub] = round(by_sub.get(sub, 0.0) + item["cost_mtd"], 2)

    idle_items = [item for item in items if item["is_idle"]]
    return {
        "items": items,
        "total_cost_usd": round(sum(item["cost_mtd"] for item in items), 2),
        "gpu_vm_count": len(items),
        "running_count": sum(1 for item in items if item["is_running"]),
        "idle_count": len(idle_items),
        "idle_cost_usd": round(sum(item["cost_mtd"] for item in idle_items), 2),
        "subscription_count": len({item["subscription_id"] for item in items}),
        "by_region": sorted(
            ({"region": region, "cost_usd": cost} for region, cost in by_region.items()),
            key=lambda entry: entry["cost_usd"],
            reverse=True,
        ),
        "by_subscription": sorted(
            ({"subscription": sub, "cost_usd": cost} for sub, cost in by_sub.items()),
            key=lambda entry: entry["cost_usd"],
            reverse=True,
        ),
        "currency": "USD",
    }


# GPU shows up in cost meters as the accelerator (H100/A100/...) or the N-series
# SKU (NC../ND../NV..). Word boundaries are NOT used because meter names pack the
# accelerator inline, e.g. "NC80adisH100v5".
_GPU_METER_RE = re.compile(r"(h100|h200|a100|v100|mi300|n[cdvg]\d)", re.IGNORECASE)


def _is_gpu_meter(meter: str | None) -> bool:
    return bool(meter and _GPU_METER_RE.search(meter))


def fetch_org_gpu_meter_spend(token: str) -> dict[str, Any] | None:
    """True org-wide GPU spend from cost **meters** (one org-scope Cost Management
    call, SubscriptionId x Meter).

    Uses ``ActualCost`` to stay consistent with the org Overview total and the
    portal export (mixing in ``AmortizedCost`` over-counts at MG scope). Unlike
    the per-VM inventory, meter spend also captures GPU that isn't a discrete VM
    in our resource table: reservations / savings plans, AKS GPU node pools and
    Azure ML compute.

    Returns ``None`` when no org scope is configured. Raises
    ``CostManagementThrottled`` on 429 so the caller can serve cache; any other
    failure returns ``None`` (best-effort).
    """
    scope = _default_cost_management_scope()
    if not scope:
        return None
    url = f"{MANAGEMENT_BASE}/{scope}/providers/Microsoft.CostManagement/query?api-version=2023-03-01"
    body = _multi_dimension_cost_query_body(["SubscriptionId", "Meter"], cost_type="ActualCost")
    try:
        payload = _cost_post(url, token, body).get("properties", {})
    except CostManagementThrottled:
        raise
    except Exception as exc:  # noqa: BLE001 - best-effort reconciliation
        logger.info("Org GPU meter spend unavailable for scope %s: %s", scope, exc)
        return None

    columns = [str(column.get("name") or "") for column in payload.get("columns", [])]
    by_sub: dict[str, float] = {}
    by_meter: dict[str, float] = {}
    total = 0.0
    for row in payload.get("rows", []):
        mapped = dict(zip(columns, row))
        meter = str(mapped.get("Meter") or mapped.get("MeterName") or "")
        if not _is_gpu_meter(meter):
            continue
        cost = _as_float(mapped.get("Cost"))
        sub_id = str(mapped.get("SubscriptionId") or "").lower()
        by_sub[sub_id] = by_sub.get(sub_id, 0.0) + cost
        by_meter[meter] = by_meter.get(meter, 0.0) + cost
        total += cost
    return {
        "by_subscription": by_sub,
        "by_meter": [
            {"meter": name, "cost_usd": round(cost, 2)}
            for name, cost in sorted(by_meter.items(), key=lambda kv: kv[1], reverse=True)
        ],
        "total": round(total, 2),
    }
