from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .base import StorageAdapter, StoredObjectInfo


class LocalStorageAdapter(StorageAdapter):
    """Local filesystem storage adapter for development environments."""

    backend_name = "local"

    def __init__(self, root_dir: str | Path) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_key(self, key: str) -> Path:
        clean_key = key.lstrip("/")
        if not clean_key:
            raise ValueError("Storage key must not be empty.")
        target = (self.root / clean_key).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"Storage key escapes configured root directory: {key}")
        return target

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> StoredObjectInfo:
        target = self._resolve_key(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, target)
        return StoredObjectInfo(
            backend=self.backend_name,
            key=key,
            byte_size=len(data),
            uri=self.get_uri(key),
        )

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve_key(key)
        if not target.is_file():
            raise FileNotFoundError(f"Object not found in local storage: {key}")
        return target.read_bytes()

    def exists(self, key: str) -> bool:
        return self._resolve_key(key).is_file()

    def delete(self, key: str) -> bool:
        target = self._resolve_key(key)
        if target.is_file():
            target.unlink()
            return True
        return False

    def get_uri(self, key: str) -> str:
        return f"local://{key.lstrip('/')}"

    def health_check(self) -> tuple[bool, str]:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            probe = self.root / ".stark_health_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return True, f"Writable local root at {self.root}"
        except OSError as exc:
            return False, f"Local storage error: {exc}"
