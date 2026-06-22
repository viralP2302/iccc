from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import graph_client
from app.config import settings
from app.database import get_db
from app.models import AccessRequest, DashboardBriefing
from app.orchestrator import IAMOrchestrator

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value or default)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _days_since(value: str | None) -> int | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - parsed).days)


def _risk_from_evidence(apps_count: int, groups_count: int, waste_monthly: float, cost_monthly: float) -> tuple[str, int]:
    score = min(100, round((apps_count * 2) + min(groups_count, 40) + (waste_monthly * 0.75) + (cost_monthly * 0.1)))
    if score > 70:
        return ("high", score)
    if score >= 40:
        return ("medium", score)
    return ("low", score)


def _last_sign_in_from_entitlements(entitlements: dict) -> str | None:
    profile = entitlements.get("profile") or {}
    for key in ("last_sign_in", "last_sign_in_at", "lastSuccessfulSignInDateTime"):
        value = profile.get(key) or entitlements.get(key)
        if value:
            return str(value)
    return None


def _team_member_from_entitlements(report: dict, entitlements: dict) -> dict:
    applications = entitlements.get("applications") or []
    evidence_summary = entitlements.get("evidence_summary") or {}
    raw_evidence = entitlements.get("raw_evidence") or {}
    cost_summary = entitlements.get("cost_summary") or {}
    transitive_groups = raw_evidence.get("transitive_groups") or []
    direct_groups = raw_evidence.get("direct_groups") or []
    apps_count = _as_int(entitlements.get("apps_count"), len(applications))
    groups_count = _as_int(
        entitlements.get("groups_count"),
        _as_int(evidence_summary.get("transitive_group_count"), len(transitive_groups) or len(direct_groups)),
    )
    cost_monthly = _as_float(cost_summary.get("total_monthly_cost"), _as_float(entitlements.get("monthly_cost")))
    waste_monthly = _as_float(cost_summary.get("reclaimable_monthly"))
    risk_level = entitlements.get("risk_level")
    risk_score = entitlements.get("risk_score")
    if risk_level not in {"high", "medium", "low"} or risk_score is None:
        risk_level, risk_score = _risk_from_evidence(apps_count, groups_count, waste_monthly, cost_monthly)
    last_sign_in = _last_sign_in_from_entitlements(entitlements)

    return {
        "upn": report.get("email") or "",
        "display_name": report.get("display_name") or report.get("email") or "Unknown user",
        "job_title": report.get("job_title") or "Unknown",
        "department": report.get("department") or "Unknown",
        "apps_count": apps_count,
        "groups_count": groups_count,
        "risk_level": risk_level,
        "risk_score": _as_int(risk_score),
        "cost_monthly": round(cost_monthly, 2),
        "waste_monthly": round(waste_monthly, 2),
        "last_sign_in": last_sign_in,
        "days_since_signin": _days_since(last_sign_in),
    }


async def _enrich_report(report: dict) -> dict:
    email = report.get("email") or ""
    if not email:
        return _team_member_from_entitlements(report, {})
    try:
        entitlements = await asyncio.to_thread(graph_client.get_user_entitlements, email)
    except Exception:
        entitlements = {}
    return _team_member_from_entitlements(report, entitlements)


async def _enrich_reports(reports: list[dict]) -> list[dict]:
    semaphore = asyncio.Semaphore(8)

    async def guarded(report: dict) -> dict:
        async with semaphore:
            return await _enrich_report(report)

    return await asyncio.gather(*(guarded(report) for report in reports))


def _configured_fallback_reports() -> list[dict]:
    limit = max(1, min(_as_int(settings.dashboard_fallback_limit, 6), 12))
    seen: set[str] = set()
    reports: list[dict] = []

    configured_users = [
        item.strip()
        for item in (settings.dashboard_fallback_users or "").split(",")
        if item.strip()
    ]
    for email in configured_users:
        if len(reports) >= limit:
            break
        try:
            matches = graph_client.search_users(email)
        except Exception:
            matches = []
        for match in matches:
            match_email = (match.get("email") or "").lower()
            if not match_email or match_email in seen:
                continue
            seen.add(match_email)
            reports.append(match)
            break

    if len(reports) >= limit:
        return reports[:limit]

    fallback_query = (settings.dashboard_fallback_query or "").strip()
    if fallback_query:
        try:
            matches = graph_client.search_users(fallback_query)
        except Exception:
            matches = []
        for match in matches:
            match_email = (match.get("email") or "").lower()
            if not match_email or match_email in seen:
                continue
            seen.add(match_email)
            reports.append(match)
            if len(reports) >= limit:
                break

    return reports[:limit]


