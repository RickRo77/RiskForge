"""Shared storage abstraction with MinIO S3 backend and local filesystem fallback."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Protocol


class StorageBackend(Protocol):
    def put_json(self, key: str, value: dict) -> None: ...
    def get_json(self, key: str) -> dict: ...
    def exists(self, key: str) -> bool: ...
    def list_keys(self, prefix: str) -> list[str]: ...


class FileStorage:
    """Local filesystem storage backend for offline tests and single-host runs."""

    def __init__(self, root: str | Path = ".riskforge-data") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put_json(self, key: str, value: dict) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def get_json(self, key: str) -> dict:
        path = self.root / key
        if not path.exists():
            raise KeyError(key)
        return json.loads(path.read_text(encoding="utf-8"))

    def exists(self, key: str) -> bool:
        return (self.root / key).exists()

    def list_keys(self, prefix: str) -> list[str]:
        base = self.root
        results: list[str] = []
        for path in base.rglob("*.json"):
            rel = path.relative_to(base).as_posix()
            if rel.startswith(prefix):
                results.append(rel)
        return sorted(results)


class MinioStorage:
    """S3-compatible MinIO object storage backend shared by coordinator, workers, and analyzer."""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str = "riskforge",
        secure: bool = False,
    ) -> None:
        from minio import Minio

        self.bucket = bucket
        self.client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self._bucket_ready = False

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        self._bucket_ready = True

    def put_json(self, key: str, value: dict) -> None:
        self._ensure_bucket()
        payload = json.dumps(value).encode("utf-8")
        self.client.put_object(
            self.bucket,
            key,
            io.BytesIO(payload),
            length=len(payload),
            content_type="application/json",
        )

    def get_json(self, key: str) -> dict:
        from minio.error import S3Error

        self._ensure_bucket()
        try:
            response = self.client.get_object(self.bucket, key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                raise KeyError(key) from exc
            raise
        try:
            return json.loads(response.read().decode("utf-8"))
        finally:
            response.close()
            response.release_conn()

    def exists(self, key: str) -> bool:
        from minio.error import S3Error

        self._ensure_bucket()
        try:
            self.client.stat_object(self.bucket, key)
            return True
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                return False
            raise

    def list_keys(self, prefix: str) -> list[str]:
        self._ensure_bucket()
        return sorted(obj.object_name for obj in self.client.list_objects(self.bucket, prefix=prefix, recursive=True))


def get_storage_from_env() -> FileStorage | MinioStorage:
    endpoint = os.getenv("MINIO_ENDPOINT", "").strip()
    if endpoint:
        return MinioStorage(
            endpoint=endpoint,
            access_key=os.getenv("MINIO_ACCESS_KEY", "riskforge"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "riskforge-local-password"),
            bucket=os.getenv("MINIO_BUCKET", "riskforge"),
            secure=os.getenv("MINIO_SECURE", "false").lower() in ("1", "true", "yes"),
        )
    return FileStorage(os.getenv("RISKFORGE_DATA_DIR", ".riskforge-data"))
