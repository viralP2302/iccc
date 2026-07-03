from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from uuid import UUID

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.jobstores.base import JobLookupError
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import SessionLocal, engine
from app.models import CostSyncLog, ReviewSchedule
from app.services import review_schedule_service
from app.services.azure_cost_service import run_cost_sync
from app.services.cost_anomaly_service import detect_and_alert as detect_cost_anomaly


logger = logging.getLogger(__name__)


def _build_scheduler() -> AsyncIOScheduler:
    """AsyncIOScheduler with a persistent Postgres jobstore so schedules fire at
    their exact next_run_at (no hourly polling) and survive restarts.

    Falls back to an in-memory jobstore if the DB-backed store can't initialise."""
    executors = {
        "default": ThreadPoolExecutor(5),
        "threadpool": ThreadPoolExecutor(10),
    }
    try:
        jobstores = {"default": SQLAlchemyJobStore(engine=engine)}
        return AsyncIOScheduler(jobstores=jobstores, executors=executors, timezone="UTC")
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Falling back to in-memory jobstore: %s", exc)
        return AsyncIOScheduler(jobstores={"default": MemoryJobStore()}, executors=executors, timezone="UTC")


cost_scheduler = _build_scheduler()


# --------------------------------------------------------------------------- #
# Azure cost sync (unchanged cadence, now off the event loop)
# --------------------------------------------------------------------------- #
def _run_cost_sync_job(triggered_by: str) -> None:
    db = SessionLocal()
    try:
        if triggered_by == "startup":
            latest_completed = (
                db.query(CostSyncLog)
                .filter(CostSyncLog.status == "completed", CostSyncLog.completed_at.isnot(None))
                .order_by(CostSyncLog.completed_at.desc())
                .first()
            )
            if latest_completed and latest_completed.completed_at:
                fresh_window = timedelta(hours=max(settings.cost_sync_interval_hours, 0.1))
                if datetime.utcnow() - latest_completed.completed_at < fresh_window:
                    logger.info("Skipping startup Azure cost sync because a fresh sync already exists.")
                    return
        run_cost_sync(db, triggered_by=triggered_by)
        # Fresh snapshot + history are now in place; check for a spend spike and
        # alert (fail-soft — a detection error must not fail the sync).
        try:
            detect_cost_anomaly(db, triggered_by=triggered_by)
        except Exception:  # pragma: no cover - alerting is best-effort
            logger.warning("Cost anomaly detection failed after %s sync", triggered_by, exc_info=True)
    except Exception as exc:  # scheduler safety: never bring down API process
        logger.warning("Azure cost sync failed during %s run: %s", triggered_by, exc)
    finally:
        db.close()


async def _run_startup_sync() -> None:
    await asyncio.to_thread(_run_cost_sync_job, "startup")


# --------------------------------------------------------------------------- #
# Per-schedule review jobs (event-driven, exact time)
# --------------------------------------------------------------------------- #
def _run_job_id(schedule_id) -> str:
    return f"review-run:{schedule_id}"


def _reminder_job_id(schedule_id) -> str:
    return f"review-reminder:{schedule_id}"


def run_scheduled_review_job(schedule_id: str) -> None:
    """Fire a due schedule: build its campaign, classify, notify owner, then
    re-register the next occurrence. Runs on the threadpool executor."""
    try:
        sid = UUID(str(schedule_id))
    except (ValueError, TypeError):
        logger.warning("Invalid schedule id for run job: %s", schedule_id)
        return
    db = SessionLocal()
    try:
        schedule = db.get(ReviewSchedule, sid)
        if schedule is None or schedule.status != "active":
            return
        run = review_schedule_service.start_run(db, schedule, "scheduled")
        run_id = run.id
    except Exception:  # pragma: no cover - external integration safety
        logger.warning("Failed to start scheduled run for %s", schedule_id, exc_info=True)
        db.close()
        return
    finally:
        db.close()

    review_schedule_service.execute_run(run_id)
    # execute_run advanced next_run_at (or completed a one-time) — re-sync triggers.
    sync_schedule_jobs(schedule_id)


def run_manual_review_job(run_id, schedule_id: str) -> None:
    """Execute a manual "Run now" run, then re-arm the schedule's future trigger.

    execute_run advances next_run_at when the schedule was overdue, so after a
    manual run we must re-sync jobs (mirrors the scheduled path) so the next
    occurrence is registered and the Overdue state clears."""
    try:
        rid = UUID(str(run_id))
    except (ValueError, TypeError):
        logger.warning("Invalid run id for manual run job: %s", run_id)
        return
    review_schedule_service.execute_run(rid)
    sync_schedule_jobs(str(schedule_id))


