from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from pathlib import Path
from typing import Any
import uuid

from arq import Retry
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.observability.redaction import correlation_id_ctx
from app.reliability import (
    compute_backoff_seconds,
    record_dead_letter_job,
    record_worker_cost_event,
)

from app.media import (
    AudioExtractionConfig,
    MediaErrorCode,
    MediaPipelineOrchestrator,
    MediaPipelineRequest,
    MediaPipelineStageEvent,
    MediaProcessingError,
    MediaValidationPolicy,
    resolve_confined_storage_path,
)
from app.security.tenant_guard import verify_video_workspace_ownership
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace

logger = logging.getLogger(__name__)


class ProbeMetadataPayload(BaseModel):
    """Validated payload for the Phase 3/4 FFprobe & media processing ARQ task."""

    job_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    storage_key: str = Field(min_length=1, max_length=512)
    workspace_id: uuid.UUID | None = None


def should_skip_terminal_job(current_status: str | None) -> bool:
    """Ensure completed or cancelled jobs are idempotently skipped on redelivery."""
    return current_status in {"completed", "cancelled"}


async def _append_job_event(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    video_id: uuid.UUID,
    status: str,
    stage: str,
    message: str,
    detail: dict[str, Any] | None = None,
) -> None:
    await session.execute(
        text(
            """
            INSERT INTO job_events (id, job_id, video_id, status, stage, message, detail_json, created_at)
            VALUES (:id, :job_id, :video_id, :status, :stage, :message, CAST(:detail_json AS json), :created_at)
            """
        ),
        {
            "id": uuid.uuid4(),
            "job_id": job_id,
            "video_id": video_id,
            "status": status,
            "stage": stage,
            "message": message,
            "detail_json": json.dumps(detail) if detail is not None else None,
            "created_at": datetime.now(timezone.utc),
        },
    )


async def _upsert_audio_asset(
    session: AsyncSession,
    *,
    video_id: uuid.UUID,
    storage_key: str,
    mime_type: str,
    file_size_bytes: int,
    sha256: str | None,
    now: datetime,
) -> uuid.UUID:
    """Idempotently persist or update the derived 16 kHz WAV VideoAsset without duplicates."""
    existing = (
        await session.execute(
            text(
                "SELECT id FROM video_assets WHERE video_id = :video_id AND asset_kind = 'audio'"
            ),
            {"video_id": video_id},
        )
    ).first()

    if existing is not None:
        asset_id = existing[0]
        await session.execute(
            text(
                """
                UPDATE video_assets
                SET storage_key = :storage_key,
                    mime_type = :mime_type,
                    file_size_bytes = :file_size_bytes,
                    sha256 = :sha256
                WHERE id = :id
                """
            ),
            {
                "id": asset_id,
                "storage_key": storage_key,
                "mime_type": mime_type,
                "file_size_bytes": file_size_bytes,
                "sha256": sha256,
            },
        )
        return asset_id if isinstance(asset_id, uuid.UUID) else uuid.UUID(str(asset_id))

    asset_id = uuid.uuid4()
    await session.execute(
        text(
            """
            INSERT INTO video_assets (id, video_id, asset_kind, storage_key, mime_type, file_size_bytes, sha256, created_at)
            VALUES (:id, :video_id, 'audio', :storage_key, :mime_type, :file_size_bytes, :sha256, :created_at)
            """
        ),
        {
            "id": asset_id,
            "video_id": video_id,
            "storage_key": storage_key,
            "mime_type": mime_type,
            "file_size_bytes": file_size_bytes,
            "sha256": sha256,
            "created_at": now,
        },
    )
    return asset_id


def _sanitize_error_detail(message: str) -> str:
    """Keep persisted job errors concise and single-line without multiline stack traces."""
    collapsed = " ".join(message.split())
    return collapsed[:500]


