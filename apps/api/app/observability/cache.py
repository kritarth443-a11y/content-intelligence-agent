from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
import json
import re
import time
from typing import Any
import uuid


_NAMESPACE_RE = re.compile(r"^[a-z0-9_.-]{1,40}$")
_KEY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class TenantCacheKeyError(ValueError):
    """Raised when a cache key violates mandatory workspace tenant prefix isolation."""


def workspace_cache_key(workspace_id: uuid.UUID | str, namespace: str, key: str) -> str:
    """Build a strictly workspace-scoped Redis/memory cache key."""
    ws_uuid = uuid.UUID(str(workspace_id))
    if not _NAMESPACE_RE.fullmatch(namespace):
        raise TenantCacheKeyError(f"Invalid cache namespace: {namespace!r}")
    if not _KEY_SEGMENT_RE.fullmatch(key):
        raise TenantCacheKeyError(f"Invalid cache key segment: {key!r}")
    return f"cache:v1:ws:{ws_uuid}:{namespace}:{key}"


def workspace_cache_pattern(workspace_id: uuid.UUID | str, namespace: str = "*") -> str:
    ws_uuid = uuid.UUID(str(workspace_id))
    if namespace != "*" and not _NAMESPACE_RE.fullmatch(namespace):
        raise TenantCacheKeyError(f"Invalid cache namespace pattern: {namespace!r}")
    return f"cache:v1:ws:{ws_uuid}:{namespace}:*"


def _assert_tenant_key(full_key: str) -> None:
    if not full_key.startswith("cache:v1:ws:"):
        raise TenantCacheKeyError(
            "All application cache entries must be constructed via workspace_cache_key()."
        )


class CacheBackend(ABC):
    """Abstract tenant-isolated cache interface with safe fallback."""

    @abstractmethod
    async def get_json(self, full_key: str) -> Any | None:
        """Return cached JSON value or None on miss/error."""

    @abstractmethod
    async def set_json(self, full_key: str, value: Any, *, ttl_seconds: int = 30) -> None:
        """Store JSON-serializable payload with bounded TTL."""

    @abstractmethod
    async def delete(self, full_key: str) -> None:
        """Invalidate a single tenant-scoped key."""

    @abstractmethod
    async def invalidate_workspace(self, workspace_id: uuid.UUID | str, namespace: str = "*") -> int:
        """Invalidate all keys for a workspace/namespace and return removed count."""


class InMemoryTTLCache(CacheBackend):
    """Process-local bounded TTL cache suitable for unit tests and single-node dev."""

    def __init__(self, max_entries: int = 1024) -> None:
        self._max_entries = max(16, max_entries)
        self._store: dict[str, tuple[float, str]] = {}
        self._lock = asyncio.Lock()

    async def get_json(self, full_key: str) -> Any | None:
        _assert_tenant_key(full_key)
        now = time.monotonic()
        async with self._lock:
            entry = self._store.get(full_key)
            if entry is None:
                return None
            expires_at, raw = entry
            if expires_at <= now:
                self._store.pop(full_key, None)
                return None
            return json.loads(raw)

    async def set_json(self, full_key: str, value: Any, *, ttl_seconds: int = 30) -> None:
        _assert_tenant_key(full_key)
        ttl = max(1, min(3600, int(ttl_seconds)))
        raw = json.dumps(value, default=str)
        async with self._lock:
            if len(self._store) >= self._max_entries and full_key not in self._store:
                oldest_key = next(iter(self._store))
                self._store.pop(oldest_key, None)
            self._store[full_key] = (time.monotonic() + ttl, raw)

    async def delete(self, full_key: str) -> None:
        _assert_tenant_key(full_key)
        async with self._lock:
            self._store.pop(full_key, None)

    async def invalidate_workspace(self, workspace_id: uuid.UUID | str, namespace: str = "*") -> int:
        prefix = workspace_cache_pattern(workspace_id, namespace).removesuffix("*")
        async with self._lock:
            targets = [k for k in self._store if k.startswith(prefix)]
            for k in targets:
                self._store.pop(k, None)
            return len(targets)


class RedisCacheBackend(CacheBackend):
    """Redis-backed cache delegating gracefully without crashing endpoints on transient misses."""

    def __init__(self, redis_client: Any) -> None:
        self._redis = redis_client

    async def get_json(self, full_key: str) -> Any | None:
        _assert_tenant_key(full_key)
        try:
            raw = await self._redis.get(full_key)
            if raw is None:
                return None
            if isinstance(raw, (bytes, bytearray)):
                raw = raw.decode("utf-8")
            return json.loads(raw)
        except Exception:
            return None

    async def set_json(self, full_key: str, value: Any, *, ttl_seconds: int = 30) -> None:
        _assert_tenant_key(full_key)
        ttl = max(1, min(3600, int(ttl_seconds)))
        try:
            await self._redis.set(full_key, json.dumps(value, default=str), ex=ttl)
        except Exception:
            return

    async def delete(self, full_key: str) -> None:
        _assert_tenant_key(full_key)
        try:
            await self._redis.delete(full_key)
        except Exception:
            return

    async def invalidate_workspace(self, workspace_id: uuid.UUID | str, namespace: str = "*") -> int:
        pattern = workspace_cache_pattern(workspace_id, namespace)
        removed = 0
        try:
            keys = [k async for k in self._redis.scan_iter(match=pattern, count=100)]
            if keys:
                removed = int(await self._redis.delete(*keys))
        except Exception:
            return 0
        return removed
