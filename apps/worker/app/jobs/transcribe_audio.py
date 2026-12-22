from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import shutil
from typing import Any
import uuid

from arq import Retry
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.media import (
    MediaErrorCode,
    MediaProcessingError,
    TempMediaWorkspace,
    resolve_confined_storage_path,
)
from app.transcription import (
    AudioInputError,
    EmptySpeechError,
    TranscriptionBackend,
    TranscriptionError,
    TranscriptionRequest,
    TranscriptionResult,
    create_transcription_backend,
)
from app.security.tenant_guard import verify_video_workspace_ownership
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace

logger = logging.getLogger(__name__)

_AUDIO_EXTENSIONS: frozenset[str] = frozenset({".wav"})


class TranscribeAudioPayload(BaseModel):
    """Validated payload for the Phase 5 ARQ audio transcription job."""

    job_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    audio_asset_id: uuid.UUID | None = None
    audio_storage_key: str = Field(min_length=1, max_length=512)
    language_hint: str | None = Field(default=None, max_length=16)
    vad_filter: bool = True
    workspace_id: uuid.UUID | None = None


def _sanitize_error_detail(message: str) -> str:
    return " ".join(message.split())[:500]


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


async def _update_stage(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    job_id: uuid.UUID,
    video_id: uuid.UUID,
    stage: str,
    percent: int,
    message: str,
    detail: dict[str, Any] | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        async with session.begin():
            row = (
                await session.execute(
                    text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                    {"job_id": job_id},
                )
            ).first()
            if row is not None and str(row[0]) == "cancelled":
                raise MediaProcessingError(
                    MediaErrorCode.CANCELLED,
                    "Transcription job cancelled externally.",
                    retryable=False,
                    stage=stage,
                )

            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET stage = :stage, percent = :percent, updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"stage": stage, "percent": percent, "now": now, "job_id": job_id},
            )
            await _append_job_event(
                session,
                job_id=job_id,
                video_id=video_id,
                status="processing",
                stage=stage,
                message=message,
                detail=detail,
            )


