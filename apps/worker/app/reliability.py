from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import logging
import os
import random
import socket
from typing import Any
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.observability.redaction import redact_value, scrub_error_message

logger = logging.getLogger(__name__)

IO_TASK_NAMES: tuple[str, ...] = (
    "ping_job",
    "probe_video_metadata",
    "analyze_video_content",
    "discover_video_clips",
    "generate_clip_publishing",
    "extract_style_blueprint",
    "generate_style_coaching_report",
    "cleanup_deleted_workspace_storage",
)

MEDIA_TASK_NAMES: tuple[str, ...] = (
    "ping_job",
    "transcribe_video_audio",
    "render_video_export",
    "extract_style_blueprint",
)


def select_worker_tasks(all_functions: list[Any], profile: str) -> list[Any]:
    """Filter ARQ task registry cleanly when running segregated worker-io / worker-media pools."""
    normalized = profile.strip().lower()
    if normalized == "io":
        allowed = set(IO_TASK_NAMES)
        return [fn for fn in all_functions if getattr(fn, "__name__", "") in allowed]
    if normalized == "media":
        allowed = set(MEDIA_TASK_NAMES)
        return [fn for fn in all_functions if getattr(fn, "__name__", "") in allowed]
    return list(all_functions)


def compute_backoff_seconds(
    attempt: int,
    *,
    base_seconds: float = 5.0,
    max_seconds: float = 120.0,
    jitter_ratio: float = 0.25,
    rng: random.Random | None = None,
) -> int:
    """Compute bounded exponential retry delay with randomized jitter to prevent thundering herds."""
    safe_attempt = max(1, int(attempt))
    raw = min(max_seconds, base_seconds * (2 ** (safe_attempt - 1)))
    generator = rng or random
    jitter_span = raw * max(0.0, min(0.5, jitter_ratio))
    delayed = raw + generator.uniform(-jitter_span, jitter_span)
    return max(1, int(round(delayed)))


async def record_dead_letter_job(
    session: AsyncSession,
    *,
    task_name: str,
    error_code: str,
    error_message: str,
    payload: dict[str, Any] | None = None,
    workspace_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    processing_job_id: uuid.UUID | None = None,
    arq_job_id: str | None = None,
    attempts: int = 1,
    max_attempts: int = 3,
    correlation_id: str | None = None,
) -> uuid.UUID:
    """Persist an exhausted/permanent failed worker task into dead_letter_jobs with scrubbed fields."""
    dlq_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    sanitized_payload = redact_value(payload or {})
    if not isinstance(sanitized_payload, dict):
        sanitized_payload = {}
    scrubbed_msg = scrub_error_message(error_message, max_length=500)

    await session.execute(
        text(
            """
            INSERT INTO dead_letter_jobs (
                id, workspace_id, project_id, processing_job_id, arq_job_id,
                task_name, payload_sanitized, error_code, error_message,
                attempts, max_attempts, status, correlation_id,
                first_failed_at, last_failed_at, created_at, updated_at
            ) VALUES (
                :id, :workspace_id, :project_id, :processing_job_id, :arq_job_id,
                :task_name, CAST(:payload_sanitized AS json), :error_code, :error_message,
                :attempts, :max_attempts, 'pending_review', :correlation_id,
                :now, :now, :now, :now
            )
            """
        ),
        {
            "id": dlq_id,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "processing_job_id": processing_job_id,
            "arq_job_id": (arq_job_id or "")[:128] or None,
            "task_name": task_name[:120],
            "payload_sanitized": json.dumps(sanitized_payload, default=str),
            "error_code": (error_code or "worker_failure")[:64],
            "error_message": scrubbed_msg or "Worker task failed.",
            "attempts": max(1, int(attempts)),
            "max_attempts": max(1, int(max_attempts)),
            "correlation_id": (correlation_id or "")[:128] or None,
            "now": now,
        },
    )
    return dlq_id


