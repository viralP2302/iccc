"""Org-wide spend-anomaly detection + Teams alerting.

Runs after each Azure cost sync. Compares the organisation's month-to-date spend
against the previous completed billing month (from the stored cost history) and,
when the increase clears BOTH the percentage and absolute-dollar thresholds,
posts an alert to the same Teams channel used by access reviews and records an
audit-log entry. Deduplicated to one alert per billing period so repeated syncs
don't spam the channel.

Everything here is fail-soft: a detection/notification error must never disrupt
the cost sync that triggered it.
"""

from __future__ import annotations

from datetime import date, datetime
import logging

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud
from app.config import settings
from app.models import AuditLog, AzureResource
from app.services.azure_cost_service import (
    get_org_overview_from_db,
    get_org_trend_insights,
)
from app.teams_client import send_cost_teams_notification

logger = logging.getLogger(__name__)

ANOMALY_ACTION = "cost_anomaly_detected"


def _billing_period() -> str:
    today = datetime.utcnow().date()
    return date(today.year, today.month, 1).isoformat()


def _money(value: float | None, currency: str = "USD") -> str:
    if value is None:
        return "n/a"
    symbol = "$" if currency.upper() == "USD" else f"{currency} "
    return f"{symbol}{value:,.0f}"


def _saas_driver_hint(db: Session, period_start: date) -> str | None:
    """Best-effort 'likely driver' hint for the alert: Marketplace/SaaS purchases
    in the synced inventory, highlighting any first seen in the current billing
    month (a common cause of sudden jumps). DB-only, fail-soft."""
    try:
        rows = (
            db.query(AzureResource.name, AzureResource.created_at)
            .filter(func.lower(AzureResource.resource_type) == "microsoft.saas/resources")
            .order_by(AzureResource.created_at.desc())
            .limit(5)
            .all()
        )
    except Exception:  # noqa: BLE001 - attribution is best-effort
        return None

    if not rows:
        return None

    new_names: list[str] = []
    all_names: list[str] = []
    for name, created_at in rows:
        label = name or "SaaS subscription"
        all_names.append(label)
        if created_at is not None and created_at.date() >= period_start:
            new_names.append(label)

    if new_names:
        return f"New Marketplace/SaaS purchase this month: {', '.join(new_names[:3])}"
    return f"Active Marketplace/SaaS purchases: {', '.join(all_names[:3])}"


def _already_alerted(db: Session, period: str) -> bool:
    """One alert per billing period. The audit row's ``resource`` holds the period
    key, so its presence is our idempotency guard (survives restarts)."""
    return (
        db.query(AuditLog.id)
        .filter(AuditLog.action == ANOMALY_ACTION, AuditLog.resource == period)
        .first()
        is not None
    )


