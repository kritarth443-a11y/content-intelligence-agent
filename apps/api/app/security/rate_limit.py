from __future__ import annotations

from collections import defaultdict, deque
import time
from typing import Protocol

from fastapi import status

from app.core.exceptions import AppError


class RateLimitExceededError(AppError):
    """Raised when an auth/sensitive endpoint exceeds allowed sliding-window request rate."""

    def __init__(self, retry_after_seconds: int = 60) -> None:
        super().__init__(
            code="rate_limit_exceeded",
            message="Too many requests. Please wait before trying again.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={"retry_after_seconds": retry_after_seconds},
        )


class RateLimiter(Protocol):
    async def check_and_record(
        self, key: str, *, limit: int, window_seconds: int
    ) -> None:
        """Record a request attempt and raise RateLimitExceededError when over limit."""
        ...


class InMemorySlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter for local dev & unit tests."""

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._max_keys = max_keys

    async def check_and_record(
        self, key: str, *, limit: int, window_seconds: int
    ) -> None:
        now = time.monotonic()
        cutoff = now - max(1, window_seconds)
        if key not in self._buckets and len(self._buckets) >= self._max_keys:
            # Evict oldest key cleanly to bound memory usage
            oldest_key = next(iter(self._buckets))
            del self._buckets[oldest_key]
        bucket = self._buckets[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, int(bucket[0] + window_seconds - now) + 1)
            raise RateLimitExceededError(retry_after_seconds=retry_after)
        bucket.append(now)
