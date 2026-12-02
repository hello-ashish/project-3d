from .celery_app import celery_app
from .tasks import ping_task

__all__ = ["celery_app", "ping_task"]
