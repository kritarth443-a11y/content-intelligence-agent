from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any
import uuid

from arq import Retry
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.intelligence import (
    ContentIntelligenceEngine,
    EngineStageUpdate,
    IntelligenceEngineConfig,
    LLMError,
    LLMProvider,
    LLMUsageTelemetry,
    RawTranscriptSegmentInput,
    create_llm_provider,
    redact_secrets,
)
from app.security.tenant_guard import verify_video_workspace_ownership

logger = logging.getLogger(__name__)


class AnalyzeContentPayload(BaseModel):
    """Validated ARQ payload for Phase 6 hierarchical transcript intelligence."""

    job_id: uuid.UUID
    analysis_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID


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


async def _record_usage_telemetry(
    session: AsyncSession,
    *,
    payload: AnalyzeContentPayload,
    records: tuple[LLMUsageTelemetry, ...] | list[LLMUsageTelemetry],
    now: datetime,
) -> None:
    for item in records:
        await session.execute(
            text(
                """
                INSERT INTO llm_usage_records (
                    id, workspace_id, analysis_id, job_id, stage, provider, model,
                    input_tokens, output_tokens, estimated_cost_usd, latency_ms,
                    status, error_code, created_at
                )
                VALUES (
                    :id, :workspace_id, :analysis_id, :job_id, :stage, :provider, :model,
                    :input_tokens, :output_tokens, :estimated_cost_usd, :latency_ms,
                    :status, :error_code, :created_at
                )
                """
            ),
            {
                "id": uuid.uuid4(),
                "workspace_id": payload.workspace_id,
                "analysis_id": payload.analysis_id,
                "job_id": payload.job_id,
                "stage": item.stage,
                "provider": item.provider,
                "model": item.model,
                "input_tokens": item.input_tokens,
                "output_tokens": item.output_tokens,
                "estimated_cost_usd": item.estimated_cost_usd,
                "latency_ms": item.latency_ms,
                "status": item.status,
                "error_code": item.error_code,
                "created_at": now,
            },
        )


def _resolve_llm_provider(ctx: dict[str, Any]) -> LLMProvider:
    override = ctx.get("llm_provider_instance")
    if override is not None:
        return override  # type: ignore[return-value]
    provider = str(ctx.get("llm_provider", "gemini"))
    env = str(ctx.get("env", "development"))
    kwargs: dict[str, Any] = {}
    if ctx.get("llm_model_id"):
        kwargs["model_name"] = str(ctx["llm_model_id"])
    return create_llm_provider(provider, env=env, **kwargs)


def _build_initial_review_state(
    *,
    repeated_ids: list[str],
    unnecessary_ids: list[str],
    moment_ids: list[str],
    timestamp_iso: str,
) -> dict[str, dict[str, object]]:
    state: dict[str, dict[str, object]] = {}
    for fid in [*repeated_ids, *unnecessary_ids, *moment_ids]:
        state[fid] = {
            "decision": "pending",
            "note": None,
            "updated_at": timestamp_iso,
        }
    return state


