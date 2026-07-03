from __future__ import annotations

import calendar
import logging
from datetime import datetime, timedelta
from html import escape
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud, teams_client
from app.config import settings
from app.database import SessionLocal
from app.models import (
    AppReviewApp,
    AppReviewCampaign,
    ReviewSchedule,
    ReviewScheduleApp,
    ReviewScheduleRun,
)
from app.services import app_review_service
from app.services.app_review_service import AccessReviewActor, require_admin

logger = logging.getLogger(__name__)

# Day-based cadences (e.g. the 2-day test cadence) run off timedelta, not months.
CADENCE_DAYS = {
    "every_2_days": 2,
}
CADENCE_MONTHS = {
    "monthly": 1,
    "every_3_months": 3,
    "every_6_months": 6,
    "yearly": 12,
}
CADENCE_VALUES = {"one_time", *CADENCE_DAYS.keys(), *CADENCE_MONTHS.keys()}


def _now() -> datetime:
    return datetime.utcnow()


def _add_months(dt: datetime, months: int) -> datetime:
    """Add whole months to a datetime, clamping the day to the target month."""
    month_index = dt.month - 1 + months
    year = dt.year + month_index // 12
    month = month_index % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def compute_next_run(cadence: str, from_dt: datetime) -> datetime | None:
    """Next run timestamp for a cadence, or None for one-time schedules."""
    if cadence == "one_time":
        return None
    days = CADENCE_DAYS.get(cadence)
    if days:
        return from_dt + timedelta(days=days)
    months = CADENCE_MONTHS.get(cadence)
    if not months:
        return None
    return _add_months(from_dt, months)


# --------------------------------------------------------------------------- #
# Owner notifications (Teams + Outlook, fail-soft)
# --------------------------------------------------------------------------- #
# How far ahead of a run we send the "review starts tomorrow" reminder.
REMINDER_LEAD = timedelta(days=1)


def _dashboard_url() -> str:
    return (settings.dashboard_url or settings.next_public_app_url or "http://localhost:3000").rstrip("/")


def _schedules_url() -> str:
    return f"{_dashboard_url()}/app-review"


def _campaign_url(campaign_id) -> str:
    return f"{_dashboard_url()}/app-review/{campaign_id}"


def _facts_to_html(facts: list[dict[str, str]]) -> str:
    rows = "".join(
        f"<tr>"
        f"<td style='padding:4px 12px 4px 0;color:#64748b'>{escape(f['name'])}</td>"
        f"<td style='padding:4px 0;font-weight:600;color:#0f172a'>{escape(str(f['value']))}</td>"
        f"</tr>"
        for f in facts
    )
    return f"<table style='border-collapse:collapse;font-size:14px'>{rows}</table>"


def _email_html(*, greeting: str, title: str, intro: str, facts: list[dict[str, str]], cta_label: str, cta_url: str) -> str:
    return (
        f"<div style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'>"
        f"<p>{escape(greeting)}</p>"
        f"<h2 style='margin:0 0 8px'>{escape(title)}</h2>"
        f"<p style='color:#334155'>{escape(intro)}</p>"
        f"{_facts_to_html(facts)}"
        f"<p style='margin-top:16px'>"
        f"<a href='{escape(cta_url, quote=True)}' "
        f"style='background:#2f4700;color:#fff;padding:9px 16px;border-radius:8px;text-decoration:none'>"
        f"{escape(cta_label)}</a></p>"
        f"<p style='color:#94a3b8;font-size:12px;margin-top:20px'>Sent by the IAM Application Review scheduler.</p>"
        f"</div>"
    )


