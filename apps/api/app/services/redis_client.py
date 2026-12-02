from __future__ import annotations

import time

import redis

from app.core.config import get_settings


def get_redis_client() -> redis.Redis:
    settings = get_settings()
    return redis.Redis.from_url(
        settings.REDIS_URL,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
        decode_responses=True,
    )


def check_redis_health() -> tuple[bool, float | None, str]:
    start = time.perf_counter()
    try:
        client = get_redis_client()
        pong = client.ping()
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        if pong:
            return True, latency_ms, "Redis PING succeeded"
        return False, latency_ms, "Redis PING returned falsy response"
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return False, latency_ms, str(exc)
