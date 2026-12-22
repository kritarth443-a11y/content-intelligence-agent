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

from app.clips.engine import ClipDiscoveryEngine, ClipEngineConfig, ClipStageUpdate
from app.clips.prompts import CLIP_PROMPT_VERSION
from app.clips.schemas import CLIP_SCHEMA_VERSION, RUBRIC_WEIGHTS
from app.intelligence.prep import RawTranscriptSegmentInput
from app.intelligence.providers import (
    LLMError,
    LLMProvider,
    LLMUsageTelemetry,
    create_llm_provider,
    redact_secrets,
)
from app.security.tenant_guard import verify_video_workspace_ownership

logger = logging.getLogger(__name__)


class DiscoverClipsPayload(BaseModel):
    """Validated ARQ payload for Phase 7 clip candidate discovery & scoring."""

    job_id: uuid.UUID
    clip_run_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    target_min_duration_ms: int = Field(default=20_000, ge=5_000, le=180_000)
    target_max_duration_ms: int = Field(default=60_000, ge=5_000, le=180_000)
    max_candidates: int = Field(default=12, ge=1, le=50)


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
    payload: DiscoverClipsPayload,
    records: tuple[LLMUsageTelemetry, ...] | list[LLMUsageTelemetry],
    now: datetime,
) -> None:
    for item in records:
        await session.execute(
            text(
                """
                INSERT INTO llm_usage_records (
                    id, workspace_id, analysis_id, clip_run_id, job_id, stage, provider, model,
                    input_tokens, output_tokens, estimated_cost_usd, latency_ms,
                    status, error_code, created_at
                )
                VALUES (
                    :id, :workspace_id, NULL, :clip_run_id, :job_id, :stage, :provider, :model,
                    :input_tokens, :output_tokens, :estimated_cost_usd, :latency_ms,
                    :status, :error_code, :created_at
                )
                """
            ),
            {
                "id": uuid.uuid4(),
                "workspace_id": payload.workspace_id,
                "clip_run_id": payload.clip_run_id,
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


async def _fail_permanently(
    session: AsyncSession,
    *,
    payload: DiscoverClipsPayload,
    error_code: str,
    error_message: str,
    now: datetime,
    telemetry: tuple[LLMUsageTelemetry, ...] | list[LLMUsageTelemetry] = (),
) -> dict[str, Any]:
    safe_msg = redact_secrets(error_message)[:500]
    await _record_usage_telemetry(session, payload=payload, records=telemetry, now=now)
    await session.execute(
        text(
            """
            UPDATE clip_runs
            SET status = 'failed', error_code = :error_code, error_message = :error_message,
                updated_at = :now
            WHERE id = :clip_run_id
            """
        ),
        {
            "error_code": error_code,
            "error_message": safe_msg,
            "now": now,
            "clip_run_id": payload.clip_run_id,
        },
    )
    await session.execute(
        text(
            """
            UPDATE processing_jobs
            SET status = 'failed', stage = 'failed', error_code = :error_code,
                error_message = :error_message, completed_at = :now, updated_at = :now
            WHERE id = :job_id
            """
        ),
        {
            "error_code": error_code,
            "error_message": safe_msg,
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
        message=safe_msg,
        detail={"clip_run_id": str(payload.clip_run_id), "error_code": error_code},
    )
    return {
        "status": "failed",
        "job_id": str(payload.job_id),
        "clip_run_id": str(payload.clip_run_id),
        "error_code": error_code,
    }


def _coerce_json_field(val: Any, default: Any) -> Any:
    if val is None:
        return default
    if isinstance(val, (list, dict)):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except ValueError:
            return default
    return default


async def discover_video_clips(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Execute Phase 7 short-form clip candidate discovery, scoring, and ranking."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    max_tries = int(ctx.get("max_tries", 3))

    payload = DiscoverClipsPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    raw_segments: list[RawTranscriptSegmentInput] = []
    analysis_payload: dict[str, object] | None = None
    resolved_analysis_id: uuid.UUID | None = payload.analysis_id
    video_duration_ms = 0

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
                    "Clip discovery ProcessingJob not found; skipping",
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
                    text("SELECT status, duration_ms FROM transcripts WHERE id = :transcript_id"),
                    {"transcript_id": payload.transcript_id},
                )
            ).first()
            if tr_row is None or str(tr_row[0]) != "completed":
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="transcript_not_completed",
                    error_message="Completed transcript is required before clip discovery.",
                    now=now,
                )
            if tr_row[1] is not None:
                video_duration_ms = int(tr_row[1])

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
                end_ms = int(r[3])
                if end_ms > video_duration_ms:
                    video_duration_ms = end_ms
                raw_segments.append(
                    RawTranscriptSegmentInput(
                        segment_id=str(r[0]),
                        segment_index=int(r[1]),
                        start_ms=int(r[2]),
                        end_ms=end_ms,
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
                    error_message="Transcript contains zero speech segments for clip discovery.",
                    now=now,
                )

            if resolved_analysis_id is not None:
                an_row = (
                    await session.execute(
                        text(
                            """
                            SELECT id, topics, key_moments, unnecessary_sections, important_timestamps
                            FROM content_analyses
                            WHERE id = :analysis_id AND status = 'completed'
                            """
                        ),
                        {"analysis_id": resolved_analysis_id},
                    )
                ).first()
            else:
                an_row = (
                    await session.execute(
                        text(
                            """
                            SELECT id, topics, key_moments, unnecessary_sections, important_timestamps
                            FROM content_analyses
                            WHERE video_id = :video_id AND status = 'completed'
                            ORDER BY created_at DESC
                            LIMIT 1
                            """
                        ),
                        {"video_id": payload.video_id},
                    )
                ).first()

            if an_row is not None:
                resolved_analysis_id = (
                    an_row[0] if isinstance(an_row[0], uuid.UUID) else uuid.UUID(str(an_row[0]))
                )
                analysis_payload = {
                    "topics": _coerce_json_field(an_row[1], []),
                    "key_moments": _coerce_json_field(an_row[2], []),
                    "unnecessary_sections": _coerce_json_field(an_row[3], []),
                    "important_timestamps": _coerce_json_field(an_row[4], []),
                }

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
                    UPDATE clip_runs
                    SET status = 'processing', analysis_id = :analysis_id,
                        error_code = NULL, error_message = NULL, updated_at = :now
                    WHERE id = :clip_run_id
                    """
                ),
                {
                    "analysis_id": resolved_analysis_id,
                    "now": now,
                    "clip_run_id": payload.clip_run_id,
                },
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="preparing",
                message=f"Starting Phase 7 clip discovery attempt {job_try}/{max_tries}.",
                detail={"clip_run_id": str(payload.clip_run_id)},
            )

    try:
        provider = _resolve_llm_provider(ctx)
    except LLMError as exc:
        async with session_factory() as session:
            async with session.begin():
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=exc.message,
                    now=datetime.now(timezone.utc),
                )

    use_llm = bool(ctx.get("use_llm_clip_scoring", True))
    engine_cfg = ClipEngineConfig(
        target_min_duration_ms=payload.target_min_duration_ms,
        target_max_duration_ms=payload.target_max_duration_ms,
        max_candidates=payload.max_candidates,
        max_repair_attempts=int(ctx.get("llm_max_repair_attempts", 2)),
        request_timeout_seconds=float(ctx.get("llm_timeout_seconds", 60.0)),
        max_clip_llm_calls_per_run=int(ctx.get("max_clip_llm_calls_per_run", 12)),
        max_clip_estimated_cost_usd_per_run=Decimal(
            str(ctx.get("max_clip_estimated_cost_usd_per_run", "0.35"))
        ),
        use_llm_scoring=use_llm,
    )
    engine = ClipDiscoveryEngine(provider, config=engine_cfg)

    async def _on_stage(update: ClipStageUpdate) -> None:
        async with session_factory() as stage_session:
            async with stage_session.begin():
                await stage_session.execute(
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
                        "now": datetime.now(timezone.utc),
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    stage_session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="processing",
                    stage=update.stage,
                    message=update.message,
                    detail={"percent": update.percent, "clip_run_id": str(payload.clip_run_id)},
                )

    try:
        execution = await engine.run(
            raw_segments,
            duration_ms=max(1, video_duration_ms),
            analysis_payload=analysis_payload,
            analysis_id=str(resolved_analysis_id) if resolved_analysis_id else None,
            on_stage=_on_stage,
        )
    except LLMError as exc:
        err_now = datetime.now(timezone.utc)
        safe_msg = redact_secrets(exc.message)[:500]
        if exc.retryable and job_try < max_tries:
            async with session_factory() as session:
                async with session.begin():
                    await _record_usage_telemetry(
                        session, payload=payload, records=exc.telemetry_records, now=err_now
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE clip_runs
                            SET status = 'retrying', error_code = :code, error_message = :msg, updated_at = :now
                            WHERE id = :clip_run_id
                            """
                        ),
                        {"code": exc.code, "msg": safe_msg, "now": err_now, "clip_run_id": payload.clip_run_id},
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = 'retrying', error_code = :code,
                                error_message = :msg, updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {"code": exc.code, "msg": safe_msg, "now": err_now, "job_id": payload.job_id},
                    )
                    await _append_job_event(
                        session,
                        job_id=payload.job_id,
                        video_id=payload.video_id,
                        status="retrying",
                        stage="retrying",
                        message=f"Transient clip scoring failure; scheduling retry ({job_try}/{max_tries}).",
                        detail={"error_code": exc.code},
                    )
            raise Retry(defer=min(60, 5 * (2 ** max(0, job_try - 1)))) from exc

        async with session_factory() as session:
            async with session.begin():
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=safe_msg,
                    now=err_now,
                    telemetry=exc.telemetry_records,
                )

    done_now = datetime.now(timezone.utc)
    active_count = sum(1 for c in execution.candidates if not c.is_suppressed)
    suppressed_count = sum(1 for c in execution.candidates if c.is_suppressed)

    # Order kept candidates first so any suppressed_by_candidate_id FK resolves cleanly
    ordered_insert = [
        *[c for c in execution.candidates if not c.is_suppressed],
        *[c for c in execution.candidates if c.is_suppressed],
    ]
    index_to_uuid: dict[int, uuid.UUID] = {
        c.candidate_index: uuid.uuid4() for c in ordered_insert
    }

    async with session_factory() as session:
        async with session.begin():
            await _record_usage_telemetry(
                session, payload=payload, records=execution.telemetry, now=done_now
            )
            await session.execute(
                text("DELETE FROM clip_candidates WHERE clip_run_id = :clip_run_id"),
                {"clip_run_id": payload.clip_run_id},
            )
            for c in ordered_insert:
                cid = index_to_uuid[c.candidate_index]
                sup_id = (
                    index_to_uuid.get(c.suppressed_by_candidate_index)
                    if c.suppressed_by_candidate_index is not None
                    else None
                )
                await session.execute(
                    text(
                        """
                        INSERT INTO clip_candidates (
                            id, clip_run_id, workspace_id, project_id, video_id,
                            rank_order, candidate_index, source_type,
                            start_ms, end_ms, original_start_ms, original_end_ms, duration_ms,
                            title_hint, opening_hook_excerpt, transcript_excerpt,
                            segment_ids, structure_markers, scores_json, overall_score,
                            strengths, weaknesses, boundary_warnings, overlap_warnings,
                            is_suppressed, suppressed_by_candidate_id, suppression_reason,
                            review_status, reviewed_at, boundary_adjusted,
                            created_at, updated_at
                        )
                        VALUES (
                            :id, :clip_run_id, :workspace_id, :project_id, :video_id,
                            :rank_order, :candidate_index, :source_type,
                            :start_ms, :end_ms, :original_start_ms, :original_end_ms, :duration_ms,
                            :title_hint, :opening_hook_excerpt, :transcript_excerpt,
                            CAST(:segment_ids AS json), CAST(:structure_markers AS json),
                            CAST(:scores_json AS json), :overall_score,
                            CAST(:strengths AS json), CAST(:weaknesses AS json),
                            CAST(:boundary_warnings AS json), CAST(:overlap_warnings AS json),
                            :is_suppressed, :suppressed_by_candidate_id, :suppression_reason,
                            'pending', NULL, FALSE,
                            :created_at, :updated_at
                        )
                        """
                    ),
                    {
                        "id": cid,
                        "clip_run_id": payload.clip_run_id,
                        "workspace_id": payload.workspace_id,
                        "project_id": payload.project_id,
                        "video_id": payload.video_id,
                        "rank_order": c.rank_order,
                        "candidate_index": c.candidate_index,
                        "source_type": c.source_type,
                        "start_ms": c.start_ms,
                        "end_ms": c.end_ms,
                        "original_start_ms": c.original_start_ms,
                        "original_end_ms": c.original_end_ms,
                        "duration_ms": c.duration_ms,
                        "title_hint": c.title_hint[:200],
                        "opening_hook_excerpt": c.opening_hook_excerpt,
                        "transcript_excerpt": c.transcript_excerpt,
                        "segment_ids": json.dumps(c.segment_ids),
                        "structure_markers": json.dumps(c.structure_markers.model_dump()),
                        "scores_json": json.dumps(c.signals.model_dump()),
                        "overall_score": c.overall_score,
                        "strengths": json.dumps(c.strengths),
                        "weaknesses": json.dumps(c.weaknesses),
                        "boundary_warnings": json.dumps(c.boundary_warnings),
                        "overlap_warnings": json.dumps(c.overlap_warnings),
                        "is_suppressed": c.is_suppressed,
                        "suppressed_by_candidate_id": sup_id,
                        "suppression_reason": c.suppression_reason,
                        "created_at": done_now,
                        "updated_at": done_now,
                    },
                )

            await session.execute(
                text(
                    """
                    UPDATE clip_runs
                    SET status = 'completed',
                        provider = :provider,
                        model = :model,
                        prompt_version = :prompt_version,
                        schema_version = :schema_version,
                        source_mode = :source_mode,
                        input_fingerprint = :fingerprint,
                        candidate_count = :candidate_count,
                        suppressed_count = :suppressed_count,
                        rubric_weights_json = CAST(:rubric_weights AS json),
                        warnings_json = CAST(:warnings AS json),
                        error_code = NULL,
                        error_message = NULL,
                        updated_at = :now
                    WHERE id = :clip_run_id
                    """
                ),
                {
                    "provider": provider.provider_name,
                    "model": provider.model_name,
                    "prompt_version": str(ctx.get("clip_prompt_version", CLIP_PROMPT_VERSION)),
                    "schema_version": CLIP_SCHEMA_VERSION,
                    "source_mode": execution.source_mode,
                    "fingerprint": execution.input_fingerprint,
                    "candidate_count": active_count,
                    "suppressed_count": suppressed_count,
                    "rubric_weights": json.dumps(execution.rubric_weights or RUBRIC_WEIGHTS),
                    "warnings": json.dumps(list(execution.warnings)),
                    "now": done_now,
                    "clip_run_id": payload.clip_run_id,
                },
            )
            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'completed', stage = 'completed', percent = 100,
                        error_code = NULL, error_message = NULL,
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
                message=f"Clip discovery completed with {active_count} active candidate(s) and {suppressed_count} suppressed.",
                detail={
                    "clip_run_id": str(payload.clip_run_id),
                    "candidate_count": active_count,
                    "suppressed_count": suppressed_count,
                    "source_mode": execution.source_mode,
                },
            )

    return {
        "status": "completed",
        "job_id": str(payload.job_id),
        "clip_run_id": str(payload.clip_run_id),
        "candidate_count": active_count,
        "suppressed_count": suppressed_count,
        "source_mode": execution.source_mode,
    }
