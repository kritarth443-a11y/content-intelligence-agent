from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from app.infrastructure.storage.base import (
    StorageBackend,
    StorageConfigurationError,
    StoredObjectMetadata,
)
from app.infrastructure.storage.keys import validate_storage_key


@dataclass(frozen=True, slots=True)
class S3StorageConfig:
    """Environment-driven S3 / Cloudflare R2 configuration without hardcoded secrets."""

    bucket: str
    region: str = "auto"
    endpoint_url: str | None = None
    access_key_id: str | None = None
    secret_access_key: str | None = None

    def validate(self) -> None:
        if not self.bucket or not self.bucket.strip():
            raise StorageConfigurationError("S3_BUCKET is required when STORAGE_BACKEND=s3.")
        if not self.access_key_id or not self.secret_access_key:
            raise StorageConfigurationError(
                "S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required when STORAGE_BACKEND=s3."
            )


class S3StorageBackend(StorageBackend):
    """S3 / Cloudflare R2 adapter seam; requires explicit cloud SDK activation in later phases."""

    def __init__(self, config: S3StorageConfig) -> None:
        config.validate()
        self._config = config

    @property
    def config(self) -> S3StorageConfig:
        return self._config

    def _require_client(self) -> None:
        raise StorageConfigurationError(
            "S3StorageBackend object transport requires installing an S3 client library (e.g. boto3/aioboto3) when cloud object storage is enabled."
        )

    async def put_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        content_type: str | None = None,
    ) -> StoredObjectMetadata:
        validate_storage_key(key)
        self._require_client()
        raise AssertionError("unreachable")

    async def open_read(self, key: str, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        validate_storage_key(key)
        self._require_client()
        if False:  # pragma: no cover
            yield b""

    async def exists(self, key: str) -> bool:
        validate_storage_key(key)
        self._require_client()
        return False

    async def get_metadata(self, key: str) -> StoredObjectMetadata:
        validate_storage_key(key)
        self._require_client()
        raise AssertionError("unreachable")

    async def delete(self, key: str) -> None:
        validate_storage_key(key)
        self._require_client()

    async def stage_to_local_file(self, key: str, dest_path: Path) -> Path:
        validate_storage_key(key)
        self._require_client()
        return dest_path
