from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class StoredObjectInfo:
    backend: str
    key: str
    byte_size: int
    uri: str


@dataclass(frozen=True)
class PresignedUploadSpec:
    backend: str
    key: str
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_in_seconds: int


@dataclass(frozen=True)
class MultipartUploadInit:
    backend: str
    key: str
    upload_id: str


class StorageAdapter(ABC):
    """Abstract storage adapter interface supporting local disk and S3-compatible object storage."""

    backend_name: str
    supports_presigned_urls: bool = False

    @abstractmethod
    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> StoredObjectInfo:
        """Persist raw bytes at the logical object key."""

    @abstractmethod
    def get_bytes(self, key: str) -> bytes:
        """Retrieve raw bytes for the logical object key."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Check whether an object exists at the given key."""

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Delete an object by key. Returns True if deleted, False if absent."""

    @abstractmethod
    def get_uri(self, key: str) -> str:
        """Return a canonical storage URI for the object key."""

    @abstractmethod
    def health_check(self) -> tuple[bool, str]:
        """Verify storage backend availability and permissions."""

    def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        expires_in_seconds: int = 900,
    ) -> PresignedUploadSpec:
        raise NotImplementedError(f"{self.backend_name} adapter does not support pre-signed URLs.")

    def generate_presigned_download_url(
        self,
        key: str,
        expires_in_seconds: int = 900,
    ) -> str:
        raise NotImplementedError(f"{self.backend_name} adapter does not support pre-signed URLs.")

    def initiate_multipart_upload(
        self,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> MultipartUploadInit:
        raise NotImplementedError(f"{self.backend_name} adapter does not support multipart uploads.")
