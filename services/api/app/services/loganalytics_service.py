"""Log Analytics / Sentinel cost optimization.

Inspect each Log Analytics workspace's configuration (retention, pricing tier,
daily cap) plus its real ingestion volume and recommend concrete savings:
shorten retention, move PAYG -> commitment tier, cap noisy tables.

Everything degrades gracefully: if the service principal lacks data-plane access
(Log Analytics Reader) we still return the config-based optimization signals and
report ``ingestion_access=False`` so the UI can prompt for the missing role.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from . import azure_cost_service as acs

logger = logging.getLogger(__name__)
settings = get_settings()

LOGANALYTICS_BASE = "https://api.loganalytics.io/v1"
LA_TOKEN_SCOPE = "https://api.loganalytics.io/.default"
WORKSPACES_API_VERSION = "2022-10-01"

_LA_TOKEN: str | None = None
_LA_TOKEN_EXPIRES_AT = None


def get_loganalytics_token() -> str:
    """Client-credentials token for the Log Analytics *data plane*.

    This is a different audience from the ARM management token and requires the
    service principal to hold ``Log Analytics Reader`` on the workspace.
    """
    global _LA_TOKEN, _LA_TOKEN_EXPIRES_AT
    if _LA_TOKEN and acs._token_is_valid(_LA_TOKEN_EXPIRES_AT):
        return _LA_TOKEN
    _LA_TOKEN, _LA_TOKEN_EXPIRES_AT = acs._get_token(LA_TOKEN_SCOPE)
    return _LA_TOKEN


def _parse_commitment_tiers(raw: str) -> list[tuple[int, float]]:
    """Parse ``"100:196,200:368"`` -> ``[(100, 196.0), (200, 368.0)]`` sorted."""
    tiers: list[tuple[int, float]] = []
    for chunk in (raw or "").split(","):
        chunk = chunk.strip()
        if not chunk or ":" not in chunk:
            continue
        cap_str, price_str = chunk.split(":", 1)
        try:
            tiers.append((int(cap_str.strip()), float(price_str.strip())))
        except ValueError:
            continue
    return sorted(tiers, key=lambda t: t[0])


# --------------------------------------------------------------------------- #
# Workspace discovery + config (ARM control plane - only needs Reader)
# --------------------------------------------------------------------------- #
def list_workspaces(subscription_id: str, token: str | None = None) -> list[dict[str, Any]]:
    """Return every Log Analytics workspace in the subscription with the config
    fields that drive optimization (retention, tier, daily cap, customerId)."""
    token = token or acs.get_azure_mgmt_token()
    url = (
        f"{acs.MANAGEMENT_BASE}/subscriptions/{subscription_id}"
        "/providers/Microsoft.OperationalInsights/workspaces"
    )
    try:
        items = acs._management_get_pages(url, token, {"api-version": WORKSPACES_API_VERSION})
    except Exception as exc:  # noqa: BLE001
        logger.warning("Workspace list failed for subscription %s: %s", subscription_id, exc)
        return []

    workspaces: list[dict[str, Any]] = []
    for item in items:
        props = item.get("properties") or {}
        sku = props.get("sku") or {}
        capping = props.get("workspaceCapping") or {}
        workspaces.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "location": item.get("location"),
                "customer_id": props.get("customerId"),
                "retention_days": props.get("retentionInDays"),
                "sku": (sku.get("name") or "").lower(),
                "capacity_reservation_gb": sku.get("capacityReservationLevel"),
                "daily_cap_gb": capping.get("dailyQuotaGb"),
            }
        )
    return workspaces


# --------------------------------------------------------------------------- #
# Data-plane queries (needs Log Analytics Reader)
# --------------------------------------------------------------------------- #
def _query_workspace(customer_id: str, kql: str, token: str, timespan: str | None = None) -> list[dict[str, Any]]:
    """Run a KQL query and return rows as dicts. Raises on HTTP error so the
    caller can distinguish "no access" (403) from "no data" (empty rows)."""
    url = f"{LOGANALYTICS_BASE}/workspaces/{customer_id}/query"
    body: dict[str, Any] = {"query": kql}
    if timespan:
        body["timespan"] = timespan
    with httpx.Client(timeout=acs.REQUEST_TIMEOUT) as client:
        response = client.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=body,
        )
    response.raise_for_status()
    payload = response.json()
    tables = payload.get("tables") or []
    if not tables:
        return []
    table = tables[0]
    columns = [c.get("name") for c in table.get("columns") or []]
    rows = []
    for raw in table.get("rows") or []:
        rows.append(dict(zip(columns, raw)))
    return rows


def fetch_ingestion_by_table(customer_id: str, token: str, days: int = 30) -> list[dict[str, Any]]:
    """Billable GB per data type over the window (cheap - uses the pre-aggregated
    ``Usage`` meta-table). Drives the noisy-table / daily-cap signal."""
    kql = (
        f"Usage | where TimeGenerated > ago({days}d) and IsBillable == true "
        "| summarize GB = sum(Quantity) / 1000 by DataType "
        "| order by GB desc"
    )
    rows = _query_workspace(customer_id, kql, token)
    return [{"data_type": r.get("DataType"), "gb": acs._as_float(r.get("GB"))} for r in rows]


def fetch_total_billable_gb(customer_id: str, token: str, days: int = 30) -> float:
    kql = (
        f"Usage | where TimeGenerated > ago({days}d) and IsBillable == true "
        "| summarize GB = sum(Quantity) / 1000"
    )
    rows = _query_workspace(customer_id, kql, token)
    if not rows:
        return 0.0
    return acs._as_float(rows[0].get("GB"))


# --------------------------------------------------------------------------- #
# Optimization math
# --------------------------------------------------------------------------- #
def _tier_daily_cost(daily_gb: float, capacity_gb: int, price_per_day: float) -> float:
    """Commitment tier: flat price up to capacity, overage billed at the tier's
    effective per-GB rate."""
    effective = price_per_day / capacity_gb if capacity_gb else 0.0
    if daily_gb <= capacity_gb:
        return price_per_day
    return price_per_day + (daily_gb - capacity_gb) * effective


def recommend_pricing_tier(daily_gb: float, current_sku: str, current_capacity_gb: int | None) -> dict[str, Any]:
    """Compare current pricing against PAYG + every commitment tier and return
    the cheapest, with the monthly saving versus the current setup."""
    payg = settings.la_payg_per_gb_usd
    tiers = _parse_commitment_tiers(settings.la_commitment_tiers)

    options: list[dict[str, Any]] = [
        {"name": "payg", "label": "Pay-as-you-go", "capacity_gb": None, "daily_cost": daily_gb * payg}
    ]
    for cap, price in tiers:
        options.append(
            {
                "name": f"{cap}gb",
                "label": f"{cap} GB/day commitment",
                "capacity_gb": cap,
                "daily_cost": _tier_daily_cost(daily_gb, cap, price),
            }
        )

    is_commitment = "capacityreservation" in (current_sku or "")
    if is_commitment and current_capacity_gb:
        match = next((o for o in options if o["capacity_gb"] == current_capacity_gb), None)
        current_daily_cost = match["daily_cost"] if match else daily_gb * payg
        current_label = f"{current_capacity_gb} GB/day commitment"
    else:
        current_daily_cost = daily_gb * payg
        current_label = "Pay-as-you-go"

    best = min(options, key=lambda o: o["daily_cost"])
    monthly_saving = max(0.0, (current_daily_cost - best["daily_cost"]) * 30.0)
    return {
        "current_tier": current_label,
        "current_monthly_cost": round(current_daily_cost * 30.0, 2),
        "recommended_tier": best["label"],
        "recommended_monthly_cost": round(best["daily_cost"] * 30.0, 2),
        "monthly_saving": round(monthly_saving, 2),
        "should_switch": best["label"] != current_label and monthly_saving > 1.0,
        "options": [
            {"label": o["label"], "monthly_cost": round(o["daily_cost"] * 30.0, 2)} for o in options
        ],
    }


def estimate_retention_saving(retention_days: int | None, monthly_gb: float) -> dict[str, Any]:
    """Rough saving from trimming retention back to the flag threshold. Charged
    per GB-month for data kept beyond the included free period."""
    flag_days = settings.la_retention_flag_days
    if not retention_days or retention_days <= flag_days:
        return {"flagged": False, "retention_days": retention_days, "monthly_saving": 0.0}

    free_days = settings.la_free_retention_days
    per_gb_month = settings.la_retention_per_gb_month_usd
    billable_months_current = max(0.0, (retention_days - free_days)) / 30.0
    billable_months_target = max(0.0, (flag_days - free_days)) / 30.0
    saving = monthly_gb * (billable_months_current - billable_months_target) * per_gb_month
    return {
        "flagged": True,
        "retention_days": retention_days,
        "suggested_retention_days": flag_days,
        "monthly_saving": round(max(0.0, saving), 2),
    }


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def _workspace_monthly_cost(db: Session, workspace_id: str) -> float:
    """Month-to-date cost for the workspace from our own cost facts, projected to
    a full month so optimization figures line up with the monthly bill."""
    from ..models import AzureResource  # local import to avoid cycles

    resource = (
        db.query(AzureResource)
        .filter(AzureResource.id.ilike(workspace_id))
        .one_or_none()
    )
    if not resource or resource.cost_mtd is None:
        return 0.0
    mtd = acs._as_float(resource.cost_mtd)
    today = date.today()
    day_of_month = today.day or 1
    import calendar

    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return round(mtd / day_of_month * days_in_month, 2)


def analyze_subscription(subscription_id: str, db: Session) -> dict[str, Any]:
    """Full Log Analytics analysis for one subscription: per-workspace
    optimization signals (retention, pricing tier, noisy tables). Never raises
    on data-plane permission problems - it reports ``ingestion_access=False``
    instead."""
    mgmt_token = acs.get_azure_mgmt_token()
    workspaces = list_workspaces(subscription_id, mgmt_token)

    if not workspaces:
        return {
            "subscription_id": subscription_id,
            "workspace_count": 0,
            "ingestion_access": False,
            "workspaces": [],
            "total_monthly_cost": 0.0,
            "total_potential_saving": 0.0,
        }

    la_token: str | None = None
    ingestion_access = True
    try:
        la_token = get_loganalytics_token()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not obtain Log Analytics data-plane token: %s", exc)
        ingestion_access = False

    results: list[dict[str, Any]] = []
    total_cost = 0.0
    total_saving = 0.0

    for ws in workspaces:
        monthly_cost = _workspace_monthly_cost(db, ws["id"] or "")
        total_cost += monthly_cost

        monthly_gb = 0.0
        by_table: list[dict[str, Any]] = []
        ws_access = ingestion_access and bool(ws.get("customer_id"))

        if ws_access and la_token:
            try:
                monthly_gb = fetch_total_billable_gb(ws["customer_id"], la_token, 30)
                by_table = fetch_ingestion_by_table(ws["customer_id"], la_token, 30)
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status in (401, 403):
                    logger.warning(
                        "No Log Analytics Reader on workspace %s (status %s)", ws["name"], status
                    )
                    ws_access = False
                    ingestion_access = False
                else:
                    logger.warning("Log Analytics query failed for %s: %s", ws["name"], exc)
                    ws_access = False
            except Exception as exc:  # noqa: BLE001
                logger.warning("Log Analytics analysis failed for %s: %s", ws["name"], exc)
                ws_access = False

        daily_gb = monthly_gb / 30.0 if monthly_gb else 0.0
        tier = recommend_pricing_tier(daily_gb, ws["sku"], ws["capacity_reservation_gb"])
        retention = estimate_retention_saving(ws["retention_days"], monthly_gb)

        # Ground the retention estimate in the ACTUAL bill. The steady-state
        # model assumes a full retention window of data has accumulated, which
        # over-counts on newer/ramping workspaces and can imply a saving larger
        # than the whole bill. Retention savings can only come out of the part of
        # the bill that is NOT ingestion/commitment (retention + Sentinel + misc).
        if monthly_cost > 0 and retention["flagged"]:
            residual = max(0.0, monthly_cost - tier["current_monthly_cost"])
            if retention["monthly_saving"] > residual:
                retention["monthly_saving"] = round(residual, 2)
                retention["capped"] = True

        noisy_tables = by_table[:5]
        ws_saving = tier["monthly_saving"] + retention["monthly_saving"]
        # A workspace can never save more than it costs.
        if monthly_cost > 0:
            ws_saving = min(ws_saving, monthly_cost)
        total_saving += ws_saving

        results.append(
            {
                "id": ws["id"],
                "name": ws["name"],
                "location": ws["location"],
                "retention_days": ws["retention_days"],
                "sku": ws["sku"],
                "daily_cap_gb": ws["daily_cap_gb"],
                "monthly_cost": monthly_cost,
                "monthly_gb": round(monthly_gb, 2),
                "ingestion_access": ws_access,
                "pricing": tier,
                "retention": retention,
                "noisy_tables": noisy_tables,
                "potential_saving": round(ws_saving, 2),
            }
        )

    return {
        "subscription_id": subscription_id,
        "workspace_count": len(workspaces),
        "ingestion_access": ingestion_access,
        "total_monthly_cost": round(total_cost, 2),
        "total_potential_saving": round(total_saving, 2),
        "workspaces": results,
    }