async def record_worker_cost_event(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    category: str,
    provider: str,
    operation: str,
    units: Decimal | float | int,
    unit_kind: str,
    estimated_cost_usd: Decimal | float,
    project_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> uuid.UUID:
    """Record granular worker compute/transcription/export/storage cost into cost_ledger_events."""
    event_id = uuid.uuid4()
    ts = now or datetime.now(timezone.utc)
    clean_units = max(Decimal("0"), Decimal(str(units))).quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP
    )
    clean_cost = max(Decimal("0"), Decimal(str(estimated_cost_usd))).quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP
    )
    safe_meta = redact_value(metadata or {})
    await session.execute(
        text(
            """
            INSERT INTO cost_ledger_events (
                id, workspace_id, project_id, job_id, category,
                provider, operation, units, unit_kind,
                estimated_cost_usd, billing_period, metadata_json, created_at
            ) VALUES (
                :id, :workspace_id, :project_id, :job_id, :category,
                :provider, :operation, :units, :unit_kind,
                :estimated_cost_usd, :billing_period, CAST(:metadata_json AS json), :created_at
            )
            """
        ),
        {
            "id": event_id,
            "workspace_id": workspace_id,
            "project_id": project_id,
            "job_id": job_id,
            "category": category[:40],
            "provider": provider[:64],
            "operation": operation[:96],
            "units": clean_units,
            "unit_kind": unit_kind[:24],
            "estimated_cost_usd": clean_cost,
            "billing_period": ts.strftime("%Y-%m"),
            "metadata_json": json.dumps(safe_meta, default=str),
            "created_at": ts,
        },
    )
    return event_id


class RedisConcurrencyGuard:
    """Bounded per-workspace active-slot guard in Redis to prevent noisy-neighbor exhaustion."""

    def __init__(self, redis_client: Any | None, *, ttl_seconds: int = 1800) -> None:
        self._redis = redis_client
        self._ttl = max(60, int(ttl_seconds))

    @staticmethod
    def key(workspace_id: uuid.UUID) -> str:
        return f"worker:concurrency:ws:{workspace_id}"

    async def try_acquire(self, workspace_id: uuid.UUID, max_slots: int) -> bool:
        if self._redis is None:
            return True
        k = self.key(workspace_id)
        try:
            current = int(await self._redis.incr(k))
            if current == 1:
                await self._redis.expire(k, self._ttl)
            if current > max(1, int(max_slots)):
                await self._redis.decr(k)
                return False
            return True
        except Exception:
            return True

    async def release(self, workspace_id: uuid.UUID) -> None:
        if self._redis is None:
            return
        k = self.key(workspace_id)
        try:
            val = int(await self._redis.decr(k))
            if val <= 0:
                await self._redis.delete(k)
        except Exception:
            return


class WorkerHeartbeatReporter:
    """Lightweight Redis heartbeat writer for worker liveness & scaling visibility."""

    def __init__(
        self,
        *,
        redis_client: Any | None,
        worker_profile: str = "all",
        ttl_seconds: int = 45,
        worker_id: str | None = None,
    ) -> None:
        self._redis = redis_client
        self._profile = worker_profile
        self._ttl = max(10, int(ttl_seconds))
        self._worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    @property
    def redis_key(self) -> str:
        return f"worker:heartbeat:{self._profile}:{self._worker_id}"

    async def beat_once(self) -> None:
        if self._redis is None:
            return
        payload = json.dumps(
            {
                "worker_id": self._worker_id,
                "profile": self._profile,
                "ts": datetime.now(timezone.utc).isoformat(),
            }
        )
        try:
            await self._redis.set(self.redis_key, payload, ex=self._ttl)
        except Exception:
            logger.debug("Worker heartbeat write failed", exc_info=False)

    async def start(self) -> None:
        if self._redis is None or self._task is not None:
            return
        interval = max(5, self._ttl // 3)

        async def _loop() -> None:
            while not self._stop_event.is_set():
                await self.beat_once()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                except asyncio.TimeoutError:
                    continue

        await self.beat_once()
        self._task = asyncio.create_task(_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._redis is not None:
            try:
                await self._redis.delete(self.redis_key)
            except Exception:
                return
