# scheduler.py
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import asyncio
import logging

logger = logging.getLogger(__name__)
_scheduler = BackgroundScheduler()


def _run_daily_job():
    """Triggered by scheduler - runs a daily scrape based on saved settings."""
    from database import get_db, ScrapeJob, Settings
    from scraper import run_scrape_job

    db = get_db()
    s = db.query(Settings).first()
    db.close()

    if not s or not s.apify_token:
        logger.warning("Scheduler: No Apify token, skipping daily run")
        return

    # Default daily searches - can be made configurable
    searches = [
        ("Zürich", "Restaurant"),
        ("Bern", "Zahnarzt"),
        ("Geneva", "Hotel"),
        ("Basel", "Anwalt"),
        ("Lugano", "Immobilien"),
    ]

    db = get_db()
    for city, niche in searches:
        job = ScrapeJob(city=city, niche=niche, max_results=50, auto_send=False, status="queued")
        db.add(job)
    db.commit()
    jobs = db.query(ScrapeJob).filter(ScrapeJob.status == "queued").all()
    job_ids = [j.id for j in jobs[-len(searches):]]
    db.close()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        for job_id in job_ids:
            loop.run_until_complete(run_scrape_job(job_id))
    finally:
        loop.close()


def start_scheduler():
    from database import get_db, Settings
    db = get_db()
    s = db.query(Settings).first()
    hour = s.schedule_hour if s else 9
    db.close()

    _scheduler.add_job(
        _run_daily_job,
        CronTrigger(hour=hour, minute=0),
        id="daily_scrape",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(f"Scheduler started — daily scrape at {hour}:00 UTC")


def stop_scheduler():
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
