"""Private S3-compatible object storage abstraction (MinIO locally, AWS S3 in production)."""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any, Protocol

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("app.business.storage")


class StorageError(Exception):
    """Raised when object storage operations fail."""


class ObjectStorageBackend(Protocol):
    def put_object(self, *, key: str, data: bytes, content_type: str) -> None: ...

    def get_object(self, *, key: str) -> bytes: ...

    def delete_object(self, *, key: str) -> None: ...

    def generate_presigned_get_url(self, *, key: str, expires_in: int) -> str | None: ...


class S3ObjectStorage:
    """Private S3/MinIO backend using boto3 — never enables public-read ACLs."""

    def __init__(self) -> None:
        settings = get_settings()
        secret = (
            settings.s3_secret_access_key.get_secret_value()
            if settings.s3_secret_access_key
            else None
        )
        self._bucket = settings.s3_bucket_name
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url or None,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id or None,
            aws_secret_access_key=secret,
            config=BotoConfig(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=15,
                retries={"max_attempts": 2},
            ),
        )
        self._bucket_checked = False

    def _ensure_bucket(self) -> None:
        if self._bucket_checked:
            return
        try:
            self._client.head_bucket(Bucket=self._bucket)
            self._bucket_checked = True
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in ("404", "NoSuchBucket"):
                self._client.create_bucket(Bucket=self._bucket)
                self._bucket_checked = True
                logger.info("s3_private_bucket_created", bucket=self._bucket)
            else:
                raise StorageError("Unable to verify object storage bucket.") from exc
        except Exception as exc:
            raise StorageError("Object storage is temporarily unavailable.") from exc

    def put_object(self, *, key: str, data: bytes, content_type: str) -> None:
        self._ensure_bucket()
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                ACL="private",
            )
        except Exception as exc:
            logger.warning("s3_put_failed", exc_type=type(exc).__name__)
            raise StorageError("Failed to persist uploaded file.") from exc

    def get_object(self, *, key: str) -> bytes:
        self._ensure_bucket()
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            return bytes(resp["Body"].read())
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise StorageError("Failed to retrieve file from storage.") from exc
        except Exception as exc:
            raise StorageError("Failed to retrieve file from storage.") from exc

    def delete_object(self, *, key: str) -> None:
        self._ensure_bucket()
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            logger.warning("s3_delete_failed", exc_type=type(exc).__name__)

    def generate_presigned_get_url(self, *, key: str, expires_in: int) -> str | None:
        self._ensure_bucket()
        try:
            url: str = self._client.generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self._bucket, "Key": key},
                ExpiresIn=expires_in,
            )
            return url
        except Exception:
            return None


def build_logo_storage_key(tenant_id: uuid.UUID, extension: str) -> str:
    ext = extension.lower().lstrip(".")
    return f"tenants/{tenant_id}/branding/logo/{uuid.uuid4()}.{ext}"


def build_document_storage_key(tenant_id: uuid.UUID, document_type: str, extension: str) -> str:
    safe_type = "".join(ch for ch in document_type.lower() if ch.isalnum() or ch == "_")[:64]
    ext = extension.lower().lstrip(".")
    return f"tenants/{tenant_id}/documents/{safe_type}/{uuid.uuid4()}.{ext}"


def assert_key_belongs_to_tenant(storage_key: str, tenant_id: uuid.UUID) -> None:
    """Defense-in-depth prefix guard preventing cross-tenant storage reads."""
    expected_prefix = f"tenants/{tenant_id}/"
    if not storage_key.startswith(expected_prefix) or ".." in storage_key:
        raise StorageError("Storage key does not belong to the authorized tenant.")


@lru_cache(maxsize=1)
def get_object_storage() -> ObjectStorageBackend:
    return S3ObjectStorage()
