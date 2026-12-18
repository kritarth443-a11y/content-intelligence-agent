from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path


class StorageError(Exception):
    """Base error for storage operations."""


class InvalidStorageKeyError(StorageError):
    """Raised when a storage key fails path-safety or format validation."""


class StorageNotFoundError(StorageError):
    """Raised when an object does not exist in storage."""


class StorageConfigurationError(StorageError):
    """Raised when storage backend configuration is incomplete or invalid."""


@dataclass(frozen=True, slots=True)
class StoredObjectMetadata:
    key: str
    size_bytes: int
    content_type: str | None = None
    sha256: str | None = None


class StorageBackend(ABC):
    """Provider-independent contract for storing and reading media objects."""

    @abstractmethod
    async def put_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        content_type: str | None = None,
    ) -> StoredObjectMetadata:
        """Persist an async byte stream under a validated storage key."""

    @abstractmethod
    def open_read(self, key: str, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        """Yield file contents in bounded chunks."""

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Return True if the object exists."""

    @abstractmethod
    async def get_metadata(self, key: str) -> StoredObjectMetadata:
        """Return object metadata or raise StorageNotFoundError."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete the object if present (idempotent or raising only on I/O errors)."""

    @abstractmethod
    async def stage_to_local_file(self, key: str, dest_path: Path) -> Path:
        """Copy or materialize the object at dest_path for local FFprobe/FFmpeg inspection."""
