from __future__ import annotations

import time
from functools import lru_cache

from celery import Celery

from app.core.config import get_settings


@lru_cache
def get_celery_client() -> Celery:
    settings = get_settings()
    client = Celery(
        "stark_api_dispatch",
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
    )
    client.conf.update(
        broker_connection_retry_on_startup=False,
        result_expires=3600,
    )
    return client


def check_worker_health() -> tuple[str, float | None, str]:
    start = time.perf_counter()
    try:
        client = get_celery_client()
        replies = client.control.inspect(timeout=0.35).ping()
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        if replies:
            workers = ", ".join(sorted(replies.keys()))
            return "healthy", latency_ms, f"Active worker(s): {workers}"
        return "degraded", latency_ms, "No active Celery workers responded to ping"
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return "degraded", latency_ms, f"Worker inspection unavailable: {exc}"
