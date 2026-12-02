from __future__ import annotations

from pathlib import Path

from .base import StorageAdapter
from .local import LocalStorageAdapter
from .s3 import S3StorageAdapter


def create_storage_adapter(
    backend: str,
    *,
    local_root: str | Path = "./storage_data",
    s3_bucket: str = "",
    s3_endpoint: str | None = None,
    s3_region: str = "us-east-1",
    s3_access_key_id: str | None = None,
    s3_secret_access_key: str | None = None,
) -> StorageAdapter:
    normalized = backend.strip().lower()
    if normalized == "local":
        return LocalStorageAdapter(root_dir=local_root)
    if normalized == "s3":
        return S3StorageAdapter(
            bucket=s3_bucket,
            endpoint_url=s3_endpoint or None,
            region=s3_region,
            access_key_id=s3_access_key_id or None,
            secret_access_key=s3_secret_access_key or None,
        )
    raise ValueError(f"Unsupported storage backend: {backend!r}")
