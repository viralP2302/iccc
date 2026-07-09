from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import AzureResource, ResourceAttribution, ResourceGroup, ResourceInsight, SubscriptionRegistry
from app.services.azure_cost_service import (
    CostManagementThrottled,
    fetch_resource_detail,
    get_activity_log_last_caller,
    get_azure_mgmt_token,
    get_mgmt_token_for_tenant,
    get_resource_cost,
    get_resource_costs,
    get_subscription_forecast,
    get_vm_metrics,
    list_managed_disks,
    list_public_ips,
    list_resource_groups,
    list_resources,
    list_snapshots,
    list_vm_details,
    upsert_cost_fact,
)


logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.utcnow()


def _month_start(value: date) -> date:
    return date(value.year, value.month, 1)


def _as_float(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(normalized).replace(tzinfo=None)
        except ValueError:
            return None
    return None


def _days_idle(last_active_at: datetime | None, now: datetime) -> int | None:
    if not last_active_at:
        return None
    return max((now - last_active_at.replace(tzinfo=None)).days, 0)


def _upsert_attribution(
    db: Session,
    resource_id: str,
    attribution_type: str,
    user_upn: str | None = None,
    user_name: str | None = None,
    role: str | None = None,
    last_action_at: datetime | None = None,
    last_action: str | None = None,
) -> ResourceAttribution:
    query = db.query(ResourceAttribution).filter(
        ResourceAttribution.resource_id == resource_id,
        ResourceAttribution.attribution_type == attribution_type,
        ResourceAttribution.user_upn == user_upn,
    )
    item = query.first()
    if item is None:
        item = ResourceAttribution(resource_id=resource_id, attribution_type=attribution_type, user_upn=user_upn)
        db.add(item)
    item.user_name = user_name
    item.role = role
    item.last_action_at = last_action_at
    item.last_action = last_action
    return item


def _project_monthly(cost_mtd: float, today: date) -> float:
    """Project a month-to-date cost to a full-month figure so headline savings
    represent a true monthly number rather than a partial-month amount."""
    if cost_mtd <= 0:
        return 0.0
    day_of_month = max(today.day, 1)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    return round(cost_mtd / day_of_month * days_in_month, 2)


def _days_since(value: Any, now: datetime) -> int | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    return max((now - parsed).days, 0)


def _properties_for(resource_type: str | None, info: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize the type-specific enrichment dict into the subset we persist on
    ``AzureResource.properties`` for display. ``info`` comes from the bulk
    enrichment maps or from ``fetch_resource_detail`` (same keys)."""
    if not info:
        return None
    rt = (resource_type or "").lower()
    if rt == "microsoft.compute/disks":
        return {"disk_state": info.get("disk_state"), "managed_by": info.get("managed_by"), "size_gb": info.get("size_gb")}
    if rt == "microsoft.compute/snapshots":
        return {"time_created": info.get("time_created"), "size_gb": info.get("size_gb")}
    if rt == "microsoft.network/publicipaddresses":
        return {"attached": info.get("attached"), "sku": info.get("sku")}
    if rt == "microsoft.compute/virtualmachines":
        return {
            "vm_size": info.get("vm_size"),
            "os_type": info.get("os_type"),
            "license_type": info.get("license_type"),
            "hybrid_benefit": _hybrid_benefit_status(info.get("os_type"), info.get("license_type")),
            "cpu_avg": info.get("cpu_avg"),
            "cpu_max": info.get("cpu_max"),
            "cpu_idle_days": info.get("cpu_idle_days"),
            "cpu_series": info.get("cpu_series") or [],
        }
    return None


def _hybrid_benefit_status(os_type: str | None, license_type: str | None) -> str:
    """Classify Azure Hybrid Benefit (AHB) usage for a VM:

    * ``enabled``     - Windows VM already running with AHB (licenseType Windows_*).
    * ``not_enabled`` - Windows VM paying full PAYG Windows licensing - a savings
                        opportunity (enable AHB if the org owns Windows Server
                        licenses with Software Assurance).
    * ``byos``        - Linux VM bringing its own RHEL/SLES subscription.
    * ``n/a``         - anything else (e.g. plain Linux), where AHB doesn't apply.
    """
    os_l = (os_type or "").lower()
    lt = (license_type or "").strip()
    if os_l == "windows":
        return "enabled" if lt.lower().startswith("windows_") else "not_enabled"
    if lt.upper() in {"RHEL_BYOS", "SLES_BYOS"}:
        return "byos"
    return "n/a"


def _cpu_idle_days(cpu_series: list[dict[str, Any]] | None, threshold: float) -> int | None:
    """Count how many of the most-recent consecutive days had daily-average CPU
    below ``threshold`` - i.e. "idle for N days". ``cpu_series`` is expected in
    ascending date order (oldest first), as produced by ``get_vm_metrics``."""
    if not cpu_series:
        return None
    count = 0
    for point in reversed(cpu_series):
        cpu = point.get("cpu")
        if cpu is None or _as_float(cpu) >= threshold:
            break
        count += 1
    return count


@dataclass
class WasteContext:
    """Enrichment + thresholds passed to the per-resource waste classifier."""

    today: date
    now: datetime
    disk_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    ip_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    snapshot_map: dict[str, dict[str, Any]] = field(default_factory=dict)
    power_states: dict[str, str] = field(default_factory=dict)


def _classify_waste(resource: AzureResource, ctx: WasteContext) -> None:
    """Apply inventory-first waste rules (no Azure Monitor dependency).

    Sets ``waste_signal``, ``waste_severity`` and a projected monthly
    ``monthly_saving`` on the resource, or clears them when nothing is flagged.
    """
    resource.waste_signal = None
    resource.waste_severity = None
    resource.monthly_saving = None

    resource_type = (resource.resource_type or "").lower()
    rid = (resource.id or "").lower()
    cost_mtd = _as_float(resource.cost_mtd)
    projected = _project_monthly(cost_mtd, ctx.today)
    idle_days = settings.waste_idle_days

    # Orphaned (unattached) managed disk - billed regardless of attachment.
    if settings.waste_detect_orphaned_disks and resource_type == "microsoft.compute/disks":
        info = ctx.disk_map.get(rid)
        if info is not None:
            disk_state = str(info.get("disk_state") or "")
            if disk_state.lower() == "unattached" or not info.get("managed_by"):
                resource.waste_signal = "orphaned_disk"
                resource.waste_severity = "high"
                resource.monthly_saving = projected
                return

    # Stopped or long-deallocated VM.
    if settings.waste_detect_stopped_vms and resource_type == "microsoft.compute/virtualmachines":
        power_state = (ctx.power_states.get(rid) or resource.power_state or "").lower()
        if power_state == "stopped":
            resource.waste_signal = "stopped_but_paying"
            resource.waste_severity = "high"
            resource.monthly_saving = projected
            return
        if power_state == "deallocated" and (resource.days_idle or 0) > idle_days:
            resource.waste_signal = "deallocated_vm"
            resource.waste_severity = "medium"
            resource.monthly_saving = projected
            return

    # "Spun up and forgotten": a VM that is powered on (paying full compute) but
    # is not actually being used. When CPU is available (Monitoring Reader) we
    # trust it; otherwise we fall back to activity-log idleness so the signal
    # still works with only the Reader role.
    if settings.waste_detect_idle_running_vms and resource_type == "microsoft.compute/virtualmachines":
        power_state = (ctx.power_states.get(rid) or resource.power_state or "").lower()
        cpu = resource.cpu_avg_30d
        cpu_value = _as_float(cpu) if cpu is not None else None
        # A VM only emits CPU metrics while it is powered on, so the presence of
        # CPU data is itself proof the VM is running - even when the power-state
        # fetch failed and left it "unknown". (Explicitly stopped/deallocated VMs
        # are already handled and returned above, so we never reach here for them.)
        is_running = power_state == "running" or (power_state in ("", "unknown") and cpu_value is not None)
        if is_running:
            cpu_idle = cpu_value is not None and cpu_value < settings.waste_idle_cpu_percent
            activity_idle = resource.days_idle is not None and resource.days_idle > idle_days
            # CPU is authoritative when present; otherwise use activity idleness.
            if cpu_idle or (cpu_value is None and activity_idle):
                resource.waste_signal = "idle_running_vm"
                resource.waste_severity = "high"
                resource.monthly_saving = projected
                return

    # Unattached public IP (Standard SKU bills even with no association).
    if settings.waste_detect_unattached_ips and resource_type == "microsoft.network/publicipaddresses":
        info = ctx.ip_map.get(rid)
        if info is not None and not info.get("attached"):
            resource.waste_signal = "unattached_ip"
            resource.waste_severity = "medium"
            resource.monthly_saving = projected if projected > 0 else settings.waste_public_ip_monthly_usd
            return

    # Snapshot older than the configured retention window.
    if settings.waste_detect_old_snapshots and resource_type == "microsoft.compute/snapshots":
        info = ctx.snapshot_map.get(rid)
        age = _days_since(info.get("time_created"), ctx.now) if info else None
        if age is not None and age > settings.waste_snapshot_age_days:
            resource.waste_signal = "old_snapshot"
            resource.waste_severity = "medium"
            resource.monthly_saving = projected
            return

    # Generic idle resource: still costing money but unchanged for a long time.
    # VMs are intentionally excluded here - their idleness is decided by the
    # dedicated power-state/CPU rules above, so a busy VM with a stale activity
    # log is never mislabelled as idle.
    if (
        settings.waste_detect_idle_resources
        and resource_type != "microsoft.compute/virtualmachines"
        and cost_mtd > 0
        and resource.days_idle is not None
        and resource.days_idle > idle_days
    ):
        resource.waste_signal = "idle_resource"
        resource.waste_severity = "low"
        resource.monthly_saving = projected
        return


def _insight_for(resource: AzureResource) -> tuple[str, str, float] | None:
    saving = _as_float(resource.monthly_saving)
    days_idle = resource.days_idle or 0

    if resource.waste_signal == "orphaned_disk":
        return (
            f"Unattached managed disk still billing ~${saving:.0f}/mo with no VM attached. "
            "Confirm there is no snapshot dependency, then delete it.",
            "delete",
            0.9,
        )
    if resource.waste_signal == "stopped_but_paying":
        return (
            f"VM is Stopped (not Deallocated) and still incurring ~${saving:.0f}/mo in compute charges. "
            "Deallocate it to stop compute billing.",
            "deallocate",
            0.95,
        )
    if resource.waste_signal == "idle_running_vm":
        cpu = resource.cpu_avg_30d
        if cpu is not None:
            reason = f"is powered on but averaging only {_as_float(cpu):.1f}% CPU"
        else:
            reason = f"is powered on but has had no activity for {days_idle} days"
        return (
            f"VM {reason} while still billing ~${saving:.0f}/mo. "
            "It was likely spun up and forgotten - resize, deallocate, or delete it.",
            "deallocate",
            0.7 if cpu is None else 0.85,
        )
    if resource.waste_signal == "deallocated_vm":
        return (
            f"VM has been deallocated for over {days_idle} days; its disks still cost ~${saving:.0f}/mo. "
            "Confirm it is no longer needed, then delete the VM and its disks.",
            "delete",
            0.8,
        )
    if resource.waste_signal == "unattached_ip":
        return (
            f"Public IP is not associated with any resource and still costs ~${saving:.0f}/mo. "
            "Delete it (or associate it) to stop the charge.",
            "delete",
            0.85,
        )
    if resource.waste_signal == "old_snapshot":
        return (
            f"Snapshot is older than {settings.waste_snapshot_age_days} days and costs ~${saving:.0f}/mo. "
            "Delete it if the restore point is no longer required.",
            "delete",
            0.75,
        )
    if resource.waste_signal == "idle_resource":
        return (
            f"Resource has had no change activity for {days_idle} days but still costs ~${saving:.0f}/mo. "
            "Review whether it is still needed.",
            "review",
            0.6,
        )
    return None


def _upsert_insight(db: Session, resource: AzureResource, now: datetime) -> None:
    insight = _insight_for(resource)
    if insight is None:
        return
    text, action, confidence = insight
    existing = (
        db.query(ResourceInsight)
        .filter(ResourceInsight.resource_id == resource.id, ResourceInsight.action == action)
        .order_by(ResourceInsight.generated_at.desc())
        .first()
    )
    if existing is None:
        existing = ResourceInsight(resource_id=resource.id)
        db.add(existing)
    existing.insight_text = text
    existing.action = action
    existing.confidence = confidence
    existing.generated_at = now


def run_topology_sync(subscription_id: str, force_cost: bool = False) -> None:
    db = SessionLocal()
    now = _utc_now()
    try:
        subscription = db.query(SubscriptionRegistry).filter(SubscriptionRegistry.subscription_id == subscription_id).first()
        if subscription is None:
            logger.warning("Topology sync skipped because subscription %s was not found", subscription_id)
            return

        groups = list_resource_groups(subscription_id)
        logger.info("Topology %s: phase1 - %d resource groups", subscription_id, len(groups))
        if not groups:
            logger.warning("No resource groups returned for %s - SP may lack Reader role on this subscription. Skipping resource sync.", subscription_id)

        # Phase 1: upsert every resource group and flush so the rows physically
        # exist before we insert resources that reference them. The models link
        # via a scalar FK column (not an ORM relationship), so SQLAlchemy will
        # not otherwise order the parent inserts before the children, which
        # caused a ForeignKeyViolation that rolled back the entire sync.
        for group in groups:
            group_id = group["id"]
            resource_group = db.query(ResourceGroup).filter(ResourceGroup.id == group_id).first()
            if resource_group is None:
                resource_group = ResourceGroup(id=group_id)
                db.add(resource_group)
            resource_group.subscription_id = subscription_id
            resource_group.name = group["name"]
            resource_group.location = group.get("location")
            resource_group.refreshed_at = now
        db.flush()

        # Phase 2: upsert the resources inside each (now-persisted) group.
        for group in groups:
            group_id = group["id"]
            for item in list_resources(subscription_id, group["name"]):
                resource_id = item["id"]
                resource = db.query(AzureResource).filter(AzureResource.id == resource_id).first()
                if resource is None:
                    resource = AzureResource(id=resource_id)
                    db.add(resource)
                resource.resource_group_id = group_id
                resource.subscription_id = subscription_id
                resource.tenant_key = subscription.tenant_key or settings.azure_primary_tenant_key
                resource.name = item["name"]
                resource.resource_type = item.get("type")
                resource.sku = item.get("sku")
                resource.location = item.get("location")
                resource.tags = item.get("tags") or {}
                resource.last_active_at = _parse_datetime(item.get("changed_time")) or resource.last_active_at
                resource.created_at = _parse_datetime(item.get("created_time")) or resource.created_at
                resource.days_idle = _days_idle(resource.last_active_at, now)
                resource.refreshed_at = now

        resources = db.query(AzureResource).filter(AzureResource.subscription_id == subscription_id).all()
        logger.info("Topology %s: phase2 - %d resources upserted", subscription_id, len(resources))

        today = now.date()
        # Cost cache (TTL): Cost Management has a tiny per-tenant rate budget, so
        # we don't re-query on every sync. If the last fetch succeeded and is
        # still fresh, reuse it. A throttle/stale status always forces a refetch.
        ttl_hours = float(settings.cost_cache_ttl_hours)
        cost_age = (now - subscription.cost_fetched_at) if subscription.cost_fetched_at else None
        costs_fresh = (
            not force_cost
            and subscription.cost_fetch_status == "ok"
            and cost_age is not None
            and cost_age < timedelta(hours=ttl_hours)
        )
        if costs_fresh:
            logger.info(
                "Topology %s: reusing cached resource costs (%.0f min old, TTL %.1fh)",
                subscription_id,
                cost_age.total_seconds() / 60.0,
                ttl_hours,
            )
        else:
            try:
                costs = get_resource_costs(subscription_id)
                logger.info("Topology %s: cost query returned %d priced rows", subscription_id, len(costs))
                if costs:
                    # The Cost Management query succeeded and is authoritative: any
                    # resource not present in the result genuinely has ~$0 this month.
                    cost_by_resource = {str(item.get("resource_id") or "").lower(): _as_float(item.get("cost_usd")) for item in costs}
                    for resource in resources:
                        resource.cost_mtd = cost_by_resource.get(resource.id.lower(), 0.0)
                    subscription.cost_fetch_status = "ok"
                    subscription.cost_fetched_at = now
                else:
                    # Empty result (genuinely-empty subscription or a non-throttle
                    # failure). Never overwrite previously-captured costs with zeros.
                    logger.warning(
                        "Resource cost query returned no rows for %s; preserving existing cost_mtd values",
                        subscription_id,
                    )
                    if subscription.cost_fetch_status != "ok":
                        subscription.cost_fetch_status = "stale"
            except CostManagementThrottled:
                # Transient 429 outlasted the retry budget. Keep the last-good
                # costs and flag the staleness so the UI shows "as of <time>"
                # instead of a misleading $0. cost_fetched_at is left untouched.
                logger.warning(
                    "Topology %s: cost query throttled (429); preserving existing cost_mtd and flagging stale",
                    subscription_id,
                )
                subscription.cost_fetch_status = "throttled"

        for resource_group in db.query(ResourceGroup).filter(ResourceGroup.subscription_id == subscription_id).all():
            resource_group.cost_mtd = (
                db.query(func.coalesce(func.sum(AzureResource.cost_mtd), 0))
                .filter(AzureResource.resource_group_id == resource_group.id)
                .scalar()
            )
            resource_group.refreshed_at = now

        forecast = get_subscription_forecast(subscription_id)
        subscription.cost_forecast_eom = forecast.get("forecast_eom_usd")
        subscription.forecast_method = forecast.get("method")

        # Persist resources + costs (+ status/forecast) NOW, before the expensive
        # and throttling-prone per-VM enrichment below. Previously a single VM's
        # metrics/activity call failing rolled back the ENTIRE transaction -
        # including the cost attribution we just captured - which presented as
        # "costs stuck at $0 / DB not updating". Committing here makes the cost
        # data durable regardless of what happens during enrichment.
        db.commit()
        logger.info("Topology %s: resources + costs committed before enrichment", subscription_id)

        # Fetch waste-enrichment signals once per subscription (cheap, scoped
        # list calls) rather than per resource. These feed the classifier below.
        # Use the subscription's own tenant credentials (identical to the global
        # token for the primary tenant).
        _tenant_key = subscription.tenant_key or settings.azure_primary_tenant_key
        _tenant_cfg = next((t for t in settings.cost_tenants if t["key"] == _tenant_key), None)
        mgmt_token = get_mgmt_token_for_tenant(_tenant_cfg) if _tenant_cfg else get_azure_mgmt_token()
        disk_map = list_managed_disks(subscription_id, mgmt_token) if settings.waste_detect_orphaned_disks else {}
        ip_map = list_public_ips(subscription_id, mgmt_token) if settings.waste_detect_unattached_ips else {}
        snapshot_map = list_snapshots(subscription_id, mgmt_token) if settings.waste_detect_old_snapshots else {}
        vm_details = list_vm_details(subscription_id, mgmt_token)
        power_states = {key: value.get("power_state") for key, value in vm_details.items() if value.get("power_state")}

        vm_resources = [
            resource
            for resource in resources
            if (resource.resource_type or "").lower() == "microsoft.compute/virtualmachines"
        ]
        logger.info(
            "Topology %s: enrichment fetched (disks=%d ips=%d snapshots=%d vms=%d); enriching %d VM(s)",
            subscription_id,
            len(disk_map),
            len(ip_map),
            len(snapshot_map),
            len(vm_details),
            len(vm_resources),
        )
        for index, vm in enumerate(vm_resources, start=1):
            logger.info("Topology %s: VM %d/%d metrics+activity for %s", subscription_id, index, len(vm_resources), vm.name)
            try:
                metrics = get_vm_metrics(subscription_id, vm.id)
                vm.cpu_avg_30d = metrics.get("cpu_avg")
                # NOTE: get_vm_metrics returns *available memory bytes* (billions),
                # but memory_avg_30d is Numeric(5,2) (intended as a 0-100 percentage).
                # Writing raw bytes overflows the column and rolls back the whole sync,
                # so we leave it unset until a true utilization % is available.
                vm.memory_avg_30d = None
                vm.power_state = power_states.get(vm.id.lower()) or vm.power_state or "Unknown"
                # Stash the CPU trend on the VM enrichment entry so _properties_for
                # persists it (avg/max/series + consecutive idle days) for the UI.
                vm_entry = vm_details.setdefault(vm.id.lower(), {"power_state": None, "vm_size": None, "os_type": None, "license_type": None})
                vm_entry["cpu_avg"] = metrics.get("cpu_avg")
                vm_entry["cpu_max"] = metrics.get("cpu_max")
                vm_entry["cpu_series"] = metrics.get("cpu_series") or []
                vm_entry["cpu_idle_days"] = _cpu_idle_days(metrics.get("cpu_series"), settings.waste_idle_cpu_percent)
                activity = get_activity_log_last_caller(subscription_id, vm.id)
                last_action_at = _parse_datetime(activity.get("last_action_at"))
                if last_action_at is not None:
                    vm.last_active_at = last_action_at
                    vm.days_idle = _days_idle(last_action_at, now)
                    _upsert_attribution(
                        db,
                        resource_id=vm.id,
                        attribution_type="last_caller",
                        user_upn=activity.get("caller_upn"),
                        user_name=activity.get("caller_name"),
                        last_action_at=last_action_at,
                        last_action=activity.get("last_action"),
                    )
            except Exception:
                # One VM's metrics/activity failing must not abort the whole loop
                # (or, before the early commit above, the entire sync). Skip it.
                logger.warning("Topology %s: VM enrichment failed for %s; skipping", subscription_id, vm.name)
                continue

        waste_ctx = WasteContext(
            today=today,
            now=now,
            disk_map=disk_map,
            ip_map=ip_map,
            snapshot_map=snapshot_map,
            power_states=power_states,
        )
        for resource in resources:
            _classify_waste(resource, waste_ctx)
            resource.properties = _properties_for(
                resource.resource_type,
                disk_map.get(resource.id.lower())
                or ip_map.get(resource.id.lower())
                or snapshot_map.get(resource.id.lower())
                or vm_details.get(resource.id.lower()),
            )

        # Insights + the subscription savings rollup are cheap (no network), so
        # compute them before the first commit.
        for resource in resources:
            if resource.waste_signal:
                _upsert_insight(db, resource, now)

        flagged = [resource for resource in resources if resource.waste_signal]
        subscription.potential_savings_usd = round(sum(_as_float(resource.monthly_saving) for resource in flagged), 2)
        subscription.waste_resource_count = len(flagged)
        subscription.waste_analyzed_at = now

        # Commit the CORE topology (resource groups, resources, costs, power
        # state, waste signals, insights, savings rollup) FIRST so it is durable
        # on its own. Everything below is best-effort enrichment that must never
        # be able to roll back this data - including if the operator Ctrl+Cs.
        db.commit()
        logger.info(
            "Topology core committed for subscription %s (%d resources, %d flagged)",
            subscription_id,
            len(resources),
            len(flagged),
        )

        # RBAC owner attribution was removed: it issued one ARM roleAssignments
        # call (plus a Graph lookup per principal) for every flagged resource,
        # which was slow/throttle-prone, and the resulting list was almost all
        # subscription-inherited admins - noise for cost analysis. We keep the
        # cheap, useful "last changed by" signal (from the Activity Log, captured
        # above during idle detection) instead.

        try:
            _write_cost_facts(db, subscription_id, resources, today, now)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception(
                "Cost-fact write failed for %s - topology data preserved, "
                "run 'alembic upgrade head' if the cost_fact table is missing.",
                subscription_id,
            )
    except Exception:
        db.rollback()
        logger.exception("Topology sync failed for subscription %s", subscription_id)
    finally:
        db.close()


def refresh_single_resource(subscription_id: str, resource_id: str) -> AzureResource | None:
    """Live-refresh a single resource: re-fetch its cost, type-specific detail,
    and (for VMs) power/CPU/activity, then re-run waste classification for just
    this resource and persist the one row. Returns the updated row, or None if
    the resource is not in the topology yet.
    """
    db = SessionLocal()
    now = _utc_now()
    today = now.date()
    try:
        resource = db.query(AzureResource).filter(AzureResource.id == resource_id).first()
        if resource is None:
            return None

        token = get_azure_mgmt_token()
        resource_type = (resource.resource_type or "").lower()

        refreshed_cost = get_resource_cost(subscription_id, resource_id, token=token)
        # None signals a throttle - keep the last-good cost rather than zeroing it.
        if refreshed_cost is not None:
            resource.cost_mtd = refreshed_cost

        detail = fetch_resource_detail(resource_id, resource_type, token)
        resource.properties = _properties_for(resource.resource_type, detail) or resource.properties

        disk_map: dict[str, dict[str, Any]] = {}
        ip_map: dict[str, dict[str, Any]] = {}
        snapshot_map: dict[str, dict[str, Any]] = {}
        power_states: dict[str, str] = {}
        rid = resource_id.lower()
        if resource_type == "microsoft.compute/disks":
            disk_map[rid] = detail
        elif resource_type == "microsoft.network/publicipaddresses":
            ip_map[rid] = detail
        elif resource_type == "microsoft.compute/snapshots":
            snapshot_map[rid] = detail
        elif resource_type == "microsoft.compute/virtualmachines":
            power_value = detail.get("power_state")
            if power_value:
                power_states[rid] = power_value
                resource.power_state = power_value
            metrics = get_vm_metrics(subscription_id, resource_id, token)
            resource.cpu_avg_30d = metrics.get("cpu_avg")
            # See run_topology_sync: memory bytes overflow Numeric(5,2); leave unset.
            resource.memory_avg_30d = None
            # Merge the CPU trend into the detail dict and re-persist properties so
            # a single-resource refresh updates the chart/idle-days too.
            detail["cpu_avg"] = metrics.get("cpu_avg")
            detail["cpu_max"] = metrics.get("cpu_max")
            detail["cpu_series"] = metrics.get("cpu_series") or []
            detail["cpu_idle_days"] = _cpu_idle_days(metrics.get("cpu_series"), settings.waste_idle_cpu_percent)
            resource.properties = _properties_for(resource.resource_type, detail) or resource.properties
            activity = get_activity_log_last_caller(subscription_id, resource_id, token)
            last_action_at = _parse_datetime(activity.get("last_action_at"))
            if last_action_at is not None:
                resource.last_active_at = last_action_at
                resource.days_idle = _days_idle(last_action_at, now)
                _upsert_attribution(
                    db,
                    resource_id=resource_id,
                    attribution_type="last_caller",
                    user_upn=activity.get("caller_upn"),
                    user_name=activity.get("caller_name"),
                    last_action_at=last_action_at,
                    last_action=activity.get("last_action"),
                )

        waste_ctx = WasteContext(
            today=today,
            now=now,
            disk_map=disk_map,
            ip_map=ip_map,
            snapshot_map=snapshot_map,
            power_states=power_states,
        )
        _classify_waste(resource, waste_ctx)
        if resource.waste_signal:
            _upsert_insight(db, resource, now)
        resource.refreshed_at = now

        db.commit()
        db.refresh(resource)
        return resource
    except Exception:
        db.rollback()
        logger.exception("Single-resource refresh failed for %s", resource_id)
        raise
    finally:
        db.close()


def _write_cost_facts(
    db: Session,
    subscription_id: str,
    resources: list[AzureResource],
    today: date,
    now: datetime,
) -> None:
    """Persist time-stamped cost facts (per resource, resource-group, service,
    location) so analytics views can be built without re-querying Azure."""
    billing_period = _month_start(today)
    service_totals: dict[str, float] = {}
    location_totals: dict[str, float] = {}
    for resource in resources:
        cost = _as_float(resource.cost_mtd)
        upsert_cost_fact(
            db,
            scope_type="resource",
            scope_id=resource.id,
            subscription_id=subscription_id,
            dimension="total",
            dimension_value="total",
            cost_usd=cost,
            billing_period=billing_period,
            snapshot_date=today,
            fetched_at=now,
        )
        service_key = resource.resource_type or "unknown"
        location_key = resource.location or "unknown"
        service_totals[service_key] = service_totals.get(service_key, 0.0) + cost
        location_totals[location_key] = location_totals.get(location_key, 0.0) + cost

    for resource_group in db.query(ResourceGroup).filter(ResourceGroup.subscription_id == subscription_id).all():
        upsert_cost_fact(
            db,
            scope_type="resource_group",
            scope_id=resource_group.id,
            subscription_id=subscription_id,
            dimension="total",
            dimension_value="total",
            cost_usd=_as_float(resource_group.cost_mtd),
            billing_period=billing_period,
            snapshot_date=today,
            fetched_at=now,
        )

    for service_name, cost in service_totals.items():
        upsert_cost_fact(
            db,
            scope_type="subscription",
            scope_id=subscription_id,
            subscription_id=subscription_id,
            dimension="service",
            dimension_value=service_name,
            cost_usd=cost,
            billing_period=billing_period,
            snapshot_date=today,
            fetched_at=now,
        )

    for location, cost in location_totals.items():
        upsert_cost_fact(
            db,
            scope_type="subscription",
            scope_id=subscription_id,
            subscription_id=subscription_id,
            dimension="location",
            dimension_value=location,
            cost_usd=cost,
            billing_period=billing_period,
            snapshot_date=today,
            fetched_at=now,
        )