async def _persist_completed_transcript(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    payload: TranscribeAudioPayload,
    result: TranscriptionResult,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    total_words = sum(len(seg.text.split()) for seg in result.segments)
    segment_count = len(result.segments)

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

            # Clear prior segments inside this atomic transaction so retries stay idempotent.
            await session.execute(
                text("DELETE FROM transcript_segments WHERE transcript_id = :transcript_id"),
                {"transcript_id": payload.transcript_id},
            )

            for seg in result.segments:
                await session.execute(
                    text(
                        """
                        INSERT INTO transcript_segments (
                            id, transcript_id, segment_index, start_ms, end_ms,
                            text, language, avg_logprob, confidence, no_speech_prob,
                            speaker_label, created_at
                        )
                        VALUES (
                            :id, :transcript_id, :segment_index, :start_ms, :end_ms,
                            :text, :language, :avg_logprob, :confidence, :no_speech_prob,
                            :speaker_label, :created_at
                        )
                        """
                    ),
                    {
                        "id": uuid.uuid4(),
                        "transcript_id": payload.transcript_id,
                        "segment_index": seg.segment_index,
                        "start_ms": seg.start_ms,
                        "end_ms": seg.end_ms,
                        "text": seg.text,
                        "language": seg.language,
                        "avg_logprob": seg.avg_logprob,
                        "confidence": seg.confidence,
                        "no_speech_prob": seg.no_speech_prob,
                        "speaker_label": seg.speaker_label,
                        "created_at": now,
                    },
                )

            await session.execute(
                text(
                    """
                    UPDATE transcripts
                    SET provider = :provider,
                        model_name = :model_name,
                        language = :language,
                        language_probability = :language_probability,
                        status = 'completed',
                        duration_ms = :duration_ms,
                        segment_count = :segment_count,
                        word_count = :word_count,
                        warnings_json = CAST(:warnings_json AS json),
                        limitation_note = :limitation_note,
                        error_code = NULL,
                        error_message = NULL,
                        updated_at = :now
                    WHERE id = :transcript_id
                    """
                ),
                {
                    "provider": result.provider,
                    "model_name": result.model_name,
                    "language": result.language,
                    "language_probability": result.language_probability,
                    "duration_ms": result.duration_ms,
                    "segment_count": segment_count,
                    "word_count": total_words,
                    "warnings_json": json.dumps(list(result.warnings)),
                    "limitation_note": result.limitation_notes,
                    "now": now,
                    "transcript_id": payload.transcript_id,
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
                {"now": now, "job_id": payload.job_id},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="completed",
                stage="completed",
                message=(
                    f"Transcription completed ({segment_count} segments, language={result.language})."
                    if segment_count > 0
                    else "Transcription completed with no intelligible speech detected."
                ),
                detail={
                    "transcript_id": str(payload.transcript_id),
                    "provider": result.provider,
                    "model_name": result.model_name,
                    "language": result.language,
                    "segment_count": segment_count,
                    "word_count": total_words,
                    "warnings": list(result.warnings),
                },
            )

    return {
        "status": "completed",
        "job_id": str(payload.job_id),
        "transcript_id": str(payload.transcript_id),
        "segment_count": segment_count,
        "language": result.language,
    }


def _resolve_backend(ctx: dict[str, Any]) -> TranscriptionBackend:
    override = ctx.get("transcription_backend")
    if override is not None:
        return override  # type: ignore[return-value]

    provider = str(ctx.get("transcription_provider", "faster_whisper"))
    env = str(ctx.get("env", "development"))
    return create_transcription_backend(
        provider,
        env=env,
        model_size=str(ctx.get("transcription_model_size", "base")),
        device=str(ctx.get("transcription_device", "cpu")),
        compute_type=str(ctx.get("transcription_compute_type", "int8")),
        cpu_threads=int(ctx.get("transcription_cpu_threads", 0)),
        download_root=ctx.get("transcription_download_root"),
        vad_filter=bool(ctx.get("transcription_vad_filter", True)),
    )


async def transcribe_video_audio(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Run speech transcription over a verified Phase 4 audio asset idempotently."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    storage_root = Path(str(ctx["storage_root"]))
    temp_root_raw = ctx.get("media_temp_root")
    temp_root = Path(str(temp_root_raw)) if temp_root_raw else None
    max_tries = int(ctx.get("max_tries", 3))
    timeout_seconds = float(ctx.get("transcription_timeout_seconds", 600.0))

    payload = TranscribeAudioPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            job_row = (
                await session.execute(
                    text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                    {"job_id": payload.job_id},
                )
            ).first()
            if job_row is None:
                logger.warning(
                    "Transcription ProcessingJob not found; skipping",
                    extra={"extra_fields": {"job_id": str(payload.job_id)}},
                )
                return {"status": "missing", "job_id": str(payload.job_id)}

            current_job_status = str(job_row[0])
            if current_job_status in {"completed", "cancelled"}:
                return {"status": current_job_status, "job_id": str(payload.job_id), "skipped": True}

            verified_wid = await verify_video_workspace_ownership(
                session,
                video_id=payload.video_id,
                project_id=payload.project_id,
                expected_workspace_id=payload.workspace_id,
            )
            assert_storage_key_belongs_to_workspace(
                payload.audio_storage_key, verified_wid, allow_legacy_prefixes=True
            )

            asset_row = (
                await session.execute(
                    text(
                        "SELECT id, storage_key FROM video_assets "
                        "WHERE video_id = :video_id AND asset_kind = 'audio' LIMIT 1"
                    ),
                    {"video_id": payload.video_id},
                )
            ).first()
            if asset_row is None:
                err_msg = "Audio asset is not ready or video has no extracted audio track."
                await session.execute(
                    text(
                        """
                        UPDATE transcripts
                        SET status = 'failed', error_code = 'audio_input_invalid',
                            error_message = :msg, updated_at = :now
                        WHERE id = :transcript_id
                        """
                    ),
                    {"msg": err_msg, "now": now, "transcript_id": payload.transcript_id},
                )
                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET status = 'failed', stage = 'failed', error_code = 'audio_input_invalid',
                            error_detail = :msg, completed_at = :now, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {"msg": err_msg, "now": now, "job_id": payload.job_id},
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="failed",
                    stage="failed",
                    message=err_msg,
                    detail={"error_code": "audio_input_invalid"},
                )
                return {
                    "status": "failed",
                    "job_id": str(payload.job_id),
                    "error_code": "audio_input_invalid",
                }

            resolved_audio_key = str(asset_row[1]) if asset_row[1] else payload.audio_storage_key

            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'loading_audio', percent = 15,
                        attempt = :attempt, started_at = COALESCE(started_at, :now), updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"attempt": job_try, "now": now, "job_id": payload.job_id},
            )
            await session.execute(
                text(
                    """
                    UPDATE transcripts
                    SET status = 'processing', error_code = NULL, error_message = NULL, updated_at = :now
                    WHERE id = :transcript_id
                    """
                ),
                {"now": now, "transcript_id": payload.transcript_id},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="loading_audio",
                message=f"Starting Phase 5 speech transcription (attempt {job_try}).",
            )

    current_stage = "loading_audio"
    try:
        audio_source = resolve_confined_storage_path(
            storage_root,
            resolved_audio_key,
            allowed_extensions=_AUDIO_EXTENSIONS,
        )
        if not audio_source.is_file():
            raise AudioInputError(f"Audio file not found in storage: {audio_source.name}")

        with TempMediaWorkspace(
            video_id=payload.video_id,
            temp_root=temp_root,
            prefix="cia_transcribe_",
        ) as workspace:
            staged_audio = workspace.source_dir / "audio.wav"
            shutil.copy2(audio_source, staged_audio)

            current_stage = "transcribing"
            await _update_stage(
                session_factory,
                job_id=payload.job_id,
                video_id=payload.video_id,
                stage="transcribing",
                percent=45,
                message="Running speech-to-text transcription on normalized WAV audio.",
            )

            backend = _resolve_backend(ctx)
            request = TranscriptionRequest(
                project_id=payload.project_id,
                video_id=payload.video_id,
                audio_path=staged_audio,
                audio_asset_id=payload.audio_asset_id,
                allowed_root=workspace.root,
                language_hint=payload.language_hint,
                vad_filter=payload.vad_filter,
                timeout_seconds=timeout_seconds,
            )
            try:
                result = await backend.transcribe(request)
            except EmptySpeechError:
                # Handle pure silence / zero speech gracefully with a transparent warning record.
                result = TranscriptionResult(
                    provider=getattr(backend, "provider_name", "faster_whisper"),
                    model_name=str(ctx.get("transcription_model_size", "base")),
                    language=payload.language_hint or "unknown",
                    language_probability=None,
                    duration_ms=0,
                    segments=(),
                    warnings=("no_speech_detected",),
                    limitation_notes=(
                        "No intelligible speech detected; audio may be silent or non-vocal."
                    ),
                )

        current_stage = "persisting_transcript"
        await _update_stage(
            session_factory,
            job_id=payload.job_id,
            video_id=payload.video_id,
            stage="persisting_transcript",
            percent=85,
            message="Saving timestamped transcript segments to PostgreSQL.",
        )
        return await _persist_completed_transcript(
            session_factory,
            payload=payload,
            result=result,
        )

    except MediaProcessingError as exc:
        if exc.code == MediaErrorCode.CANCELLED:
            return {"status": "cancelled", "job_id": str(payload.job_id)}
        sanitized = _sanitize_error_detail(exc.message)
        return await _handle_failure(
            session_factory,
            payload=payload,
            error_code=exc.code,
            error_message=sanitized,
            stage=exc.stage or current_stage,
            retryable=exc.retryable,
            job_try=job_try,
            max_tries=max_tries,
        )

    except TranscriptionError as exc:
        sanitized = _sanitize_error_detail(exc.message)
        return await _handle_failure(
            session_factory,
            payload=payload,
            error_code=exc.code,
            error_message=sanitized,
            stage=current_stage,
            retryable=exc.retryable,
            job_try=job_try,
            max_tries=max_tries,
        )


