from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud
from app.config import settings
from app.database import SessionLocal, get_db
from app.models import (
    AzureResource,
    CostSyncLog,
    ResourceAttribution,
    ResourceGroup,
    ResourceInsight,
    SubscriptionCostHistory,
    SubscriptionRegistry,
    SubscriptionTag,
)
from app.services.azure_cost_service import (
    CostManagementThrottled,
    backfill_cost_history,
    fetch_saas_purchases,
    fetch_subscription_cost_timeseries,
    fetch_subscription_service_breakdown,
    get_azure_mgmt_token,
    fetch_org_gpu_meter_spend,
    get_cost_trend,
    get_gpu_inventory,
    get_org_cost_trend,
    get_org_overview_from_db,
    get_org_overview_live,
    get_org_trend_insights,
    get_subscription_service_costs,
    get_trend_insights,
    run_cost_sync,
)
from app.services import loganalytics_service
from app.services.cost_anomaly_service import detect_and_alert as detect_cost_anomaly
from app.services.topology_sync import refresh_single_resource, run_topology_sync


router = APIRouter(prefix="/api/cost", tags=["cost"])
API_KEY_HEADER = APIKeyHeader(name="X-IAM-Secret", auto_error=False)


class SubscriptionTagPayload(BaseModel):
    product_group: str
    environment: str
    owner_email: str | None = None
    notes: str | None = None


def verify_cost_secret(key: str | None = Security(API_KEY_HEADER)) -> str:
    if key != settings.iam_skill_secret:
        raise HTTPException(status_code=403, detail="Unauthorized: invalid IAM secret")
    return key


def _resolve_tenant_key(tenant: str | None) -> str | None:
    """Validate an optional ?tenant= filter against configured tenant keys.

    None / "all" means no filter (every tenant). An unknown key falls back to
    the primary tenant so a stale UI selection can never leak another tenant's
    data or error out.
    """
    if not tenant or tenant == "all":
        return None
    valid = {str(t["key"]) for t in settings.cost_tenants}
    if tenant in valid:
        return tenant
    return settings.azure_primary_tenant_key


def _run_sync_background(triggered_by: str) -> None:
    db = SessionLocal()
    try:
        run_cost_sync(db, triggered_by=triggered_by)
    finally:
        db.close()


def _run_backfill_background(months: int) -> None:
    db = SessionLocal()
    try:
        backfill_cost_history(db, months=months)
    finally:
        db.close()


def _cache_age_minutes(last_synced: str | None) -> float | None:
    if not last_synced:
        return None
    try:
        synced_at = datetime.fromisoformat(last_synced)
    except ValueError:
        return None
    return max((datetime.utcnow() - synced_at.replace(tzinfo=None)).total_seconds() / 60, 0)


def _month_start(value: date) -> date:
    return date(value.year, value.month, 1)


def _previous_month_range(today: date) -> tuple[date, date]:
    first_this_month = _month_start(today)
    last_previous_month = first_this_month - timedelta(days=1)
    return _month_start(last_previous_month), last_previous_month


def _months_back_start(today: date, months: int) -> date:
    """First day of the calendar month ``months`` before the current month."""
    year, month = today.year, today.month - months
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1)


def _parse_date(value: str | None, field_name: str) -> date:
    if not value:
        raise HTTPException(status_code=422, detail=f"{field_name} is required for custom range")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be YYYY-MM-DD") from exc


def _resolve_cost_range(range_value: str, from_date: str | None, to_date: str | None) -> dict[str, Any]:
    today = datetime.utcnow().date()
    normalized = (range_value or "billing_month_to_date").strip().lower()
    # "billing" = aligned to Azure billing/invoice boundaries (whole calendar months).
    # "usage"   = ad-hoc rolling/custom usage windows, not tied to an invoice period.
    category = "billing"
    if normalized == "billing_month_to_date":
        start, end, label = _month_start(today), today, "Billing month to date"
    elif normalized == "last_full_month":
        start, end = _previous_month_range(today)
        label = "Last full month"
    elif normalized in ("last_3_full_months", "last_3_months"):
        # Calendar-accurate: first day of 3 months ago -> last day of last full month.
        normalized = "last_3_full_months"
        start = _months_back_start(today, 3)
        end = _previous_month_range(today)[1]
        label = "Last 3 full months"
    elif normalized == "last_30_days":
        start, end, label = today - timedelta(days=29), today, "Last 30 days"
        category = "usage"
    elif normalized == "custom":
        start, end, label = _parse_date(from_date, "from_date"), _parse_date(to_date, "to_date"), ""
        category = "usage"
    else:
        raise HTTPException(status_code=422, detail="range must be billing_month_to_date, last_full_month, last_3_full_months, last_30_days, or custom")

    if start > end:
        raise HTTPException(status_code=422, detail="from_date must be before or equal to to_date")
    if end > today:
        raise HTTPException(status_code=422, detail="to_date cannot be in the future")
    if (end - start).days > 397:
        raise HTTPException(status_code=422, detail="Cost range cannot exceed 13 months")

    return {
        "range": normalized,
        "start": start,
        "end": end,
        "label": label or f"{start.strftime('%b %d')} - {end.strftime('%b %d')}",
        "is_custom_range": normalized != "billing_month_to_date",
        "category": category,
    }