def detect_and_alert(
    db: Session, triggered_by: str = "cost_sync", force: bool = False
) -> dict[str, object] | None:
    """Detect an org-wide spend spike and alert once per billing period.

    ``force`` bypasses the once-per-period dedup (used by the manual test
    endpoint). Returns a small summary dict when an alert fires, else ``None``.
    Never raises.
    """
    if not settings.cost_anomaly_alerts_enabled and not force:
        return None

    try:
        overview = get_org_overview_from_db(db)
    except Exception:  # noqa: BLE001 - detection must not break the sync
        logger.warning("Cost anomaly: failed to read org overview", exc_info=True)
        return None

    current_cost = float(overview.get("total_cost_usd") or 0.0)
    currency = str(overview.get("currency") or "USD")
    if current_cost <= 0:
        return None

    insights = get_org_trend_insights(current_cost, db)
    previous_cost = insights.get("previous_cost")

    # Need a prior baseline month to compare against.
    if previous_cost is None or float(previous_cost) <= 0:
        return None
    previous_cost = float(previous_cost)

    mtd_change = insights.get("change_amount")  # MTD vs prev month (negative early in the month)
    projected = insights.get("projected_month_end")
    projected_delta = insights.get("projected_delta")  # projected month-end vs prev month

    # Use the run-rate PROJECTION as the anomaly signal — it's exactly what the
    # UI's "Run-rate risk" card shows, and it works early in the month when raw
    # month-to-date is still far below a full previous month (otherwise every
    # new month would look like a huge drop). Fall back to raw MTD change only
    # if the projection isn't available.
    if projected_delta is not None:
        delta = float(projected_delta)
        basis = "projected month-end"
        compare_value = float(projected) if isinstance(projected, (int, float)) else previous_cost + delta
    elif mtd_change is not None:
        delta = float(mtd_change)
        basis = "month-to-date"
        compare_value = current_cost
    else:
        return None

    change_pct = (delta / previous_cost) * 100 if previous_cost else 0.0

    # Only alert on *increases* that clear BOTH thresholds.
    if delta < settings.cost_anomaly_min_amount or change_pct < settings.cost_anomaly_change_pct:
        return None

    period = _billing_period()
    if not force and _already_alerted(db, period):
        return None

    # Largest product group gives the alert a "likely driver" hint.
    groups = overview.get("by_product_group") or []
    top_group = groups[0] if groups else None
    top_group_label = (
        f"{top_group.get('group')} ({_money(float(top_group.get('total_cost') or 0.0), currency)})"
        if top_group
        else "n/a"
    )

    headline = (
        f"Azure spend is trending up: {basis} {_money(compare_value, currency)} is "
        f"+{_money(delta, currency)} (+{change_pct:.0f}%) versus last billing month "
        f"({_money(previous_cost, currency)})."
    )
    driver_hint = _saas_driver_hint(db, date.fromisoformat(period))

    facts = [
        {"name": "Month-to-date spend", "value": _money(current_cost, currency)},
        {"name": "Previous month", "value": _money(previous_cost, currency)},
        {"name": "Projected month-end", "value": _money(projected if isinstance(projected, (int, float)) else None, currency)},
        {"name": f"Increase ({basis})", "value": f"+{_money(delta, currency)} (+{change_pct:.0f}%)"},
        {"name": "Largest product group", "value": top_group_label},
        {"name": "Billing period", "value": period},
    ]
    if driver_hint:
        facts.insert(4, {"name": "Possible driver", "value": driver_hint})

    dashboard = (settings.dashboard_url or settings.next_public_app_url or "http://localhost:3000").rstrip("/")
    actions = [("Open Cost Overview", f"{dashboard}/cost-optimization?view=org")]

    sent, message = (False, "not attempted")
    try:
        sent, message = send_cost_teams_notification(
            title="⚠️ Unusual Azure spend detected",
            text=headline,
            facts=facts,
            actions=actions,
        )
    except Exception as exc:  # noqa: BLE001 - notification is best-effort
        message = f"Teams notification raised: {exc}"
        logger.warning("Cost anomaly: Teams notification failed", exc_info=True)

    details = (
        f"{headline} Month-to-date {_money(current_cost, currency)} vs previous "
        f"{_money(float(previous_cost), currency)}. Largest product group: {top_group_label}. "
        + (f"{driver_hint}. " if driver_hint else "")
        + f"Teams alert: {'sent' if sent else 'not sent'} ({message}). Trigger: {triggered_by}."
    )
    try:
        crud.create_audit_log(
            db,
            {
                "actor_email": "system",
                "actor_name": "Cost Monitor",
                "action": ANOMALY_ACTION,
                "source": "cost_optimization",
                "resource": period,
                "details": details,
                "status": "success",
            },
        )
    except Exception:  # noqa: BLE001 - audit write is best-effort
        logger.warning("Cost anomaly: audit log write failed", exc_info=True)

    logger.info(
        "Cost anomaly detected for %s (%s): +%s (+%.0f%%); teams_sent=%s",
        period,
        basis,
        _money(delta, currency),
        change_pct,
        sent,
    )
    return {
        "period": period,
        "basis": basis,
        "change_amount": delta,
        "change_percent": change_pct,
        "teams_sent": sent,
    }
