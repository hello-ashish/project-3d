from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import AppError
from app.services.redis_client import get_redis_client

logger = logging.getLogger(__name__)

_memory_lock = threading.Lock()
_memory_buckets: dict[str, deque[float]] = defaultdict(deque)


def _check_memory_rate_limit(key: str, max_attempts: int, window_seconds: int) -> None:
    now = time.time()
    cutoff = now - window_seconds
    with _memory_lock:
        bucket = _memory_buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_attempts:
            raise AppError(
                "Too many requests. Please wait before trying again.",
                code="RATE_LIMITED",
                status_code=429,
                details={"retryAfterSeconds": window_seconds},
            )
        bucket.append(now)


def enforce_auth_rate_limit(request: Request, scope: str) -> None:
    """Enforce rate limiting on sensitive auth endpoints via Redis (with in-memory fallback)."""
    settings = get_settings()
    if settings.ENVIRONMENT == "test":
        return

    client_ip = request.client.host if request.client else "unknown"
    key = f"rl:auth:{scope}:{client_ip}"
    max_attempts = settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS
    window_seconds = settings.AUTH_RATE_LIMIT_WINDOW_SECONDS

    try:
        client = get_redis_client()
        count = client.incr(key)
        if count == 1:
            client.expire(key, window_seconds)
        if count > max_attempts:
            ttl = client.ttl(key)
            raise AppError(
                "Too many authentication attempts. Please try again shortly.",
                code="RATE_LIMITED",
                status_code=429,
                details={"retryAfterSeconds": max(1, int(ttl if ttl and ttl > 0 else window_seconds))},
            )
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Redis rate limiter fallback to memory for %s: %s", key, exc)
        _check_memory_rate_limit(key, max_attempts, window_seconds)