def _attach_range_metadata(overview: dict[str, Any], resolved_range: dict[str, Any], data_source: str) -> dict[str, Any]:
    return {
        **overview,
        "range_label": resolved_range["label"],
        "range_start": resolved_range["start"].isoformat(),
        "range_end": resolved_range["end"].isoformat(),
        "range_category": resolved_range.get("category", "billing"),
        "data_source": data_source,
        "is_custom_range": resolved_range["is_custom_range"],
    }


# Any range other than billing-month-to-date is served by a *live*, org-wide
# Cost Management pull (the cached DB snapshot only covers the current billing
# month). Without a cache, every "Last 30 days"/"Last 3 months"/custom-range
# page load re-hammers Azure and is throttle-prone. A short per-worker TTL cache
# keyed by (range, start, end) keeps reloads cheap, and a throttle/error falls
# back to the last good snapshot instead of 500-ing.
_RANGE_OVERVIEW_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_RANGE_OVERVIEW_CACHE_LOCK = threading.Lock()


def _range_overview_cache_key(resolved_range: dict[str, Any]) -> str:
    return f"{resolved_range['range']}:{resolved_range['start'].isoformat()}:{resolved_range['end'].isoformat()}"


def _range_overview_cache_get(key: str, ignore_ttl: bool = False) -> dict[str, Any] | None:
    ttl_seconds = max(float(settings.cost_history_ttl_hours), 0.0) * 3600.0
    with _RANGE_OVERVIEW_CACHE_LOCK:
        entry = _RANGE_OVERVIEW_CACHE.get(key)
        if not entry:
            return None
        stored_at, payload = entry
        if ignore_ttl or (time.monotonic() - stored_at) <= ttl_seconds:
            return payload
        return None


def _range_overview_cache_set(key: str, payload: dict[str, Any]) -> None:
    with _RANGE_OVERVIEW_CACHE_LOCK:
        _RANGE_OVERVIEW_CACHE[key] = (time.monotonic(), payload)


def _custom_range_overview(resolved_range: dict[str, Any], force: bool, db: Session) -> tuple[dict[str, Any], str]:
    """Serve a non-default range overview: cache-first, then a live Azure pull,
    then a throttle-safe fall back to the last good snapshot. Returns
    (overview, data_source) where data_source is cache | azure_live | cache_stale."""
    key = _range_overview_cache_key(resolved_range)
    if not force:
        cached = _range_overview_cache_get(key)
        if cached is not None:
            return cached, "cache"
    try:
        overview = get_org_overview_live(get_azure_mgmt_token(), resolved_range["start"], resolved_range["end"], db)
        _range_overview_cache_set(key, overview)
        return overview, "azure_live"
    except (CostManagementThrottled, RuntimeError) as exc:
        stale = _range_overview_cache_get(key, ignore_ttl=True)
        if stale is not None:
            return stale, "cache_stale"
        raise HTTPException(
            status_code=503,
            detail="Azure Cost Management is rate-limited or unavailable for this date range right now. Please retry in a moment.",
        ) from exc


