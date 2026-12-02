from __future__ import annotations

from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from .base import (
    MultipartUploadInit,
    PresignedUploadSpec,
    StorageAdapter,
    StoredObjectInfo,
)


class S3StorageAdapter(StorageAdapter):
    """S3-compatible object storage adapter for production and large/multipart uploads."""

    backend_name = "s3"
    supports_presigned_urls = True

    def __init__(
        self,
        bucket: str,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
    ) -> None:
        if not bucket:
            raise ValueError("STORAGE_S3_BUCKET must be configured when using the s3 backend.")
        self.bucket = bucket
        self.endpoint_url = endpoint_url or None
        self.region = region

        client_kwargs: dict[str, Any] = {
            "region_name": region,
            "config": Config(signature_version="s3v4"),
        }
        if self.endpoint_url:
            client_kwargs["endpoint_url"] = self.endpoint_url
        if access_key_id and secret_access_key:
            client_kwargs["aws_access_key_id"] = access_key_id
            client_kwargs["aws_secret_access_key"] = secret_access_key

        self._client = boto3.client("s3", **client_kwargs)

    @staticmethod
    def _clean_key(key: str) -> str:
        clean = key.lstrip("/")
        if not clean:
            raise ValueError("Storage key must not be empty.")
        return clean

    def put_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> StoredObjectInfo:
        clean_key = self._clean_key(key)
        self._client.put_object(
            Bucket=self.bucket,
            Key=clean_key,
            Body=data,
            ContentType=content_type,
        )
        return StoredObjectInfo(
            backend=self.backend_name,
            key=clean_key,
            byte_size=len(data),
            uri=self.get_uri(clean_key),
        )

    def get_bytes(self, key: str) -> bytes:
        clean_key = self._clean_key(key)
        try:
            response = self._client.get_object(Bucket=self.bucket, Key=clean_key)
            return response["Body"].read()
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in ("NoSuchKey", "404"):
                raise FileNotFoundError(f"Object not found in S3 storage: {clean_key}") from exc
            raise

    def exists(self, key: str) -> bool:
        clean_key = self._clean_key(key)
        try:
            self._client.head_object(Bucket=self.bucket, Key=clean_key)
            return True
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in ("404", "NoSuchKey"):
                return False
            raise

    def delete(self, key: str) -> bool:
        clean_key = self._clean_key(key)
        existed = self.exists(clean_key)
        if existed:
            self._client.delete_object(Bucket=self.bucket, Key=clean_key)
        return existed

    def get_uri(self, key: str) -> str:
        return f"s3://{self.bucket}/{self._clean_key(key)}"

    def health_check(self) -> tuple[bool, str]:
        try:
            self._client.head_bucket(Bucket=self.bucket)
            return True, f"S3 bucket reachable: {self.bucket}"
        except (BotoCoreError, ClientError) as exc:
            return False, f"S3 storage error: {exc}"

    def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str = "application/octet-stream",
        expires_in_seconds: int = 900,
    ) -> PresignedUploadSpec:
        clean_key = self._clean_key(key)
        url = self._client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": clean_key,
                "ContentType": content_type,
            },
            ExpiresIn=expires_in_seconds,
        )
        return PresignedUploadSpec(
            backend=self.backend_name,
            key=clean_key,
            upload_url=url,
            method="PUT",
            headers={"Content-Type": content_type},
            expires_in_seconds=expires_in_seconds,
        )

    def generate_presigned_download_url(
        self,
        key: str,
        expires_in_seconds: int = 900,
    ) -> str:
        clean_key = self._clean_key(key)
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": clean_key},
            ExpiresIn=expires_in_seconds,
        )

    def initiate_multipart_upload(
        self,
        key: str,
        content_type: str = "application/octet-stream",
    ) -> MultipartUploadInit:
        clean_key = self._clean_key(key)
        resp = self._client.create_multipart_upload(
            Bucket=self.bucket,
            Key=clean_key,
            ContentType=content_type,
        )
        return MultipartUploadInit(
            backend=self.backend_name,
            key=clean_key,
            upload_id=resp["UploadId"],
        )
