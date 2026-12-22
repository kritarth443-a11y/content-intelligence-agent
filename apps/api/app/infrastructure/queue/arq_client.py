from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
import time
import uuid

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.domain.health import DependencyCheck, DependencyState
from app.domain.jobs import (
    AnalyzeContentJobPayload,
    CleanupWorkspaceStorageJobPayload,
    DiscoverClipsJobPayload,
    DispatchedJob,
    ExtractStyleBlueprintJobPayload,
    GeneratePublishingJobPayload,
    GenerateStyleCoachingJobPayload,
    JobDispatcher,
    JobState,
    PingJobPayload,
    ProbeMetadataJobPayload,
    RenderExportJobPayload,
    TranscribeAudioJobPayload,
)

logger = logging.getLogger(__name__)


class RedisQueueManager:
    """Manages the ARQ Redis connection pool and health checks."""

    def __init__(self, settings: Settings) -> None:
        self._redis_settings = RedisSettings.from_dsn(settings.redis_url)
        self._timeout_seconds = settings.redis_ping_timeout_seconds
        self._pool: ArqRedis | None = None

    async def connect(self) -> None:
        if self._pool is not None:
            return
        try:
            self._pool = await asyncio.wait_for(
                create_pool(self._redis_settings),
                timeout=self._timeout_seconds,
            )
        except Exception as exc:
            logger.warning(
                "Redis pool connection failed during startup; readiness will report degraded",
                extra={"extra_fields": {"error_type": type(exc).__name__}},
            )
            self._pool = None

    async def get_pool(self) -> ArqRedis:
        if self._pool is None:
            await self.connect()
        if self._pool is None:
            raise ServiceUnavailableError("Redis queue is currently unavailable.")
        return self._pool

    async def ping(self) -> DependencyCheck:
        started = time.perf_counter()
        try:
            pool = await self.get_pool()
            await asyncio.wait_for(pool.ping(), timeout=self._timeout_seconds)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return DependencyCheck(status=DependencyState.UP, latency_ms=elapsed_ms)
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return DependencyCheck(
                status=DependencyState.DOWN,
                latency_ms=elapsed_ms,
                detail=f"Redis readiness check failed: {type(exc).__name__}",
            )

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


class ArqJobDispatcher(JobDispatcher):
    """Dispatches background jobs to the ARQ worker via Redis."""

    def __init__(self, queue_manager: RedisQueueManager) -> None:
        self._queue_manager = queue_manager

    async def enqueue_ping(self, payload: PingJobPayload) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = str(uuid.uuid4())
        job = await pool.enqueue_job(
            "ping_job",
            payload.model_dump(),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="ping_job",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_probe_metadata(
        self, payload: ProbeMetadataJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "probe_video_metadata",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="probe_video_metadata",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_transcribe_video_audio(
        self, payload: TranscribeAudioJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "transcribe_video_audio",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="transcribe_video_audio",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_analyze_content(
        self, payload: AnalyzeContentJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "analyze_video_content",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="analyze_video_content",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_discover_clips(
        self, payload: DiscoverClipsJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "discover_video_clips",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="discover_video_clips",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_generate_publishing(
        self, payload: GeneratePublishingJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "generate_clip_publishing",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="generate_clip_publishing",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_render_export(
        self, payload: RenderExportJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "render_video_export",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="render_video_export",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_cleanup_workspace_storage(
        self, payload: CleanupWorkspaceStorageJobPayload
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = str(uuid.uuid4())
        job = await pool.enqueue_job(
            "cleanup_deleted_workspace_storage",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="cleanup_deleted_workspace_storage",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_extract_style_blueprint(
        self, payload: ExtractStyleBlueprintJobPayload
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = str(payload.blueprint_id)
        job = await pool.enqueue_job(
            "extract_style_blueprint",
            payload.model_dump(mode="json"),
            _job_id=f"style-bp-{job_id}",
        )
        resolved_id = job.job_id if job is not None else f"style-bp-{job_id}"
        return DispatchedJob(
            job_id=resolved_id,
            job_name="extract_style_blueprint",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )

    async def enqueue_generate_style_coaching(
        self, payload: GenerateStyleCoachingJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        pool = await self._queue_manager.get_pool()
        job_id = queue_job_id or str(payload.job_id)
        job = await pool.enqueue_job(
            "generate_style_coaching_report",
            payload.model_dump(mode="json"),
            _job_id=job_id,
        )
        resolved_id = job.job_id if job is not None else job_id
        return DispatchedJob(
            job_id=resolved_id,
            job_name="generate_style_coaching_report",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )
