from __future__ import annotations

import logging
import socket
from datetime import datetime, timezone
from typing import Any

from celery import Task

from .celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="tasks.diagnostics.ping", bind=True)
def ping_task(self: Task, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Diagnostic Celery task verifying independent worker queue execution."""
    executed_at = datetime.now(timezone.utc).isoformat()
    worker_host = socket.gethostname()
    logger.info(
        "Executing tasks.diagnostics.ping task_id=%s worker=%s",
        self.request.id,
        worker_host,
    )
    return {
        "status": "ok",
        "taskName": "tasks.diagnostics.ping",
        "taskId": self.request.id,
        "workerHost": worker_host,
        "executedAt": executed_at,
        "payload": payload or {},
    }


@celery_app.task(name="tasks.diagnostics.capabilities", bind=True)
def refresh_capabilities_task(self: Task) -> dict[str, Any]:
    """Refresh cached worker reconstruction/GPU capabilities in Redis on demand."""
    from .reconstruction_tasks import refresh_worker_capabilities

    caps = refresh_worker_capabilities()
    return {
        "status": "ok" if caps is not None else "unavailable",
        "taskName": "tasks.diagnostics.capabilities",
        "taskId": self.request.id,
        "workerHost": socket.gethostname(),
        "executedAt": datetime.now(timezone.utc).isoformat(),
        "capabilities": caps,
    }
