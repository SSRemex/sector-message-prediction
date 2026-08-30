"""APScheduler jobs for periodic collection."""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from models.database import SessionLocal
from services.news_collector.registry import ALL_COLLECTORS, run_collector
from services import sector_data

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _run_tier(tier: str) -> None:
    db = SessionLocal()
    try:
        for c in ALL_COLLECTORS:
            if c.tier == tier:
                run_collector(db, c)
    except Exception:
        logger.exception("Scheduled run failed for tier %s", tier)
    finally:
        db.close()


def _refresh_sectors() -> None:
    if not sector_data.start_background_refresh():
        logger.debug("Scheduled sector refresh skipped (already running or cooldown)")


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(_run_tier, "interval", minutes=15, args=["P0"], id="p0", replace_existing=True)
    scheduler.add_job(_run_tier, "interval", minutes=30, args=["P1"], id="p1", replace_existing=True)
    scheduler.add_job(_run_tier, "interval", minutes=120, args=["P2"], id="p2", replace_existing=True)
    scheduler.add_job(_refresh_sectors, "interval", minutes=30, id="sectors", replace_existing=True)
    scheduler.start()
    logger.info("Scheduler started")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
