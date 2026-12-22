from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any, Literal
import uuid

from arq import Retry
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.intelligence.prep import RawTranscriptSegmentInput
from app.intelligence.providers import (
    LLMError,
    LLMProvider,
    LLMUsageTelemetry,
    create_llm_provider,
    redact_secrets,
)
from app.publishing.engine import (
    PublishingEngine,
    PublishingEngineConfig,
    PublishingStageUpdate,
)
from app.publishing.prompts import PUBLISHING_PROMPT_VERSION
from app.publishing.schemas import (
    PUBLISHING_SCHEMA_VERSION,
    PlatformName,
    PublishingContentResult,
    PublishingTone,
    PublishingVideoPurpose,
    SectionKey,
)
from app.security.tenant_guard import verify_video_workspace_ownership

logger = logging.getLogger(__name__)


class GeneratePublishingPayload(BaseModel):
    """Validated ARQ payload for Phase 8 clip publishing content generation."""

    job_id: uuid.UUID
    publishing_package_id: uuid.UUID
    clip_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    transcript_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    mode: Literal["full", "section"] = "full"
    section_key: SectionKey | None = None
    video_purpose: PublishingVideoPurpose = "educational"
    target_platforms: list[PlatformName] = Field(
        default_factory=lambda: ["youtube_shorts", "instagram_reels", "linkedin"]
    )
    tone: PublishingTone = "informative"
    audience: str | None = Field(default=None, max_length=200)
    instruction_note: str | None = Field(default=None, max_length=240)
    overwrite_user_edits: bool = False
    use_heuristic_fallback: bool = False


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
    payload: GeneratePublishingPayload,
    records: tuple[LLMUsageTelemetry, ...] | list[LLMUsageTelemetry],
    now: datetime,
) -> None:
    for item in records:
        await session.execute(
            text(
                """
                INSERT INTO llm_usage_records (
                    id, workspace_id, analysis_id, clip_run_id, publishing_package_id, job_id,
                    stage, provider, model, input_tokens, output_tokens, estimated_cost_usd,
                    latency_ms, status, error_code, created_at
                )
                VALUES (
                    :id, :workspace_id, NULL, NULL, :publishing_package_id, :job_id,
                    :stage, :provider, :model, :input_tokens, :output_tokens, :estimated_cost_usd,
                    :latency_ms, :status, :error_code, :created_at
                )
                """
            ),
            {
                "id": uuid.uuid4(),
                "workspace_id": payload.workspace_id,
                "publishing_package_id": payload.publishing_package_id,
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


async def _fail_permanently(
    session: AsyncSession,
    *,
    payload: GeneratePublishingPayload,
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
            UPDATE publishing_packages
            SET status = 'failed', error_code = :error_code, error_message = :error_message,
                updated_at = :now
            WHERE id = :publishing_package_id
            """
        ),
        {
            "error_code": error_code,
            "error_message": safe_msg,
            "now": now,
            "publishing_package_id": payload.publishing_package_id,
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
        detail={
            "publishing_package_id": str(payload.publishing_package_id),
            "error_code": error_code,
        },
    )
    return {
        "status": "failed",
        "job_id": str(payload.job_id),
        "publishing_package_id": str(payload.publishing_package_id),
        "error_code": error_code,
    }


async def generate_clip_publishing(
    ctx: dict[str, Any], raw_payload: dict[str, Any]
) -> dict[str, Any]:
    """Execute Phase 8 publishing package generation or single-section regeneration."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    max_tries = int(ctx.get("max_tries", 3))

    payload = GeneratePublishingPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    raw_segments: list[RawTranscriptSegmentInput] = []
    title_hint = ""
    opening_hook_excerpt = ""
    transcript_excerpt = ""
    analysis_summary: str | None = None
    existing_pkg_row: dict[str, Any] = {}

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
                    "Publishing ProcessingJob not found; skipping",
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

            clip_row = (
                await session.execute(
                    text(
                        """
                        SELECT review_status, title_hint, opening_hook_excerpt, transcript_excerpt, segment_ids
                        FROM clip_candidates
                        WHERE id = :clip_id AND video_id = :video_id
                        """
                    ),
                    {"clip_id": payload.clip_id, "video_id": payload.video_id},
                )
            ).first()
            if clip_row is None:
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="clip_candidate_not_found",
                    error_message="Target clip candidate was not found.",
                    now=now,
                )
            if str(clip_row[0]) != "approved":
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="clip_not_approved",
                    error_message="Clip candidate must have review_status='approved' before generating publishing copy.",
                    now=now,
                )

            title_hint = str(clip_row[1] or "")
            opening_hook_excerpt = str(clip_row[2] or "")
            transcript_excerpt = str(clip_row[3] or "")
            clip_seg_ids = [str(s) for s in _coerce_json_field(clip_row[4], [])]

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
                    error_message="Completed transcript is required before publishing generation.",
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
            ).fetchall()
            clip_seg_id_set = set(clip_seg_ids)
            for row in seg_rows:
                sid = str(row[0])
                if clip_seg_id_set and sid not in clip_seg_id_set:
                    continue
                raw_segments.append(
                    RawTranscriptSegmentInput(
                        segment_id=sid,
                        segment_index=int(row[1]),
                        start_ms=int(row[2]),
                        end_ms=int(row[3]),
                        text=str(row[4]),
                        speaker_label=str(row[5]) if row[5] is not None else None,
                        confidence=float(row[6]) if row[6] is not None else None,
                    )
                )

            if payload.analysis_id is not None:
                an_row = (
                    await session.execute(
                        text("SELECT overall_summary FROM content_analyses WHERE id = :analysis_id"),
                        {"analysis_id": payload.analysis_id},
                    )
                ).first()
                if an_row is not None and an_row[0]:
                    analysis_summary = str(an_row[0])

            pkg_row = (
                await session.execute(
                    text(
                        """
                        SELECT revision_number, hooks, titles, captions, description, hashtags, ctas,
                               ai_baseline_snapshot, user_edited_sections
                        FROM publishing_packages
                        WHERE id = :publishing_package_id
                        """
                    ),
                    {"publishing_package_id": payload.publishing_package_id},
                )
            ).first()
            if pkg_row is None:
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="publishing_package_not_found",
                    error_message="Target publishing package record was not found.",
                    now=now,
                )
            existing_pkg_row = {
                "revision_number": int(pkg_row[0] or 1),
                "hooks": _coerce_json_field(pkg_row[1], []),
                "titles": _coerce_json_field(pkg_row[2], []),
                "captions": _coerce_json_field(pkg_row[3], {}),
                "description": _coerce_json_field(pkg_row[4], {}),
                "hashtags": _coerce_json_field(pkg_row[5], {}),
                "ctas": _coerce_json_field(pkg_row[6], []),
                "ai_baseline_snapshot": _coerce_json_field(pkg_row[7], {}),
                "user_edited_sections": _coerce_json_field(pkg_row[8], []),
            }

            if (
                payload.mode == "section"
                and payload.section_key is not None
                and payload.section_key in set(existing_pkg_row["user_edited_sections"])
                and not payload.overwrite_user_edits
            ):
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="user_edits_conflict",
                    error_message=f"Section '{payload.section_key}' has manual user edits and overwrite_user_edits is false.",
                    now=now,
                )

            await session.execute(
                text(
                    """
                    UPDATE publishing_packages
                    SET status = 'processing', error_code = NULL, error_message = NULL, updated_at = :now
                    WHERE id = :publishing_package_id
                    """
                ),
                {"now": now, "publishing_package_id": payload.publishing_package_id},
            )
            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'loading_clip_context', percent = 15,
                        attempts = :attempts, started_at = COALESCE(started_at, :now), updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"attempts": job_try, "now": now, "job_id": payload.job_id},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="loading_clip_context",
                message="Loaded approved clip context for publishing generation",
                detail={
                    "publishing_package_id": str(payload.publishing_package_id),
                    "mode": payload.mode,
                    "section_key": payload.section_key,
                },
            )

    provider = _resolve_llm_provider(ctx)
    config = PublishingEngineConfig(
        max_repair_attempts=int(ctx.get("llm_max_repair_attempts", 2)),
        request_timeout_seconds=float(ctx.get("llm_timeout_seconds", 60.0)),
        max_llm_calls_per_run=int(ctx.get("max_publishing_llm_calls_per_run", 6)),
        max_estimated_cost_usd_per_run=Decimal(
            str(ctx.get("max_publishing_estimated_cost_usd_per_run", "0.25"))
        ),
        use_heuristic_fallback=payload.use_heuristic_fallback,
    )
    engine = PublishingEngine(provider=provider, config=config)

    async def observer(update: PublishingStageUpdate) -> None:
        ts = datetime.now(timezone.utc)
        async with session_factory() as s:
            async with s.begin():
                await s.execute(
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
                        "now": ts,
                        "job_id": payload.job_id,
                    },
                )
                await _append_job_event(
                    s,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="processing",
                    stage=update.stage,
                    message=update.message,
                    detail={"publishing_package_id": str(payload.publishing_package_id)},
                )

    try:
        if payload.mode == "section":
            if payload.section_key is None:
                raise ValueError("section_key is required when mode='section'")
            existing_content = PublishingContentResult.model_validate(
                {
                    "hooks": existing_pkg_row["hooks"],
                    "titles": existing_pkg_row["titles"],
                    "captions": existing_pkg_row["captions"],
                    "description": existing_pkg_row["description"],
                    "hashtags": existing_pkg_row["hashtags"],
                    "ctas": existing_pkg_row["ctas"],
                    "validation_warnings": [],
                }
            )
            exec_res = await engine.regenerate_section(
                section_key=payload.section_key,
                existing_content=existing_content,
                title_hint=title_hint,
                opening_hook_excerpt=opening_hook_excerpt,
                transcript_segments=raw_segments,
                transcript_excerpt=transcript_excerpt,
                video_purpose=payload.video_purpose,
                target_platforms=payload.target_platforms,
                tone=payload.tone,
                audience=payload.audience,
                analysis_summary=analysis_summary,
                instruction_note=payload.instruction_note,
                stage_observer=observer,
            )
        else:
            exec_res = await engine.generate_full(
                title_hint=title_hint,
                opening_hook_excerpt=opening_hook_excerpt,
                transcript_segments=raw_segments,
                transcript_excerpt=transcript_excerpt,
                video_purpose=payload.video_purpose,
                target_platforms=payload.target_platforms,
                tone=payload.tone,
                audience=payload.audience,
                analysis_summary=analysis_summary,
                instruction_note=payload.instruction_note,
                stage_observer=observer,
            )
    except LLMError as exc:
        err_now = datetime.now(timezone.utc)
        if exc.retryable and job_try < max_tries:
            async with session_factory() as session:
                async with session.begin():
                    await _record_usage_telemetry(
                        session, payload=payload, records=exc.telemetry_records, now=err_now
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE publishing_packages
                            SET status = 'retrying', error_code = :error_code,
                                error_message = :error_message, updated_at = :now
                            WHERE id = :publishing_package_id
                            """
                        ),
                        {
                            "error_code": exc.code,
                            "error_message": redact_secrets(exc.message)[:500],
                            "now": err_now,
                            "publishing_package_id": payload.publishing_package_id,
                        },
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = 'retrying',
                                error_code = :error_code, error_message = :error_message,
                                updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {
                            "error_code": exc.code,
                            "error_message": redact_secrets(exc.message)[:500],
                            "now": err_now,
                            "job_id": payload.job_id,
                        },
                    )
                    await _append_job_event(
                        session,
                        job_id=payload.job_id,
                        video_id=payload.video_id,
                        status="retrying",
                        stage="retrying",
                        message=f"Retrying publishing job after transient error: {exc.code}",
                        detail={"job_try": job_try, "error_code": exc.code},
                    )
            raise Retry(defer=min(60, 5 * job_try)) from exc

        async with session_factory() as session:
            async with session.begin():
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=exc.message,
                    now=err_now,
                    telemetry=exc.telemetry_records,
                )
    except Exception as exc:
        err_now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                return await _fail_permanently(
                    session,
                    payload=payload,
                    error_code="publishing_unexpected_error",
                    error_message=f"Publishing generation failed: {type(exc).__name__}: {exc}",
                    now=err_now,
                )

    done_now = datetime.now(timezone.utc)
    content_dict = exec_res.content.model_dump(mode="json")

    new_edited_sections = list(existing_pkg_row.get("user_edited_sections") or [])
    if payload.mode == "full":
        new_edited_sections = []
        new_baseline = dict(content_dict)
        next_revision = existing_pkg_row["revision_number"] + (
            1 if existing_pkg_row.get("ai_baseline_snapshot") else 0
        )
        change_type = "ai_generated"
        changed_sections = ["hooks", "titles", "captions", "description", "hashtags", "ctas"]
    else:
        assert payload.section_key is not None
        if payload.section_key in new_edited_sections:
            new_edited_sections.remove(payload.section_key)
        baseline = dict(existing_pkg_row.get("ai_baseline_snapshot") or content_dict)
        baseline[payload.section_key] = content_dict[payload.section_key]
        baseline["validation_warnings"] = content_dict["validation_warnings"]
        new_baseline = baseline
        next_revision = existing_pkg_row["revision_number"] + 1
        change_type = "ai_regenerated_section"
        changed_sections = [payload.section_key]

    is_edited = len(new_edited_sections) > 0

    async with session_factory() as session:
        async with session.begin():
            await _record_usage_telemetry(
                session, payload=payload, records=exec_res.telemetry, now=done_now
            )
            await session.execute(
                text(
                    """
                    UPDATE publishing_packages
                    SET status = 'completed',
                        approval_status = 'draft',
                        approved_at = NULL,
                        warnings_acknowledged = FALSE,
                        provider = :provider,
                        model = :model,
                        prompt_version = :prompt_version,
                        schema_version = :schema_version,
                        revision_number = :revision_number,
                        hooks = CAST(:hooks AS json),
                        titles = CAST(:titles AS json),
                        captions = CAST(:captions AS json),
                        description = CAST(:description AS json),
                        hashtags = CAST(:hashtags AS json),
                        ctas = CAST(:ctas AS json),
                        ai_baseline_snapshot = CAST(:ai_baseline_snapshot AS json),
                        user_edited_sections = CAST(:user_edited_sections AS json),
                        validation_warnings = CAST(:validation_warnings AS json),
                        is_edited = :is_edited,
                        error_code = NULL,
                        error_message = NULL,
                        updated_at = :now
                    WHERE id = :publishing_package_id
                    """
                ),
                {
                    "provider": exec_res.provider,
                    "model": exec_res.model,
                    "prompt_version": PUBLISHING_PROMPT_VERSION,
                    "schema_version": PUBLISHING_SCHEMA_VERSION,
                    "revision_number": next_revision,
                    "hooks": json.dumps(content_dict["hooks"]),
                    "titles": json.dumps(content_dict["titles"]),
                    "captions": json.dumps(content_dict["captions"]),
                    "description": json.dumps(content_dict["description"]),
                    "hashtags": json.dumps(content_dict["hashtags"]),
                    "ctas": json.dumps(content_dict["ctas"]),
                    "ai_baseline_snapshot": json.dumps(new_baseline),
                    "user_edited_sections": json.dumps(new_edited_sections),
                    "validation_warnings": json.dumps(content_dict["validation_warnings"]),
                    "is_edited": is_edited,
                    "now": done_now,
                    "publishing_package_id": payload.publishing_package_id,
                },
            )
            await session.execute(
                text(
                    """
                    INSERT INTO publishing_revisions (
                        id, publishing_package_id, workspace_id, revision_number,
                        change_type, changed_sections, snapshot, note, created_at
                    )
                    VALUES (
                        :id, :publishing_package_id, :workspace_id, :revision_number,
                        :change_type, CAST(:changed_sections AS json), CAST(:snapshot AS json),
                        :note, :created_at
                    )
                    """
                ),
                {
                    "id": uuid.uuid4(),
                    "publishing_package_id": payload.publishing_package_id,
                    "workspace_id": payload.workspace_id,
                    "revision_number": next_revision,
                    "change_type": change_type,
                    "changed_sections": json.dumps(changed_sections),
                    "snapshot": json.dumps(content_dict),
                    "note": (
                        f"AI generated ({payload.mode})"
                        if payload.mode == "full"
                        else f"AI regenerated section '{payload.section_key}'"
                    ),
                    "created_at": done_now,
                },
            )
            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'completed', stage = 'completed', percent = 100,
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
                message="Publishing copy generated and validated",
                detail={
                    "publishing_package_id": str(payload.publishing_package_id),
                    "revision_number": next_revision,
                    "mode": payload.mode,
                },
            )

    return {
        "status": "completed",
        "job_id": str(payload.job_id),
        "publishing_package_id": str(payload.publishing_package_id),
        "revision_number": next_revision,
        "warning_count": len(content_dict["validation_warnings"]),
    }