def _send_owner_notification(
    schedule: ReviewSchedule,
    *,
    subject: str,
    title: str,
    intro: str,
    facts: list[dict[str, str]],
    cta_label: str,
    cta_url: str,
) -> dict[str, dict[str, object]]:
    """Fan out one notification to the owner over Teams + Outlook. Never raises."""
    owner_email = (schedule.owner_email or "").strip()
    owner_name = schedule.owner_name or owner_email
    greeting = f"Hi {owner_name.split(' ')[0]}," if owner_name else "Hi,"

    # Teams/Outlook HTML escaping only handles strings; coerce values (counts are ints).
    # Prepend the owner so a shared review channel always shows who the app owner is,
    # even if the owner changes between runs.
    owner_fact = {"name": "App owner", "value": f"{owner_name} <{owner_email}>" if owner_email else owner_name}
    facts = [owner_fact] + [{"name": str(f["name"]), "value": str(f["value"])} for f in facts]

    try:
        teams_ok, teams_msg = teams_client.send_review_teams_notification(
            title=title,
            text=intro,
            facts=facts,
            actions=[(cta_label, cta_url)],
            owner_email=owner_email or None,
            owner_name=owner_name,
        )
    except Exception as exc:  # pragma: no cover - external integration safety
        teams_ok, teams_msg = False, f"Teams notification failed: {exc}"

    try:
        email_ok, email_msg = teams_client.send_owner_email(
            owner_email,
            subject,
            _email_html(
                greeting=greeting,
                title=title,
                intro=intro,
                facts=facts,
                cta_label=cta_label,
                cta_url=cta_url,
            ),
        )
    except Exception as exc:  # pragma: no cover - external integration safety
        email_ok, email_msg = False, f"Email failed: {exc}"

    logger.info(
        "Owner notification for schedule %s (%s): teams=%s (%s) email=%s (%s)",
        schedule.id,
        owner_email,
        teams_ok,
        teams_msg,
        email_ok,
        email_msg,
    )
    return {
        "teams": {"ok": teams_ok, "message": teams_msg},
        "email": {"ok": email_ok, "message": email_msg},
    }


CADENCE_LABELS = {
    "one_time": "One-time",
    "every_2_days": "Every 2 days",
    "monthly": "Monthly",
    "every_3_months": "Every 3 months",
    "every_6_months": "Every 6 months",
    "yearly": "Yearly",
}


def _cadence_label(cadence: str) -> str:
    return CADENCE_LABELS.get(cadence, cadence.replace("_", " ").title())


def _names_preview(names: list[str], limit: int = 8) -> str:
    """Comma-joined list of app names, truncated with a '+N more' suffix."""
    if not names:
        return ""
    shown = names[:limit]
    extra = len(names) - len(shown)
    preview = ", ".join(shown)
    return f"{preview} +{extra} more" if extra > 0 else preview


def _campaign_apps_by_class(campaign_id) -> dict[str, list[str]]:
    """Group a campaign's app display names by classification (safe/flag/manual)."""
    grouped: dict[str, list[str]] = {"safe": [], "flag": [], "manual": []}
    if not campaign_id:
        return grouped
    db = SessionLocal()
    try:
        rows = (
            db.query(AppReviewApp.display_name, AppReviewApp.classification)
            .filter(AppReviewApp.campaign_id == campaign_id)
            .order_by(AppReviewApp.display_name.asc())
            .all()
        )
    finally:
        db.close()
    for name, cls in rows:
        grouped.setdefault(cls or "safe", []).append(name)
    return grouped


def _schedule_app_names(schedule_id) -> list[str]:
    db = SessionLocal()
    try:
        return [a.display_name for a in schedule_apps(db, schedule_id)]
    finally:
        db.close()


