from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import hashlib
import os
from pathlib import Path
import shutil
import uuid

from app.infrastructure.storage.base import (
    InvalidStorageKeyError,
    StorageBackend,
    StorageNotFoundError,
    StoredObjectMetadata,
)
from app.infrastructure.storage.keys import validate_storage_key


class LocalStorageBackend(StorageBackend):
    """Development StorageBackend confining all objects inside a local root directory."""

    def __init__(self, root_dir: Path | str) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._tmp_dir = self._root / ".tmp"
        self._tmp_dir.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self._root

    def resolve_key_path(self, key: str) -> Path:
        clean_key = validate_storage_key(key)
        candidate = (self._root / clean_key).resolve()
        if not candidate.is_relative_to(self._root):
            raise InvalidStorageKeyError("Resolved path escapes storage root.")
        return candidate

    async def put_stream(
        self,
        key: str,
        chunks: AsyncIterator[bytes],
        content_type: str | None = None,
    ) -> StoredObjectMetadata:
        dest = self.resolve_key_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._tmp_dir / f"{uuid.uuid4()}.part"

        hasher = hashlib.sha256()
        total_bytes = 0
        try:
            with tmp_path.open("wb") as handle:
                async for chunk in chunks:
                    if not chunk:
                        continue
                    total_bytes += len(chunk)
                    hasher.update(chunk)
                    await asyncio.to_thread(handle.write, chunk)
            await asyncio.to_thread(os.replace, tmp_path, dest)
        except BaseException:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

        return StoredObjectMetadata(
            key=validate_storage_key(key),
            size_bytes=total_bytes,
            content_type=content_type,
            sha256=hasher.hexdigest(),
        )

    async def open_read(self, key: str, chunk_size: int = 1024 * 1024) -> AsyncIterator[bytes]:
        path = self.resolve_key_path(key)
        if not path.is_file():
            raise StorageNotFoundError(f"Object not found for key: {key}")

        with path.open("rb") as handle:
            while True:
                data = await asyncio.to_thread(handle.read, chunk_size)
                if not data:
                    break
                yield data

    async def open_read_range(
        self,
        key: str,
        start: int,
        end: int,
        chunk_size: int = 256 * 1024,
    ) -> AsyncIterator[bytes]:
        if start < 0 or end < start:
            raise ValueError(f"Invalid byte range [{start}, {end}]")
        path = self.resolve_key_path(key)
        if not path.is_file():
            raise StorageNotFoundError(f"Object not found for key: {key}")

        remaining = end - start + 1
        with path.open("rb") as handle:
            await asyncio.to_thread(handle.seek, start)
            while remaining > 0:
                to_read = min(chunk_size, remaining)
                data = await asyncio.to_thread(handle.read, to_read)
                if not data:
                    break
                remaining -= len(data)
                yield data

    async def exists(self, key: str) -> bool:
        path = self.resolve_key_path(key)
        return path.is_file()

    async def get_metadata(self, key: str) -> StoredObjectMetadata:
        path = self.resolve_key_path(key)
        if not path.is_file():
            raise StorageNotFoundError(f"Object not found for key: {key}")
        stat = path.stat()
        return StoredObjectMetadata(key=validate_storage_key(key), size_bytes=stat.st_size)

    async def delete(self, key: str) -> None:
        path = self.resolve_key_path(key)
        if path.exists():
            path.unlink(missing_ok=True)

    async def stage_to_local_file(self, key: str, dest_path: Path) -> Path:
        src = self.resolve_key_path(key)
        if not src.is_file():
            raise StorageNotFoundError(f"Object not found for key: {key}")
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(shutil.copy2, src, dest_path)
        return dest_path
