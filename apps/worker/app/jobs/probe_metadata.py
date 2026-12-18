from __future__ import annotations

from datetime import datetime, timezone
import logging
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from typing import Any
import uuid

from arq import Retry
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.media.ffprobe import FFprobeError, run_ffprobe

logger = logging.getLogger(__name__)

_ALLOWED_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm"})


class ProbeMetadataPayload(BaseModel):
    """Validated payload for the Phase 3 FFprobe metadata extraction job."""

    job_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    storage_key: str = Field(min_length=1, max_length=512)


def resolve_confined_storage_path(storage_root: Path, storage_key: str) -> Path:
    """Resolve storage_key strictly inside storage_root, blocking any traversal."""
    if not storage_key or "\x00" in storage_key or "\\" in storage_key or storage_key.startswith("/"):
        raise FFprobeError("invalid_storage_key", "Unsafe storage key rejected by worker.")
    posix = PurePosixPath(storage_key)
    if any(part in ("", ".", "..") for part in posix.parts):
        raise FFprobeError("invalid_storage_key", "Traversal segment rejected in storage key.")
    if posix.suffix.lower() not in _ALLOWED_EXTENSIONS:
        raise FFprobeError("invalid_storage_key", f"Disallowed media extension: {posix.suffix!r}")

    root = storage_root.resolve()
    resolved = (root / posix.as_posix()).resolve()
    if not resolved.is_relative_to(root):
        raise FFprobeError("invalid_storage_key", "Resolved storage path escapes storage root.")
    return resolved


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
    import json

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


async def probe_video_metadata(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Extract technical video metadata via FFprobe and persist results idempotently."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    storage_root = Path(str(ctx["storage_root"]))
    ffprobe_timeout = float(ctx.get("ffprobe_timeout_seconds", 30.0))
    max_duration_sec = int(ctx.get("max_video_duration_seconds", 7200))
    max_tries = int(ctx.get("max_tries", 3))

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

            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'probing', percent = 20, attempt = :attempt,
                        started_at = COALESCE(started_at, :now), updated_at = :now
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
                stage="probing",
                message=f"Starting FFprobe metadata inspection (attempt {job_try}).",
            )

    work_dir = Path(tempfile.mkdtemp(prefix=f"cia_probe_{payload.video_id}_"))
    try:
        src_path = resolve_confined_storage_path(storage_root, payload.storage_key)
        if not src_path.is_file():
            raise FFprobeError("missing_source_file", "Source video file missing from storage.")

        staged_copy = work_dir / f"source{src_path.suffix.lower()}"
        shutil.copy2(src_path, staged_copy)

        meta = await run_ffprobe(staged_copy, timeout_seconds=ffprobe_timeout)
        if meta.duration_ms > max_duration_sec * 1000:
            raise FFprobeError(
                "duration_exceeded",
                f"Video duration {meta.duration_ms / 1000:.1f}s exceeds limit of {max_duration_sec}s.",
                retryable=False,
            )

        completed_at = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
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
                    message="FFprobe metadata extraction completed.",
                    detail={
                        "duration_ms": meta.duration_ms,
                        "resolution": f"{meta.width}x{meta.height}",
                        "has_audio": meta.has_audio,
                    },
                )

        return {"status": "completed", "job_id": str(payload.job_id), "duration_ms": meta.duration_ms}

    except FFprobeError as exc:
        err_now = datetime.now(timezone.utc)
        if exc.retryable and job_try < max_tries:
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = 'probing', error_code = :code,
                                error_detail = :detail, updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {"code": exc.code, "detail": exc.message, "now": err_now, "job_id": payload.job_id},
                    )
                    await _append_job_event(
                        session,
                        job_id=payload.job_id,
                        video_id=payload.video_id,
                        status="retrying",
                        stage="probing",
                        message=f"Retryable error ({exc.code}); scheduling retry.",
                    )
            raise Retry(defer=min(10, job_try * 2)) from exc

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
                    {"detail": exc.message, "now": err_now, "video_id": payload.video_id},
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
                    {"code": exc.code, "detail": exc.message, "now": err_now, "job_id": payload.job_id},
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="failed",
                    stage="failed",
                    message=exc.message,
                    detail={"error_code": exc.code},
                )
        logger.warning(
            "Video metadata probe failed",
            extra={"extra_fields": {"job_id": str(payload.job_id), "error_code": exc.code}},
        )
        return {"status": "failed", "job_id": str(payload.job_id), "error_code": exc.code}

    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
