"""Cron-Scheduler (APScheduler) für wiederkehrende Scrape-Läufe."""
from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

import config

scheduler = AsyncIOScheduler(timezone=config.TIMEZONE)


def job_key(job_id: int) -> str:
    return f"scrapewacht-job-{job_id}"


def validate_cron(expr: str) -> str:
    """Cron-Ausdruck (5 Felder, Minuten-Auflösung) prüfen; leer = manuell."""
    expr = (expr or "").strip()
    if not expr:
        return ""
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("Cron-Ausdruck muss aus 5 Feldern bestehen: Minute Stunde Tag Monat Wochentag (z.B. '0 6 * * *').")
    try:
        CronTrigger.from_crontab(expr, timezone=config.TIMEZONE)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Ungültiger Cron-Ausdruck '{expr}': {exc}") from exc
    return " ".join(parts)


async def _run_scheduled(job_id: int) -> None:
    # Später Import vermeidet Zirkelimporte (runner -> db/scheduler).
    from runner import execute_job

    try:
        await execute_job(job_id, trigger="schedule")
    except Exception as exc:  # Scheduler darf nie sterben
        print(f"[scheduler] Lauf für Job {job_id} fehlgeschlagen: {type(exc).__name__}: {exc}", flush=True)


def sync_job(job: dict) -> None:
    """Zeitplan eines Jobs im Scheduler setzen/entfernen."""
    key = job_key(job["id"])
    existing = scheduler.get_job(key)
    if existing:
        scheduler.remove_job(key)
    cron = (job.get("cron") or "").strip()
    if not cron or not job.get("enabled", True):
        return
    scheduler.add_job(
        _run_scheduled,
        trigger=CronTrigger.from_crontab(cron, timezone=config.TIMEZONE),
        args=[job["id"]],
        id=key,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=300,
    )


def reload_all() -> None:
    import db

    for existing in scheduler.get_jobs():
        scheduler.remove_job(existing.id)
    for job in db.list_jobs():
        sync_job(job)


def start() -> None:
    scheduler.start()
    reload_all()


def stop() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


def next_run_for(job_id: int) -> str | None:
    job = scheduler.get_job(job_key(job_id)) if scheduler.running else None
    if job and job.next_run_time:
        return job.next_run_time.isoformat()
    return None
