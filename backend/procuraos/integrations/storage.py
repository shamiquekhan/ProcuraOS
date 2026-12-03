"""Object storage abstraction.

Local filesystem for development; S3-compatible for deployment. Keys are
organisation-scoped and generated server-side, so a client can never choose a
path that escapes the root or collides with another tenant.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..core.config import get_settings
from ..core.errors import NotFound, UploadTooLarge


@dataclass(frozen=True, slots=True)
class StoredObject:
    object_key: str
    sha256: str
    size_bytes: int


class ObjectStore(Protocol):
    def put(self, *, organization_id: uuid.UUID, data: bytes, filename: str) -> StoredObject: ...
    def get(self, object_key: str) -> bytes: ...
    def delete(self, object_key: str) -> None: ...


class LocalObjectStore:
    def __init__(self, root: str | None = None) -> None:
        settings = get_settings()
        self.root = Path(root or settings.storage_local_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if not str(candidate).startswith(str(self.root) + os.sep):
            raise NotFound("object key escapes the storage root")
        return candidate

    def put(self, *, organization_id: uuid.UUID, data: bytes, filename: str) -> StoredObject:
        settings = get_settings()
        if len(data) > settings.max_upload_bytes:
            raise UploadTooLarge(
                f"upload exceeds the {settings.max_upload_bytes} byte limit"
            )
        digest = hashlib.sha256(data).hexdigest()
        safe_name = "".join(
            ch for ch in Path(filename).name if ch.isalnum() or ch in "._-"
        )[:120]
        key = f"{organization_id}/{uuid.uuid4().hex}/{safe_name}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return StoredObject(object_key=key, sha256=digest, size_bytes=len(data))

    def get(self, object_key: str) -> bytes:
        path = self._path(object_key)
        if not path.exists():
            raise NotFound("document body not found in storage")
        return path.read_bytes()

    def delete(self, object_key: str) -> None:
        path = self._path(object_key)
        if path.exists():
            path.unlink()


class S3ObjectStore:
    """Minimal S3 adapter. Imported lazily so boto3 is optional in development."""

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.storage_s3_bucket:
            raise RuntimeError("PROCURAOS_STORAGE_S3_BUCKET is not configured")
        import boto3  # type: ignore[import-not-found]

        self._bucket = settings.storage_s3_bucket
        self._client = boto3.client("s3")

    def put(self, *, organization_id: uuid.UUID, data: bytes, filename: str) -> StoredObject:
        digest = hashlib.sha256(data).hexdigest()
        safe_name = "".join(
            ch for ch in Path(filename).name if ch.isalnum() or ch in "._-"
        )[:120]
        key = f"{organization_id}/{uuid.uuid4().hex}/{safe_name}"
        self._client.put_object(
            Bucket=self._bucket, Key=key, Body=data, ServerSideEncryption="AES256"
        )
        return StoredObject(object_key=key, sha256=digest, size_bytes=len(data))

    def get(self, object_key: str) -> bytes:
        try:
            obj = self._client.get_object(Bucket=self._bucket, Key=object_key)
        except Exception as exc:  # pragma: no cover - provider specific
            raise NotFound("document body not found in storage") from exc
        return obj["Body"].read()

    def delete(self, object_key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=object_key)


_store: ObjectStore | None = None


def get_store() -> ObjectStore:
    global _store
    if _store is None:
        settings = get_settings()
        _store = S3ObjectStore() if settings.storage_backend == "s3" else LocalObjectStore()
    return _store


def reset_store(store: ObjectStore | None = None) -> None:
    global _store
    _store = store