def notify_owner_finished(schedule: ReviewSchedule, run: ReviewScheduleRun) -> dict[str, dict[str, object]]:
    total = run.safe_count + run.flag_count + run.manual_count
    failed = run.status == "failed"
    grouped = _campaign_apps_by_class(run.campaign_id)
    attention = run.flag_count + run.manual_count

    title = f"App review finished: {schedule.name}"
    if failed:
        intro = (
            f"The scheduled review '{schedule.name}' finished with an error and needs attention. "
            "Open the review to see what went wrong."
        )
    elif attention == 0:
        intro = (
            f"The scheduled review '{schedule.name}' has finished. All {total} application(s) came back "
            "clean — nothing needs your attention right now."
        )
    else:
        intro = (
            f"The scheduled review '{schedule.name}' has finished. Out of {total} application(s), "
            f"{run.flag_count} were flagged and {run.manual_count} need a manual review. "
            "Open the review to certify access."
        )

    facts = [
        {"name": "Review", "value": schedule.name},
        {"name": "Cadence", "value": _cadence_label(schedule.cadence)},
        {"name": "Applications reviewed", "value": total},
        {"name": "Safe", "value": run.safe_count},
        {"name": "Flagged", "value": run.flag_count},
        {"name": "Needs manual review", "value": run.manual_count},
    ]
    flagged_names = _names_preview(grouped.get("flag", []))
    if flagged_names:
        facts.append({"name": "Flagged apps", "value": flagged_names})
    manual_names = _names_preview(grouped.get("manual", []))
    if manual_names:
        facts.append({"name": "Apps needing manual review", "value": manual_names})
    if schedule.next_run_at:
        facts.append({"name": "Next review", "value": schedule.next_run_at.strftime("%b %d, %Y")})
    facts.append({"name": "Finished", "value": _now().strftime("%b %d, %Y %H:%M UTC")})

    cta_url = _campaign_url(run.campaign_id) if run.campaign_id else _schedules_url()
    return _send_owner_notification(
        schedule,
        subject=f"[IAM] Review finished - {schedule.name} ({attention} need attention)",
        title=title,
        intro=intro,
        facts=facts,
        cta_label="Open review",
        cta_url=cta_url,
    )


def notify_owner_reminder(schedule: ReviewSchedule) -> dict[str, dict[str, object]]:
    when = schedule.next_run_at.strftime("%b %d, %Y") if schedule.next_run_at else "soon"
    app_names = _schedule_app_names(schedule.id)
    count = len(app_names)
    title = f"Access review starts soon: {schedule.name}"
    intro = (
        f"A scheduled access review for the {count} application(s) you own is starting on {when}. "
        "No action is needed yet — you'll get the results with highlights as soon as it finishes."
    )
    facts = [
        {"name": "Review", "value": schedule.name},
        {"name": "Applications", "value": count},
        {"name": "Apps", "value": _names_preview(app_names) or "—"},
        {"name": "Starts", "value": when},
        {"name": "Cadence", "value": _cadence_label(schedule.cadence)},
    ]
    return _send_owner_notification(
        schedule,
        subject=f"[IAM] Review starts {when} - {schedule.name}",
        title=title,
        intro=intro,
        facts=facts,
        cta_label="Open scheduled reviews",
        cta_url=_schedules_url(),
    )


def _isolated_app_count(schedule: ReviewSchedule) -> int:
    """Count a schedule's apps using a short-lived session (used off-request)."""
    db = SessionLocal()
    try:
        return app_count(db, schedule.id)
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #
def create_schedule(
    db: Session,
    *,
    name: str,
    owner_email: str,
    owner_name: str,
    cadence: str,
    start_date: datetime,
    apps: list[dict],
    actor: AccessReviewActor,
) -> ReviewSchedule:
    require_admin(actor)
    if cadence not in CADENCE_VALUES:
        raise HTTPException(status_code=400, detail=f"Unsupported cadence: {cadence}")
    if not (owner_email or "").strip():
        raise HTTPException(status_code=400, detail="An app owner is required")
    if not apps:
        raise HTTPException(status_code=400, detail="Select at least one application")

    schedule = ReviewSchedule(
        name=name.strip() or "Scheduled review",
        owner_email=owner_email.strip(),
        owner_name=(owner_name or owner_email).strip(),
        cadence=cadence,
        start_date=start_date,
        next_run_at=start_date,
        status="active",
        created_by_email=actor.email,
        created_by_name=actor.name,
    )
    db.add(schedule)
    db.flush()

    seen: set[str] = set()
    for app in apps:
        sp_id = (app.get("sp_object_id") or "").strip()
        if not sp_id or sp_id in seen:
            continue
        seen.add(sp_id)
        db.add(
            ReviewScheduleApp(
                schedule_id=schedule.id,
                sp_object_id=sp_id,
                app_id=app.get("app_id"),
                display_name=app.get("display_name") or "Unknown application",
            )
        )
    db.commit()
    db.refresh(schedule)

    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "review_schedule_created",
            "source": "scheduled_review",
            "resource": str(schedule.id),
            "details": (
                f"Schedule '{schedule.name}' ({cadence}) for {len(seen)} app(s), "
                f"owner {schedule.owner_name} <{schedule.owner_email}>."
            ),
            "status": "success",
        },
    )
    return schedule