def _fallback_briefing(total_reports: int, high_risk_count: int, waste_monthly: float, pending_approvals: int) -> str:
    return (
        f"Your team of {total_reports} has {high_risk_count} high-risk member(s) "
        f"and ${waste_monthly:.0f}/month in recoverable license costs. "
        f"{pending_approvals} approval request(s) need your attention."
    )


async def _generate_briefing(
    *,
    total_reports: int,
    high_risk_count: int,
    high_risk_names: list[str],
    waste_monthly: float,
    pending_approvals: int,
    stale_name: str,
    stale_days: int,
) -> str:
    prompt = f"""
You are an IAM governance assistant. Write a 2-3 sentence executive briefing
for a manager reviewing their team's access status. Be specific with numbers.
Do not use bullet points. Write in plain professional English.

Team data:
- Total direct reports: {total_reports}
- High risk users: {high_risk_count} (names: {", ".join(high_risk_names) or "None"})
- Estimated monthly license waste: ${waste_monthly:.0f}
- Pending approval requests: {pending_approvals}
- Longest stale access (no sign-in): {stale_days} days ({stale_name})

Write the briefing now.
""".strip()
    try:
        text = await IAMOrchestrator()._call_openclaw_text(prompt, "dashboard-intelligence")
    except Exception:
        text = None
    return (text or "").strip()


@router.get("/intelligence")
async def dashboard_intelligence(
    manager_upn: str = Query(..., min_length=3),
    force_refresh: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    reports = graph_client.get_direct_reports(manager_upn)
    data_source = "direct_reports"
    if not reports:
        reports = _configured_fallback_reports()
        data_source = "configured_fallback" if reports else "direct_reports_empty"
    team = await _enrich_reports(reports)
    pending_approvals = (
        db.query(func.count(AccessRequest.id))
        .filter(AccessRequest.status == "pending", AccessRequest.assigned_to_email == manager_upn)
        .scalar()
        or 0
    )
    total_reports = len(team)
    high_risk_members = [item for item in team if item["risk_level"] == "high"]
    waste_monthly = round(sum(_as_float(item.get("waste_monthly")) for item in team), 2)
    stale_candidates = [item for item in team if item.get("days_since_signin") is not None]
    stale_member = max(stale_candidates, key=lambda item: item["days_since_signin"], default=None)
    stale_name = stale_member["display_name"] if stale_member else "None"
    stale_days = _as_int(stale_member["days_since_signin"] if stale_member else 0)
    now = datetime.now(timezone.utc)
    generated_at = now

    cached = db.query(DashboardBriefing).filter(DashboardBriefing.manager_upn == manager_upn).first()
    briefing = None
    use_cache = data_source == "direct_reports" and cached is not None and not force_refresh
    if use_cache:
        cached_generated = cached.generated_at
        if cached_generated.tzinfo is None:
            cached_generated = cached_generated.replace(tzinfo=timezone.utc)
        if cached_generated > now - timedelta(hours=24):
            briefing = cached.briefing_text
            generated_at = cached_generated

    if not briefing:
        briefing = await _generate_briefing(
            total_reports=total_reports,
            high_risk_count=len(high_risk_members),
            high_risk_names=[item["display_name"] for item in high_risk_members],
            waste_monthly=waste_monthly,
            pending_approvals=_as_int(pending_approvals),
            stale_name=stale_name,
            stale_days=stale_days,
        )
        if not briefing:
            briefing = _fallback_briefing(total_reports, len(high_risk_members), waste_monthly, _as_int(pending_approvals))
        if cached is None:
            cached = DashboardBriefing(manager_upn=manager_upn, briefing_text=briefing, generated_at=now)
            db.add(cached)
        else:
            cached.briefing_text = briefing
            cached.generated_at = now
        db.commit()
        generated_at = now

    return {
        "briefing": briefing,
        "generated_at": generated_at.isoformat(),
        "stats": {
            "total_reports": total_reports,
            "high_risk_count": len(high_risk_members),
            "waste_monthly": waste_monthly,
            "pending_approvals": _as_int(pending_approvals),
        },
        "team": team,
        "data_source": data_source,
        "source_note": (
            "Using Microsoft Graph direct reports."
            if data_source == "direct_reports"
            else "No direct reports were returned by Microsoft Graph, so this dashboard is using configured live Graph users for demo scope."
            if data_source == "configured_fallback"
            else "No direct reports or configured dashboard fallback users were returned."
        ),
    }
