from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "tiktok_affiliate",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    task_always_eager=settings.celery_task_always_eager,
    timezone="UTC",
    enable_utc=True,
    # Task routing and retry policies
    task_routes={
        "gmail.ingest_history": {"queue": "gmail"},
        "workflow.classify_thread": {"queue": "classification"},
        "followups.send_due": {"queue": "followups"},
    },
    task_default_retry_delay=60,
    task_max_retries=3,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
    # Beat schedule for periodic tasks
    beat_schedule={
        "send-due-followups": {
            "task": "followups.send_due",
            "schedule": 300.0,  # Every 5 minutes
            "options": {"queue": "followups"},
        },
        "cleanup-stale-jobs": {
            "task": "system.cleanup_stale_jobs",
            "schedule": crontab(hour=2, minute=0),  # Daily at 2 AM UTC
            "options": {"queue": "system"},
        },
    },
)