def list_schedules(db: Session) -> list[ReviewSchedule]:
    return db.query(ReviewSchedule).order_by(ReviewSchedule.created_at.desc()).all()


def get_schedule_or_404(db: Session, schedule_id: UUID) -> ReviewSchedule:
    schedule = db.get(ReviewSchedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Review schedule not found")
    return schedule


def schedule_apps(db: Session, schedule_id: UUID) -> list[ReviewScheduleApp]:
    return (
        db.query(ReviewScheduleApp)
        .filter(ReviewScheduleApp.schedule_id == schedule_id)
        .order_by(ReviewScheduleApp.display_name.asc())
        .all()
    )


def schedule_runs(db: Session, schedule_id: UUID) -> list[ReviewScheduleRun]:
    return (
        db.query(ReviewScheduleRun)
        .filter(ReviewScheduleRun.schedule_id == schedule_id)
        .order_by(ReviewScheduleRun.triggered_at.desc())
        .all()
    )


def latest_run(db: Session, schedule_id: UUID) -> ReviewScheduleRun | None:
    return (
        db.query(ReviewScheduleRun)
        .filter(ReviewScheduleRun.schedule_id == schedule_id)
        .order_by(ReviewScheduleRun.triggered_at.desc())
        .first()
    )


def app_count(db: Session, schedule_id: UUID) -> int:
    return db.query(ReviewScheduleApp).filter(ReviewScheduleApp.schedule_id == schedule_id).count()


def run_counts(db: Session, schedule_id: UUID) -> tuple[int, int]:
    """(total runs, completed runs) for a schedule - powers the UI "N reports" count."""
    base = db.query(ReviewScheduleRun).filter(ReviewScheduleRun.schedule_id == schedule_id)
    total = base.count()
    completed = base.filter(ReviewScheduleRun.status == "completed").count()
    return total, completed


def update_schedule(
    db: Session,
    schedule: ReviewSchedule,
    actor: AccessReviewActor,
    *,
    name: str | None = None,
    status: str | None = None,
    cadence: str | None = None,
) -> ReviewSchedule:
    require_admin(actor)
    if name is not None:
        schedule.name = name.strip() or schedule.name
    if cadence is not None:
        if cadence not in CADENCE_VALUES:
            raise HTTPException(status_code=400, detail=f"Unsupported cadence: {cadence}")
        schedule.cadence = cadence
    if status is not None:
        if status not in {"active", "paused", "completed"}:
            raise HTTPException(status_code=400, detail="status must be active|paused|completed")
        schedule.status = status
        # Resuming a schedule with no future run re-anchors it to now.
        if status == "active" and schedule.next_run_at is None and schedule.cadence != "one_time":
            schedule.next_run_at = _now()
    schedule.updated_at = _now()
    db.commit()
    db.refresh(schedule)

    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "review_schedule_updated",
            "source": "scheduled_review",
            "resource": str(schedule.id),
            "details": f"Schedule '{schedule.name}' updated (status={schedule.status}, cadence={schedule.cadence}).",
            "status": "success",
        },
    )
    return schedule


def delete_schedule(db: Session, schedule: ReviewSchedule, actor: AccessReviewActor) -> UUID:
    require_admin(actor)
    schedule_id = schedule.id
    name = schedule.name
    db.delete(schedule)
    db.commit()
    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "review_schedule_deleted",
            "source": "scheduled_review",
            "resource": str(schedule_id),
            "details": f"Schedule '{name}' deleted.",
            "status": "success",
        },
    )
    return schedule_id


