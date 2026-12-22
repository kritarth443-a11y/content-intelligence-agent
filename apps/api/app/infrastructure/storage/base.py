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


class PresignedUrlUnsupportedError(StorageError):
    """Raised when the configured storage backend does not support presigned URLs (e.g. local dev)."""


@dataclass(frozen=True, slots=True)
class PresignedUrlResult:
    url: str
    method: str
    key: str
    expires_in_seconds: int
    headers: dict[str, str] | None = None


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

    async def open_read_range(
        self,
        key: str,
        start: int,
        end: int,
        chunk_size: int = 256 * 1024,
    ) -> AsyncIterator[bytes]:
        """Yield an inclusive byte range [start, end] in bounded chunks."""
        if start < 0 or end < start:
            raise ValueError(f"Invalid byte range [{start}, {end}]")
        offset = 0
        remaining = end - start + 1
        async for chunk in self.open_read(key, chunk_size=chunk_size):
            chunk_len = len(chunk)
            chunk_end = offset + chunk_len
            if chunk_end <= start:
                offset = chunk_end
                continue
            slice_start = max(0, start - offset)
            slice_end = min(chunk_len, slice_start + remaining)
            piece = chunk[slice_start:slice_end]
            if piece:
                yield piece
                remaining -= len(piece)
            offset = chunk_end
            if remaining <= 0:
                break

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

    async def create_presigned_upload_url(
        self,
        key: str,
        *,
        content_type: str,
        expires_in_seconds: int = 900,
    ) -> PresignedUrlResult:
        """Return a short-lived direct upload URL or raise PresignedUrlUnsupportedError."""
        _ = (key, content_type, expires_in_seconds)
        raise PresignedUrlUnsupportedError(
            "Presigned direct uploads are only available on cloud object storage (R2/S3)."
        )

    async def create_presigned_download_url(
        self,
        key: str,
        *,
        expires_in_seconds: int = 900,
        filename: str | None = None,
    ) -> PresignedUrlResult:
        """Return a short-lived direct download URL or raise PresignedUrlUnsupportedError."""
        _ = (key, expires_in_seconds, filename)
        raise PresignedUrlUnsupportedError(
            "Presigned direct downloads are only available on cloud object storage (R2/S3)."
        )
