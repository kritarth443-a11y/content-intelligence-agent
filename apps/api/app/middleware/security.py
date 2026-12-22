from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import logging
import re
import time
from typing import Any
import uuid

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.observability.redaction import correlation_id_ctx, request_id_ctx

logger = logging.getLogger(__name__)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,64}$")


def _sanitize_header_id(raw: str | None) -> str | None:
    if not raw:
        return None
    candidate = raw.strip()
    if _SAFE_ID_RE.fullmatch(candidate):
        return candidate
    return None


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    tier: str
    limit: int
    window_seconds: int


DEFAULT_RATE_LIMITS: dict[str, RateLimitRule] = {
    "auth": RateLimitRule(tier="auth", limit=20, window_seconds=60),
    "upload": RateLimitRule(tier="upload", limit=30, window_seconds=60),
    "jobs": RateLimitRule(tier="jobs", limit=40, window_seconds=60),
    "write": RateLimitRule(tier="write", limit=90, window_seconds=60),
    "read": RateLimitRule(tier="read", limit=240, window_seconds=60),
}


def resolve_rate_limit_tier(method: str, path: str) -> str | None:
    """Classify an API path into a bounded rate-limit tier (or None when bypassed)."""
    if path.startswith("/api/v1/health") or path == "/api/v1/ops/metrics":
        return None
    if path.startswith("/api/v1/auth"):
        return "auth"
    if "/uploads" in path or path.endswith("/upload") or "/references" in path or "/brand-assets" in path:
        if method.upper() in {"POST", "PUT", "PATCH"}:
            return "upload"
    if any(
        marker in path
        for marker in (
            "/analyze",
            "/transcribe",
            "/clips/discover",
            "/publishing/generate",
            "/exports",
            "/extract",
            "/coaching",
            "/replay",
        )
    ) and method.upper() == "POST":
        return "jobs"
    if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
        return "write"
    return "read"


def _normalize_route_label(path: str) -> str:
    """Collapse UUID/hex segments so Prometheus labels stay strictly low-cardinality."""
    segments: list[str] = []
    for part in path.split("/"):
        if not part:
            continue
        if len(part) >= 16 and all(c in "0123456789abcdefABCDEF-" for c in part):
            segments.append("{id}")
        elif part.isdigit():
            segments.append("{n}")
        else:
            segments.append(part)
    return "/" + "/".join(segments[:6])


class RequestCorrelationMiddleware(BaseHTTPMiddleware):
    """Binds sanitized request_id and correlation_id ContextVars and records HTTP metrics."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        req_id = _sanitize_header_id(request.headers.get("X-Request-ID")) or str(uuid.uuid4())
        corr_id = _sanitize_header_id(request.headers.get("X-Correlation-ID")) or req_id
        request.state.request_id = req_id
        request.state.correlation_id = corr_id

        req_token = request_id_ctx.set(req_id)
        corr_token = correlation_id_ctx.set(corr_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Correlation-ID"] = corr_id
            return response
        finally:
            elapsed = time.perf_counter() - started
            metrics = getattr(request.app.state, "metrics_collector", None)
            if metrics is not None:
                metrics.record_http_request(
                    request.method,
                    _normalize_route_label(request.url.path),
                    status_code,
                    elapsed,
                )
            request_id_ctx.reset(req_token)
            correlation_id_ctx.reset(corr_token)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies baseline defensive HTTP security headers on all API responses."""

    def __init__(self, app: Any, *, enable_hsts: bool = False) -> None:
        super().__init__(app)
        self._enable_hsts = enable_hsts

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if self._enable_hsts or request.url.scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Tiered per-IP rate limiter backed by Redis with bounded in-memory fallback."""

    def __init__(
        self,
        app: Any,
        *,
        enabled: bool = True,
        fail_closed_on_redis_error: bool = False,
        trusted_proxy_ips: tuple[str, ...] = (),
        rules: dict[str, RateLimitRule] | None = None,
    ) -> None:
        super().__init__(app)
        self._enabled = enabled
        self._fail_closed = fail_closed_on_redis_error
        self._trusted_proxies = frozenset(ip.strip() for ip in trusted_proxy_ips if ip.strip())
        self._rules = rules or DEFAULT_RATE_LIMITS
        self._mem_lock = asyncio.Lock()
        self._mem_counters: dict[str, tuple[int, float]] = {}

    def _client_key(self, request: Request) -> str:
        direct_ip = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("X-Forwarded-For", "")
        candidate_ip = direct_ip
        if direct_ip in self._trusted_proxies and forwarded:
            first_hop = forwarded.split(",")[0].strip()
            if first_hop:
                candidate_ip = first_hop
        return hashlib.sha256(candidate_ip.encode("utf-8")).hexdigest()[:16]

    async def _increment_counter(self, request: Request, bucket_key: str, rule: RateLimitRule) -> tuple[int, int]:
        redis_mgr = getattr(request.app.state, "redis_manager", None)
        redis_client = getattr(redis_mgr, "client", None) if redis_mgr is not None else None
        if redis_client is not None:
            try:
                current = int(await redis_client.incr(bucket_key))
                if current == 1:
                    await redis_client.expire(bucket_key, rule.window_seconds)
                ttl = int(await redis_client.ttl(bucket_key))
                return current, max(1, ttl)
            except Exception:
                if self._fail_closed:
                    raise

        now = time.monotonic()
        async with self._mem_lock:
            existing = self._mem_counters.get(bucket_key)
            if existing is None or existing[1] <= now:
                reset_at = now + rule.window_seconds
                self._mem_counters[bucket_key] = (1, reset_at)
                if len(self._mem_counters) > 4096:
                    expired = [k for k, (_, exp) in self._mem_counters.items() if exp <= now]
                    for k in expired:
                        self._mem_counters.pop(k, None)
                return 1, rule.window_seconds
            count = existing[0] + 1
            self._mem_counters[bucket_key] = (count, existing[1])
            return count, max(1, int(existing[1] - now))

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not self._enabled:
            return await call_next(request)

        tier = resolve_rate_limit_tier(request.method, request.url.path)
        if tier is None:
            return await call_next(request)

        rule = self._rules[tier]
        window_bucket = int(datetime.now(timezone.utc).timestamp()) // rule.window_seconds
        client_hash = self._client_key(request)
        bucket_key = f"rl:v1:{tier}:{client_hash}:{window_bucket}"

        try:
            count, retry_after = await self._increment_counter(request, bucket_key, rule)
        except Exception:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "rate_limiter_unavailable",
                        "message": "Rate limit backing store unavailable.",
                        "request_id": request_id_ctx.get(),
                    }
                },
            )

        if count > rule.limit:
            metrics = getattr(request.app.state, "metrics_collector", None)
            if metrics is not None:
                metrics.inc_counter("cia_rate_limited_total", 1.0, {"category": tier})
            return JSONResponse(
                status_code=429,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(rule.limit),
                    "X-RateLimit-Remaining": "0",
                },
                content={
                    "error": {
                        "code": "rate_limit_exceeded",
                        "message": f"Rate limit exceeded for {tier} requests. Retry after {retry_after}s.",
                        "request_id": request_id_ctx.get(),
                    }
                },
            )

        response = await call_next(request)
        response.headers.setdefault("X-RateLimit-Limit", str(rule.limit))
        response.headers.setdefault("X-RateLimit-Remaining", str(max(0, rule.limit - count)))
        return response
