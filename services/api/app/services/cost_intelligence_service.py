from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
import re
from typing import Any

from sqlalchemy.orm import Session

from app import graph_client
from app.config import settings
from app.models import PricingCatalog
from app.services import graph_reports_service


def _compact(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return datetime.fromisoformat(f"{value}T00:00:00+00:00")
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def _days_since(value: datetime | None) -> int | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - value).days


def _friendly_resource_name(value: str) -> str:
    return value.replace("_", " ").replace("-", " ").title()


def _price_rows(db: Session) -> list[PricingCatalog]:
    return db.query(PricingCatalog).filter(PricingCatalog.is_active.is_(True)).all()


def _find_price(rows: list[PricingCatalog], source_type: str, source_id: str | None, source_name: str | None) -> PricingCatalog | None:
    source_id_key = (source_id or "").lower()
    source_name_key = (source_name or "").lower()
    for row in rows:
        if row.source_type != source_type:
            continue
        if source_id_key and row.source_id and row.source_id.lower() == source_id_key:
            return row
        if source_name_key and row.source_name and row.source_name.lower() == source_name_key:
            return row
    return None


def _demo_estimated_price(name: str) -> float | None:
    if not (settings.demo_mode or settings.allow_estimated_pricing):
        return None
    try:
        return graph_client._monthly_cost_for_app(name)  # type: ignore[attr-defined]
    except Exception:
        return None


def _resolve_price(source: dict, rows: list[PricingCatalog]) -> dict:
    evidence = source.get("graph_evidence") or {}
    source_type = source.get("source_type")
    name = source.get("resource_name") or evidence.get("sku_part_number") or evidence.get("detail")
    row: PricingCatalog | None = None
    if source_type == "license_bundle":
        row = _find_price(rows, "microsoft_sku", evidence.get("sku_id"), evidence.get("sku_part_number") or name)
    elif source_type == "direct_app_assignment":
        row = _find_price(rows, "enterprise_app", evidence.get("resource_id") or source.get("source_id"), name)
    elif source_type in {"group_membership", "platform_access"}:
        row = _find_price(rows, "group_based_access", evidence.get("group_id") or source.get("source_id"), evidence.get("group_name") or source.get("source_name") or name)
    if row:
        return {
            "monthly_cost": float(row.monthly_cost) if row.monthly_cost is not None else None,
            "currency": row.currency,
            "pricing_source": row.pricing_source,
            "pricing_confidence": row.confidence,
            "is_finance_approved_price": row.pricing_source == "finance_approved",
            "pricing_note": row.notes,
        }
    estimated = _demo_estimated_price(str(name or ""))
    if estimated is not None:
        return {
            "monthly_cost": float(estimated),
            "currency": "USD",
            "pricing_source": "estimated",
            "pricing_confidence": "medium",
            "is_finance_approved_price": False,
            "pricing_note": "Estimated demo pricing. Replace with finance-approved pricing.",
        }
    return {
        "monthly_cost": None,
        "currency": "USD",
        "pricing_source": "unknown",
        "pricing_confidence": "none",
        "is_finance_approved_price": False,
        "pricing_note": "Pricing not available. Add finance-approved pricing for this SKU/app.",
    }


def _m365_service_usage(resource_name: str, evidence: dict, report: dict) -> tuple[datetime | None, str | None]:
    labels = [_compact(resource_name)]
    for service in evidence.get("included_services") or []:
        labels.append(_compact(str(service.get("friendly_name") or service.get("service_plan_name") or "")))
    mapping = [
        (["exchange", "outlook"], "exchange_last_activity_date"),
        (["onedrive"], "onedrive_last_activity_date"),
        (["sharepoint"], "sharepoint_last_activity_date"),
        (["teams"], "teams_last_activity_date"),
        (["yammer"], "yammer_last_activity_date"),
        (["skype"], "skype_last_activity_date"),
    ]
    candidates: list[datetime] = []
    for patterns, field in mapping:
        if any(pattern in label for pattern in patterns for label in labels):
            parsed = _parse_date(report.get(field))
            if parsed:
                candidates.append(parsed)
    if candidates:
        return max(candidates), "m365_report"
    return None, None


def _match_signin(resource_name: str, signins: list[dict]) -> dict:
    target = _compact(resource_name)
    if not target:
        return {"last_used_at": None, "matched_app_name": None, "matched_resource_name": None}
    best: dict | None = None
    best_timestamp: datetime | None = None
    for signin in signins:
        labels = [signin.get("app_display_name"), signin.get("resource_display_name")]
        if not any(label for label in labels):
            continue
        if not any(target in _compact(label) or _compact(label) in target or SequenceMatcher(None, target, _compact(label)).ratio() >= 0.88 for label in labels):
            continue
        parsed = _parse_date(signin.get("last_successful_signin_at"))
        if parsed and (best_timestamp is None or parsed > best_timestamp):
            best_timestamp = parsed
            best = signin
    return {
        "last_used_at": best_timestamp,
        "matched_app_name": (best or {}).get("app_display_name"),
        "matched_resource_name": (best or {}).get("resource_display_name"),
    }


