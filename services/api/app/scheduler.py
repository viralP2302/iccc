from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.database import SessionLocal
from app.models import CostSyncLog
from app.services.azure_cost_service import run_cost_sync


logger = logging.getLogger(__name__)
cost_scheduler = AsyncIOScheduler()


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
    except Exception as exc:  # scheduler safety: never bring down API process
        logger.warning("Azure cost sync failed during %s run: %s", triggered_by, exc)
    finally:
        db.close()


async def _run_startup_sync() -> None:
    await asyncio.to_thread(_run_cost_sync_job, "startup")


def start_scheduler() -> None:
    if not cost_scheduler.get_job("sync_azure_costs"):
        cost_scheduler.add_job(
            _run_cost_sync_job,
            "interval",
            hours=settings.cost_sync_interval_hours,
            args=["scheduler"],
            id="sync_azure_costs",
            misfire_grace_time=300,
            max_instances=1,
            replace_existing=True,
        )
    if not cost_scheduler.running:
        cost_scheduler.start()
    loop = asyncio.get_event_loop()
    loop.call_later(30, lambda: asyncio.create_task(_run_startup_sync()))


def stop_scheduler() -> None:
    if cost_scheduler.running:
        cost_scheduler.shutdown(wait=False)
