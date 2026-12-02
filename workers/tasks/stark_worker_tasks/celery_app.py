from __future__ import annotations

from celery import Celery
from kombu import Queue

from .config import get_worker_settings

settings = get_worker_settings()

celery_app = Celery(
    "stark_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "stark_worker_tasks.tasks",
        "stark_worker_tasks.reconstruction_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_default_queue="tasks",
    task_queues=(
        Queue("tasks"),
        Queue("reconstruction"),
        Queue("ai"),
    ),
    task_routes={
        "tasks.diagnostics.*": {"queue": "tasks"},
        "reconstruction.*": {"queue": "reconstruction"},
        "ai.*": {"queue": "ai"},
    },
)