def _usage_for_source(source: dict, office_report: dict, app_report: dict, signins: list[dict]) -> dict:
    evidence = source.get("graph_evidence") or {}
    resource_name = source.get("resource_name") or ""
    if source.get("source_type") == "license_bundle":
        last_used, usage_source = _m365_service_usage(resource_name, evidence, office_report)
        if last_used:
            return {
                "last_used_at": last_used,
                "usage_source": usage_source,
                "usage_confidence": "high",
                "matched_app_name": None,
                "matched_resource_name": None,
            }
        m365_date = _parse_date(app_report.get("last_activity_date")) or _parse_date(app_report.get("last_activation_date"))
        if m365_date:
            return {
                "last_used_at": m365_date,
                "usage_source": "m365_report",
                "usage_confidence": "medium",
                "matched_app_name": None,
                "matched_resource_name": None,
            }
    signin = _match_signin(resource_name, signins)
    if signin["last_used_at"]:
        return {
            "last_used_at": signin["last_used_at"],
            "usage_source": "entra_signin",
            "usage_confidence": "high",
            "matched_app_name": signin["matched_app_name"],
            "matched_resource_name": signin["matched_resource_name"],
        }
    return {
        "last_used_at": None,
        "usage_source": "unavailable",
        "usage_confidence": "none",
        "matched_app_name": None,
        "matched_resource_name": None,
    }


def _cleanup_route(source: dict) -> str:
    if source.get("source_type") == "license_bundle":
        evidence = source.get("graph_evidence") or {}
        return "licensing_group_review" if evidence.get("assignment_source") == "group" else "direct_license_review"
    if source.get("source_type") == "direct_app_assignment":
        return "app_owner_review"
    if source.get("source_type") in {"group_membership", "platform_access"}:
        return "group_owner_review"
    return "no_action"


def _status(price: dict, usage: dict, days_inactive: int | None, threshold: int) -> str:
    if price["monthly_cost"] is None:
        return "Unpriced Assignment"
    if usage["usage_confidence"] == "none":
        return "Usage Unknown"
    if usage["usage_source"] not in {"m365_report", "entra_signin"}:
        return "Needs Review"
    if days_inactive is not None and days_inactive >= threshold:
        return "Inactive Candidate"
    return "Active"


