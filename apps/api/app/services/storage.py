from __future__ import annotations

import time
from functools import lru_cache

from stark_storage import StorageAdapter, create_storage_adapter

from app.core.config import get_settings


@lru_cache
def get_storage_adapter() -> StorageAdapter:
    settings = get_settings()
    return create_storage_adapter(
        settings.STORAGE_BACKEND,
        local_root=settings.STORAGE_LOCAL_ROOT,
        s3_bucket=settings.STORAGE_S3_BUCKET,
        s3_endpoint=settings.STORAGE_S3_ENDPOINT,
        s3_region=settings.STORAGE_S3_REGION,
        s3_access_key_id=settings.STORAGE_S3_ACCESS_KEY_ID,
        s3_secret_access_key=settings.STORAGE_S3_SECRET_ACCESS_KEY,
    )


def check_storage_health() -> tuple[bool, float | None, str]:
    start = time.perf_counter()
    try:
        adapter = get_storage_adapter()
        ok, detail = adapter.health_check()
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return ok, latency_ms, f"[{adapter.backend_name}] {detail}"
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return False, latency_ms, str(exc)
