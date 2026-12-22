"""Provider-independent media storage backends."""

from app.infrastructure.storage.base import (
    InvalidStorageKeyError,
    PresignedUrlResult,
    PresignedUrlUnsupportedError,
    StorageBackend,
    StorageConfigurationError,
    StorageError,
    StorageNotFoundError,
    StoredObjectMetadata,
)
from app.infrastructure.storage.factory import create_storage_backend
from app.infrastructure.storage.keys import (
    ALLOWED_VIDEO_EXTENSIONS,
    generate_staging_storage_key,
    generate_video_storage_key,
    validate_storage_key,
)
from app.infrastructure.storage.local import LocalStorageBackend
from app.infrastructure.storage.s3 import S3StorageBackend, S3StorageConfig

__all__ = [
    "ALLOWED_VIDEO_EXTENSIONS",
    "InvalidStorageKeyError",
    "LocalStorageBackend",
    "PresignedUrlResult",
    "PresignedUrlUnsupportedError",
    "S3StorageBackend",
    "S3StorageConfig",
    "StorageBackend",
    "StorageConfigurationError",
    "StorageError",
    "StorageNotFoundError",
    "StoredObjectMetadata",
    "create_storage_backend",
    "generate_staging_storage_key",
    "generate_video_storage_key",
    "validate_storage_key",
]