def build_user_cost_profile(email: str, inactive_days: int, db: Session) -> dict:
    entitlements = graph_client.get_user_entitlements(email)
    sources_payload = graph_client.get_user_entitlement_sources(email)
    profile = entitlements["profile"]
    upn = profile.get("email") or email
    warnings = list((entitlements.get("evidence_summary") or {}).get("warnings") or [])
    price_rows = _price_rows(db)

    try:
        office_report = graph_reports_service.get_office365_active_user_detail(upn, "D90")
    except Exception as exc:
        office_report = {"found": False, "data_freshness_at": datetime.now(timezone.utc).isoformat()}
        warnings.append(f"Office 365 active user report unavailable: {exc}")
    try:
        app_report = graph_reports_service.get_m365_app_user_detail(upn, "D90")
    except Exception as exc:
        app_report = {"found": False, "data_freshness_at": datetime.now(timezone.utc).isoformat()}
        warnings.append(f"M365 app user report unavailable: {exc}")
    try:
        # Match the UI-selected review window. A forced 90-day audit log scan is
        # expensive in large tenants and can time out before cost evidence loads.
        signin_payload = graph_client.get_user_app_signins(upn, inactive_days)
        signins = signin_payload.get("items") or []
        if signin_payload.get("warning"):
            warnings.append(signin_payload["warning"])
    except Exception as exc:
        signins = []
        warnings.append(f"Enterprise app sign-in evidence unavailable: {exc}")

    apps: list[dict] = []
    for source in sources_payload.get("entitlements", []):
        source_type = source.get("source_type")
        if source_type not in {"direct_app_assignment", "group_membership", "license_bundle", "platform_access"}:
            continue
        evidence = source.get("graph_evidence") or {}
        price = _resolve_price(source, price_rows)
        usage = _usage_for_source(source, office_report, app_report, signins)
        last_used_at = usage["last_used_at"]
        days_inactive = _days_since(last_used_at)
        status = _status(price, usage, days_inactive, inactive_days)
        can_estimate_savings = (
            status == "Inactive Candidate"
            and price["monthly_cost"] is not None
            and price["pricing_source"] in {"finance_approved", "estimated"}
            and usage["usage_source"] in {"m365_report", "entra_signin"}
            and (price["pricing_source"] == "finance_approved" or settings.demo_mode or settings.allow_estimated_pricing)
        )
        monthly_cost = price["monthly_cost"]
        waste = float(monthly_cost) if can_estimate_savings and monthly_cost is not None else 0.0
        cleanup_route = _cleanup_route(source)
        recommendation = {
            "Inactive Candidate": f"Review cleanup through {cleanup_route.replace('_', ' ')}.",
            "Unpriced Assignment": "Pricing not mapped. Add finance-approved pricing.",
            "Usage Unknown": "Usage evidence unavailable. Review required before cleanup.",
            "Needs Review": "Weak or incomplete usage evidence. Review before cleanup.",
            "Active": "No cleanup recommended.",
        }.get(status, "Review required.")
        apps.append(
            {
                "app": source.get("resource_name") or "Unknown entitlement",
                "source": evidence.get("source"),
                "assigned_to": evidence.get("assigned_to"),
                "recorded_at": evidence.get("recorded_at"),
                "last_used_at": last_used_at,
                "days_inactive": days_inactive,
                "monthly_cost_usd": monthly_cost,
                "estimated_monthly_waste_usd": round(waste, 2),
                "status": status,
                "confidence": evidence.get("confidence"),
                "reference_id": evidence.get("reference_id") or source.get("source_id"),
                "notes": price["pricing_note"] if status == "Unpriced Assignment" else recommendation,
                "usage_source": usage["usage_source"],
                "matched_app_name": usage["matched_app_name"] or usage["matched_resource_name"],
                "matched_resource_name": usage["matched_resource_name"],
                "matched_app_sign_in": usage["usage_source"] == "entra_signin" if usage["usage_source"] != "unavailable" else None,
                "usage_confidence": usage["usage_confidence"],
                "detail": evidence.get("detail"),
                "device_details": [],
                "source_type": source_type,
                "source_id": source.get("source_id"),
                "source_name": source.get("source_name"),
                "assignment_type": evidence.get("assignment_source") or ("direct" if source_type == "direct_app_assignment" else "unknown"),
                "assigned_by_group_id": evidence.get("assigned_by_group_id"),
                "assigned_by_group_name": evidence.get("assigned_by_group_name"),
                "sku_id": evidence.get("sku_id"),
                "sku_part_number": evidence.get("sku_part_number"),
                "service_plan_names": [
                    service.get("service_plan_name")
                    for service in evidence.get("included_services") or []
                    if service.get("service_plan_name")
                ],
                "pricing_source": price["pricing_source"],
                "pricing_confidence": price["pricing_confidence"],
                "recommendation": recommendation,
                "cleanup_route": cleanup_route,
                "cleanup_path": source.get("recommended_action"),
                "is_directly_removable": bool(source.get("is_directly_removable")),
                "impact_summary": source.get("impact_summary"),
                "approver_hint": source.get("approver_hint"),
                "included_services": evidence.get("included_services") or [],
                "assignment_source": evidence.get("assignment_source"),
                "can_estimate_savings": can_estimate_savings,
                "is_finance_approved_price": price["is_finance_approved_price"],
            }
        )

    apps.sort(key=lambda item: (item["estimated_monthly_waste_usd"], item["monthly_cost_usd"] or 0, item["app"]), reverse=True)
    monthly_total = round(sum(float(item["monthly_cost_usd"] or 0) for item in apps), 2)
    finance_total = round(sum(float(item["monthly_cost_usd"] or 0) for item in apps if item["pricing_source"] == "finance_approved"), 2)
    estimated_total = round(sum(float(item["monthly_cost_usd"] or 0) for item in apps if item["pricing_source"] == "estimated"), 2)
    potential = round(sum(float(item["estimated_monthly_waste_usd"] or 0) for item in apps), 2)
    inactive_count = sum(1 for item in apps if item["status"] == "Inactive Candidate")
    priority = "High" if potential >= 150 else "Medium" if potential >= 50 or inactive_count >= 3 else "Low"
    usage_verified_count = sum(1 for item in apps if item["usage_source"] in {"m365_report", "entra_signin"})
    usage_unknown_count = sum(1 for item in apps if item["usage_source"] == "unavailable")
    data_freshness_at = office_report.get("data_freshness_at") or app_report.get("data_freshness_at") or datetime.now(timezone.utc).isoformat()
    return {
        "profile": profile,
        "summary": {
            "monthly_cost_total": finance_total,
            "potential_monthly_savings": potential,
            "potential_annual_savings": round(potential * 12, 2),
            "inactive_app_count": inactive_count,
            "assigned_app_count": len(apps),
            "warnings": list(dict.fromkeys(warnings)),
            "optimization_priority": priority,
            "usage_signal": "item_level",
            "priced_assignment_count": sum(1 for item in apps if item["monthly_cost_usd"] is not None),
            "unpriced_assignment_count": sum(1 for item in apps if item["monthly_cost_usd"] is None),
            "finance_approved_monthly_total": finance_total,
            "estimated_monthly_total": estimated_total,
            "unknown_monthly_total": None,
            "usage_verified_count": usage_verified_count,
            "usage_unknown_count": usage_unknown_count,
            "report_period": "D90",
            "data_freshness_at": data_freshness_at,
        },
        "apps": apps,
    }