async def probe_video_metadata(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Execute the 7-stage media pipeline and persist metadata, audio assets, and JobEvents."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    storage_root = Path(str(ctx["storage_root"]))
    temp_root_raw = ctx.get("media_temp_root")
    temp_root = Path(str(temp_root_raw)) if temp_root_raw else None
    ffprobe_timeout = float(ctx.get("ffprobe_timeout_seconds", 30.0))
    ffmpeg_timeout = float(ctx.get("ffmpeg_timeout_seconds", 120.0))
    min_free_disk_bytes = int(ctx.get("min_free_disk_bytes", 256 * 1024 * 1024))
    max_duration_sec = int(ctx.get("max_video_duration_seconds", 7200))
    max_tries = int(ctx.get("max_tries", 3))
    orchestrator: MediaPipelineOrchestrator = (
        ctx.get("media_pipeline") or MediaPipelineOrchestrator()
    )

    payload = ProbeMetadataPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            row = (
                await session.execute(
                    text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                    {"job_id": payload.job_id},
                )
            ).first()
            if row is None:
                logger.warning(
                    "ProcessingJob not found; skipping orphaned job",
                    extra={"extra_fields": {"job_id": str(payload.job_id)}},
                )
                return {"status": "missing", "job_id": str(payload.job_id)}

            if should_skip_terminal_job(str(row[0])):
                return {"status": str(row[0]), "job_id": str(payload.job_id), "skipped": True}

            verified_wid = await verify_video_workspace_ownership(
                session,
                video_id=payload.video_id,
                project_id=payload.project_id,
                expected_workspace_id=payload.workspace_id,
            )
            assert_storage_key_belongs_to_workspace(
                payload.storage_key, verified_wid, allow_legacy_prefixes=True
            )

            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'validating_source', percent = 5,
                        attempt = :attempt, started_at = COALESCE(started_at, :now), updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"attempt": job_try, "now": now, "job_id": payload.job_id},
            )
            await session.execute(
                text("UPDATE videos SET status = 'processing', updated_at = :now WHERE id = :video_id"),
                {"now": now, "video_id": payload.video_id},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="started",
                message=f"Starting Phase 4 media processing pipeline (attempt {job_try}).",
            )

    async def _on_stage_event(event: MediaPipelineStageEvent) -> None:
        if event.stage == "completed":
            return
        stage_now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                status_row = (
                    await session.execute(
                        text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                        {"job_id": payload.job_id},
                    )
                ).first()
                if status_row is not None and str(status_row[0]) == "cancelled":
                    raise MediaProcessingError(
                        MediaErrorCode.CANCELLED,
                        "Processing job cancelled while running.",
                        retryable=False,
                        stage=event.stage,
                    )

                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET stage = :stage, percent = :percent, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "stage": event.stage,
                        "percent": event.percent,
                        "now": stage_now,
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="processing",
                    stage=event.stage,
                    message=event.message,
                    detail=event.detail,
                )

    pipeline_request = MediaPipelineRequest(
        project_id=payload.project_id,
        video_id=payload.video_id,
        storage_key=payload.storage_key,
        storage_root=storage_root,
        temp_root=temp_root,
        ffprobe_timeout_seconds=ffprobe_timeout,
        ffmpeg_timeout_seconds=ffmpeg_timeout,
        min_free_disk_bytes=min_free_disk_bytes,
        validation_policy=MediaValidationPolicy(max_duration_seconds=max_duration_sec),
        audio_config=AudioExtractionConfig(timeout_seconds=ffmpeg_timeout),
    )

    try:
        result = await orchestrator.run(pipeline_request, observer=_on_stage_event)
        meta = result.metadata
        completed_at = datetime.now(timezone.utc)

        async with session_factory() as session:
            async with session.begin():
                status_row = (
                    await session.execute(
                        text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                        {"job_id": payload.job_id},
                    )
                ).first()
                if status_row is not None and str(status_row[0]) == "cancelled":
                    return {"status": "cancelled", "job_id": str(payload.job_id)}

                await session.execute(
                    text(
                        """
                        UPDATE videos
                        SET status = 'completed',
                            duration_ms = :duration_ms,
                            width = :width,
                            height = :height,
                            fps = :fps,
                            aspect_ratio = :aspect_ratio,
                            video_codec = :video_codec,
                            audio_codec = :audio_codec,
                            file_size_bytes = :file_size_bytes,
                            bitrate_kbps = :bitrate_kbps,
                            has_audio = :has_audio,
                            audio_channels = :audio_channels,
                            audio_sample_rate = :audio_sample_rate,
                            error_message = NULL,
                            updated_at = :now
                        WHERE id = :video_id
                        """
                    ),
                    {
                        "duration_ms": meta.duration_ms,
                        "width": meta.width,
                        "height": meta.height,
                        "fps": meta.fps,
                        "aspect_ratio": meta.aspect_ratio,
                        "video_codec": meta.video_codec,
                        "audio_codec": meta.audio_codec,
                        "file_size_bytes": meta.file_size_bytes,
                        "bitrate_kbps": meta.bitrate_kbps,
                        "has_audio": meta.has_audio,
                        "audio_channels": meta.audio_channels,
                        "audio_sample_rate": meta.audio_sample_rate,
                        "now": completed_at,
                        "video_id": payload.video_id,
                    },
                )

                audio_asset_id: uuid.UUID | None = None
                if result.audio.produced and result.audio.storage_key:
                    audio_asset_id = await _upsert_audio_asset(
                        session,
                        video_id=payload.video_id,
                        storage_key=result.audio.storage_key,
                        mime_type=result.audio.mime_type,
                        file_size_bytes=result.audio.file_size_bytes,
                        sha256=result.audio.sha256,
                        now=completed_at,
                    )

                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET status = 'completed', stage = 'completed', percent = 100,
                            error_code = NULL, error_detail = NULL,
                            completed_at = :now, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {"now": completed_at, "job_id": payload.job_id},
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="completed",
                    stage="completed",
                    message=(
                        "Media processing completed (metadata + 16 kHz mono WAV audio extracted)."
                        if result.audio.produced
                        else "Media processing completed (metadata extracted; source has no audio track)."
                    ),
                    detail={
                        "duration_ms": meta.duration_ms,
                        "resolution": f"{meta.width}x{meta.height}",
                        "has_audio": meta.has_audio,
                        "audio_asset_id": str(audio_asset_id) if audio_asset_id else None,
                        "audio_storage_key": result.audio.storage_key,
                        "warnings": list(result.validation.warnings),
                    },
                )
                duration_sec = max(1.0, float(meta.duration_ms or 0) / 1000.0)
                est_cost = (Decimal(str(duration_sec)) / Decimal("60")) * Decimal("0.002500")
                await record_worker_cost_event(
                    session,
                    workspace_id=verified_wid,
                    project_id=payload.project_id,
                    job_id=payload.job_id,
                    category="compute_media",
                    provider="ffmpeg",
                    operation="probe_and_extract_audio",
                    units=duration_sec,
                    unit_kind="seconds",
                    estimated_cost_usd=est_cost,
                    metadata={"has_audio": meta.has_audio},
                )

        return {
            "status": "completed",
            "job_id": str(payload.job_id),
            "duration_ms": meta.duration_ms,
            "audio_asset_id": str(audio_asset_id) if audio_asset_id else None,
            "has_audio": meta.has_audio,
        }

    except MediaProcessingError as exc:
        err_now = datetime.now(timezone.utc)
        sanitized_detail = _sanitize_error_detail(exc.message)

        if exc.code == MediaErrorCode.CANCELLED:
            return {"status": "cancelled", "job_id": str(payload.job_id)}

        if exc.retryable and job_try < max_tries:
            backoff_seconds = compute_backoff_seconds(job_try, base_seconds=2.0, max_seconds=30.0)
            failed_stage = exc.stage or "retrying"
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = :stage, error_code = :code,
                                error_detail = :detail, updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {
                            "stage": failed_stage,
                            "code": exc.code,
                            "detail": sanitized_detail,
                            "now": err_now,
                            "job_id": payload.job_id,
                        },
                    )
                    await _append_job_event(
                        session,
                        job_id=payload.job_id,
                        video_id=payload.video_id,
                        status="retrying",
                        stage=failed_stage,
                        message=f"Retryable error ({exc.code}); scheduling retry in {backoff_seconds}s.",
                        detail={"error_code": exc.code, "backoff_seconds": backoff_seconds},
                    )
            raise Retry(defer=backoff_seconds) from exc

        async with session_factory() as session:
            async with session.begin():
                await session.execute(
                    text(
                        """
                        UPDATE videos
                        SET status = 'failed', error_message = :detail, updated_at = :now
                        WHERE id = :video_id
                        """
                    ),
                    {"detail": sanitized_detail, "now": err_now, "video_id": payload.video_id},
                )
                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET status = 'failed', stage = 'failed', error_code = :code,
                            error_detail = :detail, completed_at = :now, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "code": exc.code,
                        "detail": sanitized_detail,
                        "now": err_now,
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="failed",
                    stage="failed",
                    message=sanitized_detail,
                    detail={
                        "error_code": exc.code,
                        "failed_stage": exc.stage,
                        "retryable": exc.retryable,
                    },
                )
                await record_dead_letter_job(
                    session,
                    task_name="probe_video_metadata",
                    error_code=exc.code,
                    error_message=sanitized_detail,
                    payload=payload.model_dump(mode="json"),
                    workspace_id=payload.workspace_id,
                    project_id=payload.project_id,
                    processing_job_id=payload.job_id,
                    arq_job_id=str(ctx.get("job_id") or "") or None,
                    attempts=job_try,
                    max_attempts=max_tries,
                    correlation_id=correlation_id_ctx.get(),
                )
        logger.warning(
            "Video media processing failed",
            extra={
                "extra_fields": {
                    "job_id": str(payload.job_id),
                    "error_code": exc.code,
                    "failed_stage": exc.stage,
                }
            },
        )
        return {"status": "failed", "job_id": str(payload.job_id), "error_code": exc.code}