# --------------------------------------------------------------------------- #
# Execution
# --------------------------------------------------------------------------- #
def start_run(db: Session, schedule: ReviewSchedule, trigger_type: str) -> ReviewScheduleRun:
    """Create the campaign + run rows (status building). No heavy work yet."""
    now = _now()
    stamp = now.strftime("%b %d, %Y")
    campaign = AppReviewCampaign(
        name=f"{schedule.name} - {stamp}",
        app_scope="all_applications",
        status="building",
        created_by_email=schedule.created_by_email,
        created_by_name=schedule.created_by_name,
    )
    db.add(campaign)
    db.flush()

    run = ReviewScheduleRun(
        schedule_id=schedule.id,
        campaign_id=campaign.id,
        trigger_type=trigger_type,
        triggered_at=now,
        status="building",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_run(run_id: UUID) -> None:
    """Snapshot the schedule's apps into its campaign, classify, and record counts.

    Owns its own DB session so it can run in a background task or the scheduler."""
    db = SessionLocal()
    try:
        run = db.get(ReviewScheduleRun, run_id)
        if run is None:
            return
        schedule = db.get(ReviewSchedule, run.schedule_id)
        if schedule is None:
            return

        sp_ids = [a.sp_object_id for a in schedule_apps(db, schedule.id)]
        apps = app_review_service.snapshot_apps_from_catalog(db, sp_ids)
        campaign_id = run.campaign_id

        # Heavy Graph work (owns its own session, sets campaign active/failed).
        app_review_service.run_snapshot_build(campaign_id, apps=apps)

        # Tally classification outcomes for this campaign.
        rows = (
            db.query(AppReviewApp.classification, func.count())
            .filter(AppReviewApp.campaign_id == campaign_id)
            .group_by(AppReviewApp.classification)
            .all()
        )
        counts = {cls or "safe": n for cls, n in rows}
        campaign = db.get(AppReviewCampaign, campaign_id)
        failed = campaign is not None and campaign.status == "failed"

        run.safe_count = counts.get("safe", 0)
        run.flag_count = counts.get("flag", 0)
        run.manual_count = counts.get("manual", 0)
        run.status = "failed" if failed else "completed"
        if failed and campaign is not None:
            run.error = campaign.snapshot_error
        run.updated_at = _now()

        # Advance the schedule after an automated run, OR after a manual "Run now"
        # on an *overdue* schedule (so triggering a missed run clears the Overdue
        # state and re-anchors the cadence). A manual run on a healthy, not-yet-due
        # schedule must NOT shift the cadence - the owner still expects the next
        # scheduled date.
        now = _now()
        schedule.last_run_at = now
        was_overdue = schedule.next_run_at is not None and schedule.next_run_at <= now
        if run.trigger_type == "scheduled" or was_overdue:
            if schedule.cadence == "one_time":
                schedule.next_run_at = None
                schedule.status = "completed"
            else:
                schedule.next_run_at = compute_next_run(schedule.cadence, now)
            # New cycle -> allow the T-1 reminder to fire again.
            schedule.reminder_sent_at = None
        schedule.updated_at = now
        db.commit()

        # Fire-and-forget owner highlights (Teams + Outlook); never fail the run.
        try:
            notify_owner_finished(schedule, run)
        except Exception:  # pragma: no cover - external integration safety
            logger.warning("Finish notification failed for schedule %s", schedule.id, exc_info=True)

        crud.create_audit_log(
            db,
            {
                "actor_email": schedule.created_by_email,
                "actor_name": schedule.created_by_name,
                "action": "review_schedule_triggered",
                "source": "scheduled_review",
                "resource": str(schedule.id),
                "details": (
                    f"Run {run.trigger_type} for '{schedule.name}': "
                    f"{run.safe_count} safe, {run.flag_count} flagged, {run.manual_count} manual "
                    f"(campaign {campaign_id})."
                ),
                "status": "failed" if failed else "success",
            },
        )
    except Exception as exc:  # pragma: no cover - external integration safety
        logger.exception("Review schedule run %s failed", run_id)
        db.rollback()
        run = db.get(ReviewScheduleRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error = str(exc)[:1000]
            run.updated_at = _now()
            db.commit()
    finally:
        db.close()


def run_due_schedules() -> int:
    """Scheduler entrypoint: execute every active schedule whose next run is due.

    Returns the number of runs started. Owns its own session."""
    db = SessionLocal()
    try:
        now = _now()
        due = (
            db.query(ReviewSchedule)
            .filter(
                ReviewSchedule.status == "active",
                ReviewSchedule.next_run_at.isnot(None),
                ReviewSchedule.next_run_at <= now,
            )
            .all()
        )
        run_ids: list[UUID] = []
        for schedule in due:
            run = start_run(db, schedule, "scheduled")
            run_ids.append(run.id)
    finally:
        db.close()

    for run_id in run_ids:
        execute_run(run_id)
    return len(run_ids)


def send_reminder_for_schedule(schedule_id: UUID) -> bool:
    """Scheduler entrypoint: send the T-1 reminder for one schedule (owns its session).

    Idempotent: skips if the schedule is inactive, has no upcoming run, or already
    had a reminder sent for the current cycle. Returns True when a reminder was sent."""
    db = SessionLocal()
    try:
        schedule = db.get(ReviewSchedule, schedule_id)
        if schedule is None or schedule.status != "active" or schedule.next_run_at is None:
            return False
        if schedule.reminder_sent_at is not None:
            return False
        notify_owner_reminder(schedule)
        schedule.reminder_sent_at = _now()
        db.commit()
        crud.create_audit_log(
            db,
            {
                "actor_email": schedule.created_by_email,
                "actor_name": schedule.created_by_name,
                "action": "review_schedule_reminder_sent",
                "source": "scheduled_review",
                "resource": str(schedule.id),
                "details": (
                    f"Reminder sent to {schedule.owner_name} <{schedule.owner_email}> for "
                    f"'{schedule.name}' (starts {schedule.next_run_at:%b %d, %Y})."
                ),
                "status": "success",
            },
        )
        return True
    except Exception:  # pragma: no cover - external integration safety
        logger.warning("Reminder failed for schedule %s", schedule_id, exc_info=True)
        db.rollback()
        return False
    finally:
        db.close()


def send_test_notification(db: Session, schedule: ReviewSchedule, actor: AccessReviewActor) -> dict[str, dict[str, object]]:
    """Send a sample (mock) highlights notification to the owner on demand from the UI."""
    require_admin(actor)
    latest = latest_run(db, schedule.id)
    title = f"[TEST] App review highlights: {schedule.name}"
    intro = (
        "This is a test notification from the IAM Application Review scheduler, "
        "confirming Teams + Outlook delivery to the app owner."
    )
    if latest is not None and latest.status == "completed":
        total = latest.safe_count + latest.flag_count + latest.manual_count
        grouped = _campaign_apps_by_class(latest.campaign_id)
        facts = [
            {"name": "Review", "value": schedule.name},
            {"name": "Cadence", "value": _cadence_label(schedule.cadence)},
            {"name": "Applications reviewed", "value": total},
            {"name": "Safe", "value": latest.safe_count},
            {"name": "Flagged", "value": latest.flag_count},
            {"name": "Needs manual review", "value": latest.manual_count},
        ]
        flagged_names = _names_preview(grouped.get("flag", []))
        if flagged_names:
            facts.append({"name": "Flagged apps", "value": flagged_names})
        manual_names = _names_preview(grouped.get("manual", []))
        if manual_names:
            facts.append({"name": "Apps needing manual review", "value": manual_names})
        cta_url = _campaign_url(latest.campaign_id) if latest.campaign_id else _schedules_url()
    else:
        facts = [
            {"name": "Review", "value": schedule.name},
            {"name": "Cadence", "value": _cadence_label(schedule.cadence)},
            {"name": "Applications", "value": app_count(db, schedule.id)},
            {"name": "Apps", "value": _names_preview([a.display_name for a in schedule_apps(db, schedule.id)]) or "—"},
        ]
        cta_url = _schedules_url()

    results = _send_owner_notification(
        schedule,
        subject=f"[IAM][TEST] Review highlights - {schedule.name}",
        title=title,
        intro=intro,
        facts=facts,
        cta_label="Open scheduled reviews",
        cta_url=cta_url,
    )
    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "review_schedule_test_notification",
            "source": "scheduled_review",
            "resource": str(schedule.id),
            "details": (
                f"Test notification to {schedule.owner_email} "
                f"(teams={results['teams']['ok']}, email={results['email']['ok']})."
            ),
            "status": "success",
        },
    )
    return results