@router.get("/overview", dependencies=[Depends(verify_cost_secret)])
def cost_overview(
    background_tasks: BackgroundTasks,
    force: bool = Query(default=False),
    range_value: str = Query(default="billing_month_to_date", alias="range"),
    from_date: str | None = Query(default=None),
    to_date: str | None = Query(default=None),
    tenant: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tenant_key = _resolve_tenant_key(tenant)
    resolved_range = _resolve_cost_range(range_value, from_date, to_date)
    if resolved_range["is_custom_range"]:
        overview, source = _custom_range_overview(resolved_range, force, db)
        return {
            **_attach_range_metadata(overview, resolved_range, source),
            "cache_age_minutes": None,
            "syncing": False,
            "throttled": source == "cache_stale",
        }

    # Reads are always served from the cached DB snapshot (kept fresh by the
    # scheduled batch job). A page load never calls Azure. Only an explicit
    # force-refresh triggers a live sync, and that runs in the background so the
    # request returns immediately while the UI polls /sync/status.
    overview = get_org_overview_from_db(db, tenant_key=tenant_key)
    cache_age = _cache_age_minutes(overview.get("last_synced"))

    now = datetime.utcnow()
    sync_running = (
        db.query(CostSyncLog)
        .filter(CostSyncLog.status == "running", CostSyncLog.started_at >= now - timedelta(minutes=30))
        .first()
        is not None
    )
    syncing = sync_running

    if force and not sync_running:
        debounce = max(settings.cost_force_refresh_debounce_minutes, 0)
        recently_synced = False
        if debounce > 0:
            recently_synced = (
                db.query(CostSyncLog)
                .filter(
                    CostSyncLog.status == "completed",
                    CostSyncLog.completed_at.isnot(None),
                    CostSyncLog.completed_at >= now - timedelta(minutes=debounce),
                )
                .first()
                is not None
            )
        if not recently_synced:
            background_tasks.add_task(_run_sync_background, "manual")
            syncing = True

    return {**_attach_range_metadata(overview, resolved_range, "cache"), "cache_age_minutes": cache_age, "syncing": syncing}


@router.get("/tenants", dependencies=[Depends(verify_cost_secret)])
def cost_tenants(db: Session = Depends(get_db)) -> dict[str, Any]:
    """List configured Azure tenants for the cost UI switcher.

    Returns each configured tenant (primary first) with how many active
    subscriptions it currently has data for. A tenant with zero subscriptions
    (e.g. the dev tenant before its first sync) is still listed so the user can
    see it's configured but not yet populated."""
    configured = settings.cost_tenants
    counts = dict(
        db.query(SubscriptionRegistry.tenant_key, func.count(SubscriptionRegistry.subscription_id))
        .filter(SubscriptionRegistry.is_active.is_(True))
        .group_by(SubscriptionRegistry.tenant_key)
        .all()
    )
    primary_key = settings.azure_primary_tenant_key
    tenants = [
        {
            "key": str(t["key"]),
            "label": str(t["label"]),
            "is_primary": str(t["key"]) == primary_key,
            "subscription_count": int(counts.get(str(t["key"]), 0)),
        }
        for t in configured
    ]
    return {"tenants": tenants, "multi_tenant": len(tenants) > 1, "primary_key": primary_key}


@router.get("/trend", dependencies=[Depends(verify_cost_secret)])
def org_cost_trend(
    months: int = Query(default=6, ge=2, le=24),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Org-wide spend trend + month-end projection.

    Served entirely from the stored monthly history (no Azure call), so it's
    cheap and throttle-free. The current month-to-date total comes from the same
    cached DB snapshot the Overview header uses, keeping the numbers consistent."""
    overview = get_org_overview_from_db(db)
    current_cost = float(overview.get("total_cost_usd") or 0)
    return {
        "trend": get_org_cost_trend(months, db),
        "insights": get_org_trend_insights(current_cost, db),
        "currency": overview.get("currency", "USD"),
    }


# Org-wide GPU meter spend is a single live Cost Management call, so cache it
# briefly (per worker) and fall back to the last good value on a throttle.
_GPU_METER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_GPU_METER_CACHE_LOCK = threading.Lock()
_GPU_METER_CACHE_KEY = "org"


def _gpu_meter_cache_get() -> dict[str, Any] | None:
    ttl_seconds = max(float(settings.cost_history_ttl_hours), 0.0) * 3600.0
    with _GPU_METER_CACHE_LOCK:
        entry = _GPU_METER_CACHE.get(_GPU_METER_CACHE_KEY)
        if not entry:
            return None
        ts, payload = entry
        if time.monotonic() - ts > ttl_seconds:
            return None
        return payload


def _gpu_meter_cache_set(payload: dict[str, Any]) -> None:
    with _GPU_METER_CACHE_LOCK:
        _GPU_METER_CACHE[_GPU_METER_CACHE_KEY] = (time.monotonic(), payload)


def _gpu_meter_spend(force: bool) -> dict[str, Any] | None:
    """Cached, throttle-safe org GPU meter spend. Returns None when no org scope
    is configured; serves stale cache on a 429."""
    if not force:
        cached = _gpu_meter_cache_get()
        if cached is not None:
            return cached
    try:
        token = get_azure_mgmt_token()
        result = fetch_org_gpu_meter_spend(token)
    except CostManagementThrottled:
        return _gpu_meter_cache_get()
    except Exception:  # noqa: BLE001 - reconciliation is best-effort
        return _gpu_meter_cache_get()
    if result is not None:
        _gpu_meter_cache_set(result)
    return result


@router.get("/gpu-inventory", dependencies=[Depends(verify_cost_secret)])
def gpu_inventory(force: bool = Query(default=False), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Org-wide GPU view with two reconciled figures:

    * **Per-VM inventory** (from synced resources): which GPU VM, under which
      subscription, in which region, running/idle, and cost.
    * **True GPU meter spend** (one live Cost Management call): captures GPU that
      isn't a discrete VM - reservations, AKS node pools, Azure ML compute - so
      the manager sees the real org GPU bill, with the gap explained.
    """
    inventory = get_gpu_inventory(db)
    meter = _gpu_meter_spend(force)

    inventory_cost = float(inventory.get("total_cost_usd") or 0.0)
    if meter is not None:
        names = {
            reg.subscription_id: reg.name for reg in db.query(SubscriptionRegistry).all()
        }
        by_sub = sorted(
            (
                {
                    "subscription": names.get(sub_id, sub_id),
                    "cost_usd": round(cost, 2),
                }
                for sub_id, cost in meter["by_subscription"].items()
            ),
            key=lambda entry: entry["cost_usd"],
            reverse=True,
        )
        true_total = float(meter.get("total") or 0.0)
        inventory["meter_spend"] = {
            "available": True,
            "true_total_usd": round(true_total, 2),
            "inventory_total_usd": round(inventory_cost, 2),
            "unattributed_usd": round(max(true_total - inventory_cost, 0.0), 2),
            "by_subscription": by_sub,
            "by_meter": meter.get("by_meter", []),
        }
    else:
        inventory["meter_spend"] = {"available": False}
    return inventory


@router.post("/backfill-history", dependencies=[Depends(verify_cost_secret)])
def backfill_history(
    background_tasks: BackgroundTasks,
    months: int = Query(default=13, ge=2, le=13),
) -> dict[str, Any]:
    """Kick off a one-time historical backfill of monthly spend (up to Azure's
    ~13-month retention) into our DB. Runs in the background through the global
    rate gate so the request returns immediately; the org trend + forecasting
    then have real history to work with. Idempotent and safe to re-run."""
    background_tasks.add_task(_run_backfill_background, months)
    return {
        "status": "accepted",
        "detail": f"Backfilling up to {months} months of cost history in the background. "
        "Re-open the overview in a few minutes to see the trend populate.",
    }


@router.post("/anomaly-check", dependencies=[Depends(verify_cost_secret)])
def cost_anomaly_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Run org spend-anomaly detection on demand (bypasses the once-per-period
    dedup) so the Teams alert path can be validated without waiting for a sync.
    Fires a Teams alert + audit entry only when the current jump clears the
    configured thresholds."""
    result = detect_cost_anomaly(db, triggered_by="manual", force=True)
    if result is None:
        return {
            "detected": False,
            "detail": "No spend anomaly above the configured thresholds "
            f"(+{settings.cost_anomaly_change_pct:.0f}% and "
            f"${settings.cost_anomaly_min_amount:,.0f}), or no baseline month yet.",
        }
    return {"detected": True, **result}


@router.get("/subscriptions", dependencies=[Depends(verify_cost_secret)])
def cost_subscriptions(
    product_group: str | None = None,
    environment: str | None = None,
    state: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    subscriptions = get_org_overview_from_db(db)["subscriptions"]
    if product_group:
        subscriptions = [item for item in subscriptions if item["product_group"] == product_group]
    if environment:
        subscriptions = [item for item in subscriptions if item["environment"] == environment]
    if state:
        subscriptions = [item for item in subscriptions if item["state"] == state]
    return {"subscriptions": subscriptions, "total": len(subscriptions)}


@router.get("/subscriptions/{subscription_id}", dependencies=[Depends(verify_cost_secret)])
def cost_subscription_detail(
    subscription_id: str,
    range_value: str = Query(default="billing_month_to_date", alias="range"),
    from_date: str | None = Query(default=None),
    to_date: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved_range = _resolve_cost_range(range_value, from_date, to_date)
    if resolved_range["is_custom_range"]:
        overview, range_source = _custom_range_overview(resolved_range, False, db)
    else:
        overview, range_source = get_org_overview_from_db(db), "cache"
    subscription = next((item for item in overview["subscriptions"] if item["subscription_id"] == subscription_id), None)
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    tag = db.query(SubscriptionTag).filter(SubscriptionTag.subscription_id == subscription_id).first()
    latest_log = db.query(CostSyncLog).order_by(CostSyncLog.started_at.desc()).first()
    service_breakdown = fetch_subscription_service_breakdown(
        subscription_id,
        get_azure_mgmt_token(),
        resolved_range["start"] if resolved_range["is_custom_range"] else None,
        resolved_range["end"] if resolved_range["is_custom_range"] else None,
    )

    # Marketplace / SaaS purchases (e.g. a pay-as-you-go Compass API subscription).
    # Fail-soft, and best-effort cost attach from the synced resource inventory.
    saas_purchases = fetch_saas_purchases(subscription_id, get_azure_mgmt_token())
    if saas_purchases:
        saas_cost_rows = (
            db.query(AzureResource.id, AzureResource.cost_mtd)
            .filter(
                AzureResource.subscription_id == subscription_id,
                func.lower(AzureResource.resource_type) == "microsoft.saas/resources",
            )
            .all()
        )
        cost_by_id = {rid.lower(): float(cost) for rid, cost in saas_cost_rows if cost is not None}
        for purchase in saas_purchases:
            purchase["cost_mtd"] = cost_by_id.get(str(purchase.get("id") or "").lower())

    return {
        "subscription": {
            **subscription,
            "owner_email": tag.owner_email if tag else None,
            "notes": tag.notes if tag else None,
            "tagged_by": tag.tagged_by if tag else None,
            "tagged_at": tag.tagged_at.isoformat() if tag and tag.tagged_at else None,
        },
        "trend": get_cost_trend(subscription_id, 6, db),
        "trend_insights": get_trend_insights(subscription_id, float(subscription.get("cost_usd") or 0), db),
        "service_breakdown": service_breakdown,
        "saas_purchases": saas_purchases,
        "sync_warning": latest_log.error_message if latest_log and latest_log.error_message else None,
        "range_label": resolved_range["label"],
        "range_start": resolved_range["start"].isoformat(),
        "range_end": resolved_range["end"].isoformat(),
        "range_category": resolved_range.get("category", "billing"),
        "data_source": range_source,
        "is_custom_range": resolved_range["is_custom_range"],
    }


# On-demand billing-history timelines are heavier (two Cost Management calls) and
# fired only when a subscription is selected in the Disabled Subscriptions view.
# A small in-process TTL cache keeps reselecting a sub from re-hitting Azure.
# (Per-worker cache; acceptable for a read-only convenience view.)
_BILLING_HISTORY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_BILLING_HISTORY_CACHE_LOCK = threading.Lock()


def _billing_history_cache_get(subscription_id: str, ignore_ttl: bool = False) -> dict[str, Any] | None:
    ttl_seconds = max(float(settings.cost_history_ttl_hours), 0.0) * 3600.0
    with _BILLING_HISTORY_CACHE_LOCK:
        entry = _BILLING_HISTORY_CACHE.get(subscription_id)
        if not entry:
            return None
        stored_at, payload = entry
        if ignore_ttl or (time.monotonic() - stored_at) <= ttl_seconds:
            return payload
        return None


def _billing_history_cache_set(subscription_id: str, payload: dict[str, Any]) -> None:
    with _BILLING_HISTORY_CACHE_LOCK:
        _BILLING_HISTORY_CACHE[subscription_id] = (time.monotonic(), payload)


@router.get("/subscriptions/{subscription_id}/billing-history", dependencies=[Depends(verify_cost_secret)])
def cost_subscription_billing_history(
    subscription_id: str,
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    registry = (
        db.query(SubscriptionRegistry)
        .filter(SubscriptionRegistry.subscription_id == subscription_id)
        .first()
    )
    if registry is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    cached = None if refresh else _billing_history_cache_get(subscription_id)
    throttled = False
    if cached is not None:
        series = cached
        data_source = "cache"
    else:
        try:
            series = fetch_subscription_cost_timeseries(subscription_id, get_azure_mgmt_token())
            _billing_history_cache_set(subscription_id, series)
            data_source = "azure_live"
        except CostManagementThrottled:
            stale = _billing_history_cache_get(subscription_id, ignore_ttl=True)
            if stale is None:
                raise HTTPException(
                    status_code=503,
                    detail="Azure Cost Management throttled this request. Try again shortly.",
                )
            series = stale
            data_source = "cache_stale"
            throttled = True
        except Exception as exc:  # noqa: BLE001 - surface as a clean gateway error
            raise HTTPException(status_code=502, detail=f"Billing history query failed: {exc}") from exc

    return {
        "subscription_id": subscription_id,
        "name": registry.name,
        "state": registry.state,
        "disabled_since_at": registry.disabled_since_at.isoformat() if registry.disabled_since_at else None,
        "data_source": data_source,
        "throttled": throttled,
        "fetched_at": datetime.utcnow().isoformat(),
        **series,
    }


# Service-level cost breakdown for one subscription. Fired on demand when the
# user expands "view service breakdown" in the report, so a small per-worker TTL
# cache keeps re-expanding from re-hitting Cost Management.
_SERVICE_BREAKDOWN_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SERVICE_BREAKDOWN_CACHE_LOCK = threading.Lock()


def _service_breakdown_cache_get(subscription_id: str, ignore_ttl: bool = False) -> dict[str, Any] | None:
    ttl_seconds = max(float(settings.cost_history_ttl_hours), 0.0) * 3600.0
    with _SERVICE_BREAKDOWN_CACHE_LOCK:
        entry = _SERVICE_BREAKDOWN_CACHE.get(subscription_id)
        if not entry:
            return None
        stored_at, payload = entry
        if ignore_ttl or (time.monotonic() - stored_at) <= ttl_seconds:
            return payload
        return None


def _service_breakdown_cache_set(subscription_id: str, payload: dict[str, Any]) -> None:
    with _SERVICE_BREAKDOWN_CACHE_LOCK:
        _SERVICE_BREAKDOWN_CACHE[subscription_id] = (time.monotonic(), payload)


@router.get("/subscriptions/{subscription_id}/service-breakdown", dependencies=[Depends(verify_cost_secret)])
def cost_subscription_service_breakdown(
    subscription_id: str,
    refresh: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Subscription spend grouped by Azure service, on the same ActualCost /
    billing-month basis as the headline total. Lets the UI explain how much of
    the bill is subscription-level spend (Defender, reservations, networking,
    Marketplace, support) that never maps to an individual resource."""
    registry = (
        db.query(SubscriptionRegistry)
        .filter(SubscriptionRegistry.subscription_id == subscription_id)
        .first()
    )
    if registry is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    cached = None if refresh else _service_breakdown_cache_get(subscription_id)
    throttled = False
    if cached is not None:
        data = cached
        data_source = "cache"
    else:
        try:
            data = get_subscription_service_costs(subscription_id, get_azure_mgmt_token())
            _service_breakdown_cache_set(subscription_id, data)
            data_source = "azure_live"
        except CostManagementThrottled:
            stale = _service_breakdown_cache_get(subscription_id, ignore_ttl=True)
            if stale is None:
                raise HTTPException(
                    status_code=503,
                    detail="Azure Cost Management throttled this request. Try again shortly.",
                )
            data = stale
            data_source = "cache_stale"
            throttled = True
        except Exception as exc:  # noqa: BLE001 - surface as a clean gateway error
            raise HTTPException(status_code=502, detail=f"Service breakdown query failed: {exc}") from exc

    # Reconciliation context: how much of the bill our per-resource query mapped.
    resource_mapped = (
        db.query(func.coalesce(func.sum(AzureResource.cost_mtd), 0.0))
        .filter(AzureResource.subscription_id == subscription_id)
        .scalar()
    )
    resource_mapped_usd = round(float(resource_mapped or 0.0), 2)
    headline_usd = _latest_subscription_cost(subscription_id, db)

    return {
        "subscription_id": subscription_id,
        "name": registry.name,
        "headline_cost_usd": headline_usd,
        "resource_mapped_usd": resource_mapped_usd,
        "data_source": data_source,
        "throttled": throttled,
        "fetched_at": datetime.utcnow().isoformat(),
        **data,
    }


@router.put("/subscriptions/{subscription_id}/tag", dependencies=[Depends(verify_cost_secret)])
def update_subscription_tag(subscription_id: str, payload: SubscriptionTagPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    registry = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.subscription_id == subscription_id).first()
    if registry is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    tag = db.query(SubscriptionTag).filter(SubscriptionTag.subscription_id == subscription_id).first()
    if tag is None:
        tag = SubscriptionTag(subscription_id=subscription_id)
        db.add(tag)
    tag.product_group = payload.product_group.strip()
    tag.environment = payload.environment.strip()
    tag.owner_email = payload.owner_email.strip() if payload.owner_email else None
    tag.notes = payload.notes.strip() if payload.notes else None
    tag.tagged_by = settings.default_operator_email
    tag.tagged_at = datetime.utcnow()

    registry.product_group = tag.product_group
    registry.environment = tag.environment
    registry.is_tagged = True
    registry.last_seen_at = datetime.utcnow()
    db.commit()

    crud.create_audit_log(
        db,
        {
            "actor_email": tag.tagged_by or "system",
            "actor_name": tag.tagged_by or "System",
            "action": "cost_subscription_tagged",
            "source": "cost_optimization",
            "resource": subscription_id,
            "details": (
                f"Tagged subscription '{registry.name or subscription_id}' as "
                f"{tag.product_group} / {tag.environment}"
                + (f", owner {tag.owner_email}" if tag.owner_email else "")
            ),
            "status": "success",
        },
    )

    overview = get_org_overview_from_db(db)
    updated = next((item for item in overview["subscriptions"] if item["subscription_id"] == subscription_id), None)
    return {"subscription": updated}


@router.get("/sync/status", dependencies=[Depends(verify_cost_secret)])
def cost_sync_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    log = db.query(CostSyncLog).order_by(CostSyncLog.started_at.desc()).first()
    if log is None:
        return {"status": "never_run", "last_synced": None, "subscriptions_fetched": 0, "new_subscriptions": 0, "error_message": None}
    return {
        "id": log.id,
        "status": log.status,
        "started_at": log.started_at.isoformat() if log.started_at else None,
        "completed_at": log.completed_at.isoformat() if log.completed_at else None,
        "last_synced": log.completed_at.isoformat() if log.completed_at else None,
        "subscriptions_fetched": log.subscriptions_fetched,
        "new_subscriptions": log.new_subscriptions,
        "error_message": log.error_message,
        "triggered_by": log.triggered_by,
    }


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _iso_or_none(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _days_since(value: datetime | None) -> int | None:
    if value is None:
        return None
    reference = value.replace(tzinfo=None) if value.tzinfo else value
    return max((datetime.utcnow() - reference).days, 0)


def _latest_subscription_cost(subscription_id: str, db: Session) -> float | None:
    row = (
        db.query(SubscriptionCostHistory)
        .filter(SubscriptionCostHistory.subscription_id == subscription_id)
        .order_by(SubscriptionCostHistory.snapshot_date.desc(), SubscriptionCostHistory.fetched_at.desc())
        .first()
    )
    return _float_or_none(row.cost_usd) if row else None


def _serialize_attribution(items: list[ResourceAttribution]) -> list[dict[str, Any]]:
    return [
        {
            "user_upn": item.user_upn,
            "user_name": item.user_name,
            "attribution_type": item.attribution_type,
            "role": item.role,
            "last_action_at": _iso_or_none(item.last_action_at),
        }
        for item in items
    ]


def _serialize_insight(item: ResourceInsight | None) -> dict[str, Any] | None:
    if item is None:
        return None
    return {
        "insight_text": item.insight_text,
        "action": item.action,
        "confidence": _float_or_none(item.confidence),
    }


WASTE_LABELS: dict[str, str] = {
    "idle_running_vm": "Running but idle VMs (forgotten)",
    "orphaned_disk": "Orphaned disks",
    "stopped_but_paying": "Stopped VMs (still billing)",
    "deallocated_vm": "Long-deallocated VMs",
    "unattached_ip": "Unattached public IPs",
    "old_snapshot": "Old snapshots",
    "idle_resource": "Idle resources",
}


def _serialize_resource(resource: AzureResource, db: Session) -> dict[str, Any]:
    attribution = db.query(ResourceAttribution).filter(ResourceAttribution.resource_id == resource.id).all()
    insight = (
        db.query(ResourceInsight)
        .filter(ResourceInsight.resource_id == resource.id)
        .order_by(ResourceInsight.generated_at.desc())
        .first()
    )
    # Split the CPU trend out of properties so `properties` stays scalar (for the
    # Configuration rows) and the chart consumes a dedicated `cpu` object.
    props = dict(resource.properties or {})
    cpu_series = props.pop("cpu_series", None)
    cpu_avg_prop = props.pop("cpu_avg", None)
    cpu_max_prop = props.pop("cpu_max", None)
    cpu_idle_days = props.pop("cpu_idle_days", None)
    cpu_avg = _float_or_none(resource.cpu_avg_30d)
    if cpu_avg is None and cpu_avg_prop is not None:
        cpu_avg = _float_or_none(cpu_avg_prop)
    cpu = None
    if cpu_series or cpu_avg is not None:
        cpu = {
            "avg": cpu_avg,
            "max": _float_or_none(cpu_max_prop),
            "idle_days": cpu_idle_days,
            "series": cpu_series or [],
        }
    return {
        "id": resource.id,
        "name": resource.name,
        "resource_type": resource.resource_type,
        "sku": resource.sku,
        "location": resource.location,
        "tags": resource.tags or {},
        "properties": props,
        "cpu": cpu,
        "cost_mtd": _float_or_none(resource.cost_mtd),
        "power_state": resource.power_state,
        "cpu_avg_30d": _float_or_none(resource.cpu_avg_30d),
        "days_idle": resource.days_idle,
        "waste_signal": resource.waste_signal,
        "waste_severity": resource.waste_severity,
        "monthly_saving": _float_or_none(resource.monthly_saving),
        "last_active_at": _iso_or_none(resource.last_active_at),
        "created_at": _iso_or_none(resource.created_at),
        "days_running": _days_since(resource.created_at),
        "attribution": _serialize_attribution(attribution),
        "insight": _serialize_insight(insight),
    }


@router.get("/subscriptions/{subscription_id}/topology", dependencies=[Depends(verify_cost_secret)])
def subscription_topology(subscription_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    subscription = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.subscription_id == subscription_id).first()
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")

    resource_groups = db.query(ResourceGroup).filter(ResourceGroup.subscription_id == subscription_id).order_by(ResourceGroup.name.asc()).all()
    if not resource_groups:
        raise HTTPException(status_code=404, detail=f"Topology not yet synced. Call POST /api/cost/subscriptions/{subscription_id}/sync-topology")

    groups_payload: list[dict[str, Any]] = []
    last_synced_values: list[datetime] = []
    for group in resource_groups:
        if group.refreshed_at:
            last_synced_values.append(group.refreshed_at)
        resources = db.query(AzureResource).filter(AzureResource.resource_group_id == group.id).order_by(AzureResource.name.asc()).all()
        for resource in resources:
            if resource.refreshed_at:
                last_synced_values.append(resource.refreshed_at)
        groups_payload.append(
            {
                "id": group.id,
                "name": group.name,
                "location": group.location,
                "cost_mtd": _float_or_none(group.cost_mtd),
                "resources": [_serialize_resource(resource, db) for resource in resources],
            }
        )

    last_synced = max(last_synced_values).isoformat() if last_synced_values else None

    # Aggregate the per-resource waste flags into a manager-facing summary:
    # one bucket per waste category with its count and projected monthly saving.
    waste_buckets: dict[str, dict[str, Any]] = {}
    flagged_count = 0
    potential_savings = 0.0
    for group in groups_payload:
        for resource in group["resources"]:
            signal = resource.get("waste_signal")
            if not signal:
                continue
            flagged_count += 1
            saving = float(resource.get("monthly_saving") or 0)
            potential_savings += saving
            bucket = waste_buckets.setdefault(
                signal,
                {"signal": signal, "label": WASTE_LABELS.get(signal, signal), "count": 0, "monthly_saving": 0.0},
            )
            bucket["count"] += 1
            bucket["monthly_saving"] += saving

    waste_summary = sorted(waste_buckets.values(), key=lambda item: item["monthly_saving"], reverse=True)
    for bucket in waste_summary:
        bucket["monthly_saving"] = round(bucket["monthly_saving"], 2)
    empty_resource_groups = [group["name"] for group in groups_payload if not group["resources"]]

    return {
        "subscription_id": subscription.subscription_id,
        "subscription_name": subscription.name,
        "cost_mtd": _latest_subscription_cost(subscription_id, db),
        "cost_forecast_eom": _float_or_none(subscription.cost_forecast_eom),
        "forecast_method": subscription.forecast_method,
        "resource_groups": groups_payload,
        "last_synced": last_synced,
        # Written only at the FINAL commit (after enrichment + waste analysis), so
        # the UI can wait for the *complete* sync rather than releasing the lock at
        # the early cost-only commit.
        "analyzed_at": subscription.waste_analyzed_at.isoformat() if subscription.waste_analyzed_at else None,
        "cost_fetch_status": subscription.cost_fetch_status or "ok",
        "cost_fetched_at": subscription.cost_fetched_at.isoformat() if subscription.cost_fetched_at else None,
        "potential_savings": round(potential_savings, 2),
        "waste_resource_count": flagged_count,
        "waste_summary": waste_summary,
        "empty_resource_groups": empty_resource_groups,
    }


@router.post("/subscriptions/{subscription_id}/sync-topology", status_code=202, dependencies=[Depends(verify_cost_secret)])
def trigger_topology_sync(
    subscription_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    subscription = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.subscription_id == subscription_id).first()
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    # A manual "Sync Now" should bypass the cost cache TTL and force a fresh
    # Cost Management pull (the global rate gate still protects us from 429s).
    background_tasks.add_task(run_topology_sync, subscription_id, True)
    return {
        "status": "accepted",
        "subscription_id": subscription_id,
        "message": "Topology sync started in background",
    }


@router.post("/resources/{resource_id:path}/refresh", dependencies=[Depends(verify_cost_secret)])
def refresh_resource(resource_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    decoded_resource_id = unquote(resource_id)
    existing = db.query(AzureResource).filter(AzureResource.id == decoded_resource_id).first()
    if existing is None:
        raise HTTPException(status_code=404, detail="Resource not found. Run a topology sync for its subscription first.")
    subscription_id = existing.subscription_id or ""
    updated = refresh_single_resource(subscription_id, decoded_resource_id)
    if updated is None:
        raise HTTPException(status_code=404, detail="Resource not found.")
    # Re-query with the request session so serialization reads fresh, attached rows.
    resource = db.query(AzureResource).filter(AzureResource.id == decoded_resource_id).first()
    return _serialize_resource(resource, db)


# Org-wide Log Analytics / Sentinel optimization. Workspaces are centrally owned
# (security team) and separately billed, so we aggregate every workspace across
# subscriptions into one view rather than an (almost always empty) per-subscription
# tab. Heavier (live ARM + data-plane calls per workspace-holding subscription),
# so a short per-worker TTL cache keeps reloads cheap.
_ORG_LA_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_ORG_LA_CACHE_LOCK = threading.Lock()
_ORG_LA_CACHE_KEY = "org"


def _org_la_cache_get(ignore_ttl: bool = False) -> dict[str, Any] | None:
    ttl_seconds = max(float(settings.cost_history_ttl_hours), 0.0) * 3600.0
    with _ORG_LA_CACHE_LOCK:
        entry = _ORG_LA_CACHE.get(_ORG_LA_CACHE_KEY)
        if not entry:
            return None
        stored_at, payload = entry
        if ignore_ttl or (time.monotonic() - stored_at) <= ttl_seconds:
            return payload
        return None


def _org_la_cache_set(payload: dict[str, Any]) -> None:
    with _ORG_LA_CACHE_LOCK:
        _ORG_LA_CACHE[_ORG_LA_CACHE_KEY] = (time.monotonic(), payload)


@router.get("/log-analytics", dependencies=[Depends(verify_cost_secret)])
def org_log_analytics(refresh: bool = Query(default=False), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Org-wide Log Analytics / Sentinel optimization.

    Workspaces are centrally owned and separately billed, so this aggregates
    every workspace across all subscriptions - discovered cheaply from synced
    resources, so we never fan ARM calls out org-wide - into a single view with
    retention, pricing-tier and noisy-table savings signals.
    """
    cached = None if refresh else _org_la_cache_get()
    if cached is not None:
        return {**cached, "data_source": "cache"}

    sub_rows = (
        db.query(AzureResource.subscription_id)
        .filter(AzureResource.resource_type.ilike("%operationalinsights/workspaces%"))
        .distinct()
        .all()
    )
    sub_ids = [row[0] for row in sub_rows if row[0]]

    names: dict[str, str] = {}
    if sub_ids:
        names = {
            reg.subscription_id: reg.name
            for reg in db.query(SubscriptionRegistry)
            .filter(SubscriptionRegistry.subscription_id.in_(sub_ids))
            .all()
        }

    workspaces: list[dict[str, Any]] = []
    total_cost = 0.0
    total_saving = 0.0
    ingestion_access = False
    errors: list[str] = []

    for sid in sub_ids:
        try:
            analysis = loganalytics_service.analyze_subscription(sid, db)
        except Exception as exc:  # noqa: BLE001 - one bad subscription must not sink the view
            errors.append(f"{names.get(sid, sid)}: {exc}")
            continue
        if not analysis.get("workspace_count"):
            continue
        ingestion_access = ingestion_access or bool(analysis.get("ingestion_access"))
        total_cost += float(analysis.get("total_monthly_cost") or 0.0)
        total_saving += float(analysis.get("total_potential_saving") or 0.0)
        for ws in analysis.get("workspaces", []):
            ws["subscription_id"] = sid
            ws["subscription_name"] = names.get(sid, sid)
            workspaces.append(ws)

    workspaces.sort(key=lambda w: float(w.get("monthly_cost") or 0.0), reverse=True)

    payload = {
        "workspace_count": len(workspaces),
        "subscription_count": len({w["subscription_id"] for w in workspaces}),
        "ingestion_access": ingestion_access,
        "total_monthly_cost": round(total_cost, 2),
        "total_potential_saving": round(total_saving, 2),
        "workspaces": workspaces,
        "errors": errors,
        "fetched_at": datetime.utcnow().isoformat(),
        "data_source": "azure_live",
    }
    _org_la_cache_set(payload)
    return payload


@router.get("/subscriptions/{subscription_id}/log-analytics", dependencies=[Depends(verify_cost_secret)])
def subscription_log_analytics(subscription_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Log Analytics / Sentinel optimization signals (retention, pricing tier,
    noisy tables) for the workspace(s) in this subscription. Degrades gracefully
    when data-plane access is missing."""
    subscription = (
        db.query(SubscriptionRegistry)
        .filter(SubscriptionRegistry.subscription_id == subscription_id)
        .first()
    )
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    try:
        return loganalytics_service.analyze_subscription(subscription_id, db)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Log Analytics analysis failed: {exc}") from exc


@router.get("/resources/{resource_id:path}/insight", dependencies=[Depends(verify_cost_secret)])
def resource_insight(resource_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    decoded_resource_id = unquote(resource_id)
    insight = (
        db.query(ResourceInsight)
        .filter(ResourceInsight.resource_id == decoded_resource_id)
        .order_by(ResourceInsight.generated_at.desc())
        .first()
    )
    if insight is None:
        return {"detail": "No insight available. Run sync-topology for this subscription first."}
    return {
        "resource_id": decoded_resource_id,
        "insight_text": insight.insight_text,
        "action": insight.action,
        "confidence": _float_or_none(insight.confidence),
        "generated_at": _iso_or_none(insight.generated_at),
    }
