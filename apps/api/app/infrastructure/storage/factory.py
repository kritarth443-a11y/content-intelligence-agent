from __future__ import annotations

from typing import TYPE_CHECKING

from app.infrastructure.storage.base import StorageBackend
from app.infrastructure.storage.local import LocalStorageBackend
from app.infrastructure.storage.s3 import S3StorageBackend, S3StorageConfig

if TYPE_CHECKING:
    from app.core.config import Settings


def create_storage_backend(settings: Settings) -> StorageBackend:
    """Instantiate configured StorageBackend without silent fallback."""
    if settings.storage_backend == "s3":
        cfg = S3StorageConfig(
            bucket=settings.s3_bucket or "",
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
        )
        return S3StorageBackend(cfg)
    return LocalStorageBackend(root_dir=settings.storage_root)