def send_schedule_reminder_job(schedule_id: str) -> None:
    try:
        sid = UUID(str(schedule_id))
    except (ValueError, TypeError):
        return
    review_schedule_service.send_reminder_for_schedule(sid)


def _remove_job(job_id: str) -> None:
    try:
        cost_scheduler.remove_job(job_id)
    except JobLookupError:
        pass


def remove_schedule_jobs(schedule_id: str) -> None:
    _remove_job(_run_job_id(schedule_id))
    _remove_job(_reminder_job_id(schedule_id))


def sync_schedule_jobs(schedule_id: str) -> None:
    """(Re)register the run + reminder triggers for one schedule from DB state.

    Safe to call from the API process on every create/update/delete and from the
    run job after it advances the cadence. Idempotent (replace_existing)."""
    run_id = _run_job_id(schedule_id)
    reminder_id = _reminder_job_id(schedule_id)
    db = SessionLocal()
    try:
        try:
            sid = UUID(str(schedule_id))
        except (ValueError, TypeError):
            return
        schedule = db.get(ReviewSchedule, sid)
        if schedule is None or schedule.status != "active" or schedule.next_run_at is None:
            remove_schedule_jobs(schedule_id)
            return

        next_run = schedule.next_run_at
        # Only arm a *future* run. If next_run_at is already in the past (the
        # service was down at the scheduled time), we intentionally do NOT
        # auto-fire it. The schedule is shown as "Overdue" in the UI and the admin
        # triggers it explicitly with "Run now" - no surprise runs on boot.
        if next_run > datetime.utcnow():
            cost_scheduler.add_job(
                run_scheduled_review_job,
                "date",
                run_date=next_run,
                args=[str(schedule_id)],
                id=run_id,
                executor="threadpool",
                misfire_grace_time=300,
                coalesce=True,
                replace_existing=True,
            )
        else:
            _remove_job(run_id)

        reminder_at = next_run - review_schedule_service.REMINDER_LEAD
        if reminder_at > datetime.utcnow() and schedule.reminder_sent_at is None:
            cost_scheduler.add_job(
                send_schedule_reminder_job,
                "date",
                run_date=reminder_at,
                args=[str(schedule_id)],
                id=reminder_id,
                executor="threadpool",
                misfire_grace_time=6 * 3600,
                coalesce=True,
                replace_existing=True,
            )
        else:
            _remove_job(reminder_id)
    except Exception:  # pragma: no cover - defensive
        logger.warning("Failed to sync jobs for schedule %s", schedule_id, exc_info=True)
    finally:
        db.close()


def reconcile_all_schedules() -> None:
    """On startup, make the jobstore match the DB: register jobs for every active
    schedule with a future/overdue run. Overdue jobs fire immediately (misfire grace)."""
    db = SessionLocal()
    try:
        schedules = (
            db.query(ReviewSchedule)
            .filter(ReviewSchedule.status == "active", ReviewSchedule.next_run_at.isnot(None))
            .all()
        )
        ids = [str(s.id) for s in schedules]
    except Exception:  # pragma: no cover - defensive
        logger.warning("Schedule reconcile query failed", exc_info=True)
        return
    finally:
        db.close()

    for schedule_id in ids:
        sync_schedule_jobs(schedule_id)
    if ids:
        logger.info("Reconciled %s active review schedule(s) into the jobstore.", len(ids))


def start_scheduler() -> None:
    cost_scheduler.add_job(
        _run_cost_sync_job,
        "interval",
        hours=settings.cost_sync_interval_hours,
        args=["scheduler"],
        id="sync_azure_costs",
        executor="threadpool",
        misfire_grace_time=300,
        max_instances=1,
        replace_existing=True,
    )
    if not cost_scheduler.running:
        cost_scheduler.start()

    # DB is the source of truth for review schedules: rebuild triggers on boot.
    try:
        reconcile_all_schedules()
    except Exception:  # pragma: no cover - defensive
        logger.warning("Schedule reconcile failed on startup", exc_info=True)

    loop = asyncio.get_event_loop()
    loop.call_later(30, lambda: asyncio.create_task(_run_startup_sync()))


def stop_scheduler() -> None:
    if cost_scheduler.running:
        cost_scheduler.shutdown(wait=False)