async def analyze_video_content(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Execute Phase 6 hierarchical content intelligence on a completed Transcript."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    max_tries = int(ctx.get("max_tries", 3))

    payload = AnalyzeContentPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    raw_segments: list[RawTranscriptSegmentInput] = []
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
                    "Analysis ProcessingJob not found; skipping",
                    extra={"extra_fields": {"job_id": str(payload.job_id)}},
                )
                return {"status": "missing", "job_id": str(payload.job_id)}

            if str(job_row[0]) in {"completed", "cancelled"}:
                return {"status": str(job_row[0]), "job_id": str(payload.job_id), "skipped": True}

            await verify_video_workspace_ownership(
                session,
                video_id=payload.video_id,
                project_id=payload.project_id,
                expected_workspace_id=payload.workspace_id,
            )

            tr_row = (
                await session.execute(
                    text("SELECT status FROM transcripts WHERE id = :transcript_id"),
                    {"transcript_id": payload.transcript_id},
                )
            ).first()
            if tr_row is None or str(tr_row[0]) != "completed":
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="transcript_not_completed",
                    error_message="Completed transcript is required before running content intelligence.",
                    now=now,
                )

            seg_rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, segment_index, start_ms, end_ms, text, speaker_label, confidence
                        FROM transcript_segments
                        WHERE transcript_id = :transcript_id
                        ORDER BY segment_index ASC
                        """
                    ),
                    {"transcript_id": payload.transcript_id},
                )
            ).all()

            for r in seg_rows:
                raw_segments.append(
                    RawTranscriptSegmentInput(
                        segment_id=str(r[0]),
                        segment_index=int(r[1]),
                        start_ms=int(r[2]),
                        end_ms=int(r[3]),
                        text=str(r[4]),
                        speaker_label=str(r[5]) if r[5] is not None else None,
                        confidence=float(r[6]) if r[6] is not None else None,
                    )
                )

            if not raw_segments:
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="empty_transcript",
                    error_message="Transcript contains zero speech segments to analyze.",
                    now=now,
                )

            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'preparing', percent = 10,
                        attempt = :attempt, started_at = COALESCE(started_at, :now), updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"attempt": job_try, "now": now, "job_id": payload.job_id},
            )
            await session.execute(
                text(
                    """
                    UPDATE content_analyses
                    SET status = 'processing', error_code = NULL, error_message = NULL, updated_at = :now
                    WHERE id = :analysis_id
                    """
                ),
                {"now": now, "analysis_id": payload.analysis_id},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="preparing",
                message=f"Starting Phase 6 content intelligence analysis (attempt {job_try}).",
                detail={"transcript_id": str(payload.transcript_id), "segment_count": len(raw_segments)},
            )

    async def _on_stage(update: EngineStageUpdate) -> None:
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
                    raise LLMError("analysis_cancelled", "Analysis job cancelled externally.", retryable=False)

                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET stage = :stage, percent = :percent, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "stage": update.stage,
                        "percent": update.percent,
                        "now": stage_now,
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="processing",
                    stage=update.stage,
                    message=update.message,
                )

    engine_cfg = IntelligenceEngineConfig(
        max_repair_attempts=int(ctx.get("llm_max_repair_attempts", 2)),
        request_timeout_seconds=float(ctx.get("llm_timeout_seconds", 60.0)),
        max_llm_calls_per_analysis=int(ctx.get("max_llm_calls_per_analysis", 24)),
        max_estimated_cost_usd_per_analysis=Decimal(
            str(ctx.get("max_estimated_cost_usd_per_analysis", "0.50"))
        ),
    )
    engine: ContentIntelligenceEngine = ctx.get("intelligence_engine") or ContentIntelligenceEngine(
        engine_cfg
    )

    try:
        provider = _resolve_llm_provider(ctx)
        exec_res = await engine.analyze(raw_segments, provider=provider, observer=_on_stage)
        result = exec_res.result

        done_now = datetime.now(timezone.utc)
        done_iso = done_now.isoformat()

        review_state = _build_initial_review_state(
            repeated_ids=[r.id for r in result.repeated_sections],
            unnecessary_ids=[u.id for u in result.potentially_unnecessary_sections],
            moment_ids=[m.id for m in result.key_moments],
            timestamp_iso=done_iso,
        )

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

                await _record_usage_telemetry(
                    session,
                    payload=payload,
                    records=exec_res.telemetry,
                    now=done_now,
                )

                await session.execute(
                    text(
                        """
                        UPDATE content_analyses
                        SET status = 'completed',
                            provider = :provider,
                            model = :model,
                            prompt_version = :prompt_version,
                            schema_version = :schema_version,
                            input_transcript_hash = :input_transcript_hash,
                            overall_summary = :overall_summary,
                            topics = CAST(:topics AS json),
                            key_moments = CAST(:key_moments AS json),
                            repeated_sections = CAST(:repeated_sections AS json),
                            unnecessary_sections = CAST(:unnecessary_sections AS json),
                            important_timestamps = CAST(:important_timestamps AS json),
                            uncertainty_notes = CAST(:uncertainty_notes AS json),
                            validation_warnings = CAST(:validation_warnings AS json),
                            human_review_state = CAST(:human_review_state AS json),
                            overall_confidence = :overall_confidence,
                            is_complete = TRUE,
                            error_code = NULL,
                            error_message = NULL,
                            updated_at = :now
                        WHERE id = :analysis_id
                        """
                    ),
                    {
                        "provider": provider.provider_name,
                        "model": provider.model_name,
                        "prompt_version": result.prompt_version,
                        "schema_version": result.schema_version,
                        "input_transcript_hash": exec_res.input_transcript_hash,
                        "overall_summary": result.overall_summary,
                        "topics": json.dumps([t.model_dump(mode="json") for t in result.main_topics]),
                        "key_moments": json.dumps([k.model_dump(mode="json") for k in result.key_moments]),
                        "repeated_sections": json.dumps(
                            [r.model_dump(mode="json") for r in result.repeated_sections]
                        ),
                        "unnecessary_sections": json.dumps(
                            [u.model_dump(mode="json") for u in result.potentially_unnecessary_sections]
                        ),
                        "important_timestamps": json.dumps(
                            [ts.model_dump(mode="json") for ts in result.important_timestamps]
                        ),
                        "uncertainty_notes": json.dumps(result.uncertainty_notes),
                        "validation_warnings": json.dumps(result.validation_warnings),
                        "human_review_state": json.dumps(review_state),
                        "overall_confidence": result.overall_confidence,
                        "now": done_now,
                        "analysis_id": payload.analysis_id,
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
                    {"now": done_now, "job_id": payload.job_id},
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="completed",
                    stage="completed",
                    message=f"Content intelligence completed ({exec_res.mode}, {exec_res.chunks_processed} chunks).",
                    detail={
                        "analysis_id": str(payload.analysis_id),
                        "mode": exec_res.mode,
                        "chunks_processed": exec_res.chunks_processed,
                        "topics_count": len(result.main_topics),
                        "key_moments_count": len(result.key_moments),
                        "unnecessary_count": len(result.potentially_unnecessary_sections),
                    },
                )

        return {
            "status": "completed",
            "job_id": str(payload.job_id),
            "analysis_id": str(payload.analysis_id),
            "mode": exec_res.mode,
        }

    except LLMError as exc:
        if exc.code == "analysis_cancelled":
            return {"status": "cancelled", "job_id": str(payload.job_id)}

        err_now = datetime.now(timezone.utc)
        sanitized = " ".join(redact_secrets(exc.message).split())[:500]

        if exc.telemetry_records:
            async with session_factory() as session:
                async with session.begin():
                    await _record_usage_telemetry(
                        session,
                        payload=payload,
                        records=exc.telemetry_records,
                        now=err_now,
                    )

        if exc.retryable and job_try < max_tries:
            backoff_seconds = min(30, (2 ** max(0, job_try - 1)) * 2)
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = 'mapping_chunks', error_code = :code,
                                error_detail = :detail, updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {"code": exc.code, "detail": sanitized, "now": err_now, "job_id": payload.job_id},
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE content_analyses
                            SET status = 'retrying', error_code = :code, error_message = :detail,
                                updated_at = :now
                            WHERE id = :analysis_id
                            """
                        ),
                        {
                            "code": exc.code,
                            "detail": sanitized,
                            "now": err_now,
                            "analysis_id": payload.analysis_id,
                        },
                    )
                    await _append_job_event(
                        session,
                        job_id=payload.job_id,
                        video_id=payload.video_id,
                        status="retrying",
                        stage="mapping_chunks",
                        message=f"Retryable LLM error ({exc.code}); retrying in {backoff_seconds}s.",
                        detail={"error_code": exc.code, "backoff_seconds": backoff_seconds},
                    )
            raise Retry(defer=backoff_seconds) from exc

        async with session_factory() as session:
            async with session.begin():
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=sanitized,
                    now=err_now,
                )


async def _fail_permanently(
    session: AsyncSession,
    *,
    payload: AnalyzeContentPayload,
    error_code: str,
    error_message: str,
    now: datetime,
) -> dict[str, Any]:
    await session.execute(
        text(
            """
            UPDATE content_analyses
            SET status = 'failed', is_complete = FALSE, error_code = :code,
                error_message = :detail, updated_at = :now
            WHERE id = :analysis_id
            """
        ),
        {
            "code": error_code,
            "detail": error_message,
            "now": now,
            "analysis_id": payload.analysis_id,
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
            "now": now,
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
        detail={"error_code": error_code},
    )
    return {
        "status": "failed",
        "job_id": str(payload.job_id),
        "error_code": error_code,
    }