async def _handle_failure(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    payload: TranscribeAudioPayload,
    error_code: str,
    error_message: str,
    stage: str,
    retryable: bool,
    job_try: int,
    max_tries: int,
) -> dict[str, Any]:
    err_now = datetime.now(timezone.utc)
    if retryable and job_try < max_tries:
        backoff_seconds = min(30, (2 ** max(0, job_try - 1)) * 2)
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
                        "stage": stage,
                        "code": error_code,
                        "detail": error_message,
                        "now": err_now,
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="retrying",
                    stage=stage,
                    message=f"Retryable transcription error ({error_code}); retrying in {backoff_seconds}s.",
                    detail={"error_code": error_code, "backoff_seconds": backoff_seconds},
                )
        raise Retry(defer=backoff_seconds)

    async with session_factory() as session:
        async with session.begin():
            await session.execute(
                text(
                    """
                    UPDATE transcripts
                    SET status = 'failed', error_code = :code,
                        error_message = :detail, updated_at = :now
                    WHERE id = :transcript_id
                    """
                ),
                {
                    "code": error_code,
                    "detail": error_message,
                    "now": err_now,
                    "transcript_id": payload.transcript_id,
                },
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
                    "code": error_code,
                    "detail": error_message,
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
                message=error_message,
                detail={"error_code": error_code, "failed_stage": stage, "retryable": retryable},
            )

    logger.warning(
        "Audio transcription job failed",
        extra={
            "extra_fields": {
                "job_id": str(payload.job_id),
                "transcript_id": str(payload.transcript_id),
                "error_code": error_code,
            }
        },
    )
    return {
        "status": "failed",
        "job_id": str(payload.job_id),
        "error_code": error_code,
    }
