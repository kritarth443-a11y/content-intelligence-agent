from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from pathlib import Path
from typing import Any
import uuid

from arq import Retry
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.intelligence import LLMError, LLMProvider, LLMUsageTelemetry, create_llm_provider, redact_secrets
from app.media import (
    ExtractedVideoMetadata,
    MediaProcessingError,
    TempMediaWorkspace,
    resolve_confined_storage_path,
    run_ffprobe,
)
from app.security.tenant_guard import verify_video_workspace_ownership
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace
from app.style_coach import (
    NarrativeBlueprintResult,
    QuantitativeStyleProfile,
    StyleCoachEngine,
    StyleCoachEngineConfig,
    TranscriptSegmentInput,
    extract_video_style_metrics,
)

logger = logging.getLogger(__name__)


class GenerateStyleCoachingPayload(BaseModel):
    """Validated ARQ payload for Phase 11.5 per-video gap-analysis & coaching."""

    job_id: uuid.UUID
    report_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    blueprint_id: uuid.UUID
    workspace_id: uuid.UUID
    use_heuristic_fallback: bool = False


def _resolve_llm_provider(ctx: dict[str, Any]) -> LLMProvider:
    override = ctx.get("llm_provider_instance")
    if override is not None:
        return override  # type: ignore[return-value]
    provider = str(ctx.get("llm_provider", "gemini"))
    env = str(ctx.get("env", "development"))
    kwargs: dict[str, Any] = {}
    if ctx.get("llm_model_id"):
        kwargs["model"] = str(ctx["llm_model_id"])
    return create_llm_provider(provider, env=env, **kwargs)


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


async def _record_coaching_usage(
    session: AsyncSession,
    *,
    payload: GenerateStyleCoachingPayload,
    records: tuple[LLMUsageTelemetry, ...] | list[LLMUsageTelemetry],
    now: datetime,
) -> None:
    total_cost = Decimal("0.000000")
    for item in records:
        total_cost += item.estimated_cost_usd
        await session.execute(
            text(
                """
                INSERT INTO llm_usage_records (
                    id, workspace_id, style_blueprint_id, style_coaching_report_id, job_id,
                    stage, provider, model, input_tokens, output_tokens, estimated_cost_usd,
                    latency_ms, status, error_code, created_at
                )
                VALUES (
                    :id, :workspace_id, :style_blueprint_id, :style_coaching_report_id, :job_id,
                    :stage, :provider, :model, :input_tokens, :output_tokens, :estimated_cost_usd,
                    :latency_ms, :status, :error_code, :created_at
                )
                """
            ),
            {
                "id": uuid.uuid4(),
                "workspace_id": payload.workspace_id,
                "style_blueprint_id": payload.blueprint_id,
                "style_coaching_report_id": payload.report_id,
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
    if total_cost > Decimal("0"):
        period_key = now.strftime("%Y-%m")
        await session.execute(
            text(
                """
                UPDATE usage_counters
                SET llm_cost_usd_used = llm_cost_usd_used + :delta, updated_at = :now
                WHERE workspace_id = :workspace_id AND period_key = :period_key
                """
            ),
            {
                "delta": total_cost,
                "workspace_id": payload.workspace_id,
                "period_key": period_key,
                "now": now,
            },
        )


async def generate_style_coaching_report(
    ctx: dict[str, Any], raw_payload: dict[str, Any]
) -> dict[str, Any]:
    """ARQ task: extract user video pacing/metrics, score blueprint alignment, and persist coaching."""
    payload = GenerateStyleCoachingPayload.model_validate(raw_payload)
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    storage_root = str(ctx.get("storage_root", "./storage"))
    temp_root = Path(str(ctx["media_temp_root"])) if ctx.get("media_temp_root") else None
    ffprobe_timeout = float(ctx.get("ffprobe_timeout_seconds", 30.0))
    ffmpeg_timeout = float(ctx.get("ffmpeg_timeout_seconds", 120.0))

    async with session_factory() as session:
        async with session.begin():
            await verify_video_workspace_ownership(
                session,
                video_id=payload.video_id,
                project_id=payload.project_id,
                workspace_id=payload.workspace_id,
            )

            report_row = (
                await session.execute(
                    text(
                        """
                        SELECT id, status FROM style_coaching_reports
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {"id": payload.report_id, "workspace_id": payload.workspace_id},
                )
            ).mappings().first()
            if report_row is None:
                raise PermissionError(
                    f"Coaching report {payload.report_id} does not belong to workspace {payload.workspace_id}."
                )
            if report_row["status"] == "completed":
                return {"report_id": str(payload.report_id), "status": "completed", "skipped": True}

            bp_row = (
                await session.execute(
                    text(
                        """
                        SELECT id, name, creator_label, status, quantitative_profile, narrative_profile
                        FROM style_blueprints
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {"id": payload.blueprint_id, "workspace_id": payload.workspace_id},
                )
            ).mappings().first()
            if bp_row is None or bp_row["status"] != "ready":
                raise PermissionError(
                    f"StyleBlueprint {payload.blueprint_id} is unavailable or not ready in workspace {payload.workspace_id}."
                )

            video_row = (
                await session.execute(
                    text(
                        """
                        SELECT storage_key, file_size_bytes, duration_ms, width, height, fps, has_audio, bitrate_kbps, video_codec, audio_codec, audio_channels, audio_sample_rate, aspect_ratio
                        FROM videos
                        WHERE id = :video_id AND project_id = :project_id
                        """
                    ),
                    {"video_id": payload.video_id, "project_id": payload.project_id},
                )
            ).mappings().first()
            if video_row is None or not video_row["storage_key"]:
                raise ValueError("Source video storage key not found.")

            assert_storage_key_belongs_to_workspace(
                str(video_row["storage_key"]),
                payload.workspace_id,
                allow_legacy_prefixes=True,
            )

            seg_rows = (
                await session.execute(
                    text(
                        """
                        SELECT id, start_ms, end_ms, text, speaker_label
                        FROM transcript_segments
                        WHERE transcript_id = :transcript_id
                        ORDER BY segment_index ASC
                        """
                    ),
                    {"transcript_id": payload.transcript_id},
                )
            ).mappings().all()

            now = datetime.now(timezone.utc)
            await session.execute(
                text(
                    """
                    UPDATE style_coaching_reports
                    SET status = 'processing', error_code = NULL, updated_at = :now
                    WHERE id = :id AND workspace_id = :workspace_id
                    """
                ),
                {"id": payload.report_id, "workspace_id": payload.workspace_id, "now": now},
            )
            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'measuring_user_video', percent = 20,
                        started_at = COALESCE(started_at, :now), updated_at = :now
                    WHERE id = :job_id
                    """
                ),
                {"job_id": payload.job_id, "now": now},
            )
            await _append_job_event(
                session,
                job_id=payload.job_id,
                video_id=payload.video_id,
                status="processing",
                stage="measuring_user_video",
                message="Measuring pacing, cuts, dead air, loudness, and alignment gaps.",
            )

    user_segments = [
        TranscriptSegmentInput(
            id=str(r["id"]),
            start_ms=int(r["start_ms"]),
            end_ms=int(r["end_ms"]),
            text=str(r["text"]),
            speaker_label=r["speaker_label"],
        )
        for r in seg_rows
    ]

    quant_raw = bp_row["quantitative_profile"]
    nar_raw = bp_row["narrative_profile"]
    blueprint_profile = QuantitativeStyleProfile.model_validate(
        json.loads(quant_raw) if isinstance(quant_raw, str) else quant_raw
    )
    blueprint_narrative = NarrativeBlueprintResult.model_validate(
        json.loads(nar_raw) if isinstance(nar_raw, str) else nar_raw
    )

    try:
        source_path = resolve_confined_storage_path(Path(storage_root), str(video_row["storage_key"]))
        with TempMediaWorkspace(video_id=payload.video_id, temp_root=temp_root, prefix="cia_style_coach_"):
            if "probe_runner" in ctx:
                metadata = await ctx["probe_runner"](source_path, video_row["file_size_bytes"])
            elif video_row["duration_ms"] and video_row["width"] and video_row["height"]:
                metadata = ExtractedVideoMetadata(
                    duration_ms=int(video_row["duration_ms"]),
                    width=int(video_row["width"]),
                    height=int(video_row["height"]),
                    fps=float(video_row["fps"] or 30.0),
                    aspect_ratio=str(video_row["aspect_ratio"] or "9:16"),
                    video_codec=str(video_row["video_codec"] or "h264"),
                    audio_codec=video_row["audio_codec"],
                    file_size_bytes=int(video_row["file_size_bytes"] or 0),
                    bitrate_kbps=int(video_row["bitrate_kbps"] or 0),
                    has_audio=bool(
                        video_row["has_audio"] if video_row["has_audio"] is not None else True
                    ),
                    audio_channels=int(video_row["audio_channels"] or 1),
                    audio_sample_rate=video_row["audio_sample_rate"],
                )
            else:
                metadata = await run_ffprobe(
                    source_path,
                    file_size_bytes=int(video_row["file_size_bytes"] or 0),
                    timeout_seconds=ffprobe_timeout,
                )

            if "metrics_extractor" in ctx:
                user_metrics, _ = await ctx["metrics_extractor"](source_path, metadata, user_segments)
            else:
                user_metrics, _ = await extract_video_style_metrics(
                    input_path=source_path,
                    metadata=metadata,
                    transcript_segments=user_segments,
                    ffmpeg_timeout_seconds=ffmpeg_timeout,
                )

        engine = StyleCoachEngine(
            StyleCoachEngineConfig(
                max_llm_calls_per_run=int(ctx.get("max_style_llm_calls_per_run", 4)),
                max_estimated_cost_usd_per_run=Decimal(
                    str(ctx.get("max_style_estimated_cost_usd_per_run", "0.35"))
                ),
                request_timeout_seconds=float(ctx.get("llm_timeout_seconds", 60.0)),
                max_repair_attempts=int(ctx.get("llm_max_repair_attempts", 2)),
                use_heuristic_fallback=payload.use_heuristic_fallback,
            )
        )
        provider = None if payload.use_heuristic_fallback else _resolve_llm_provider(ctx)
        result = await engine.generate_coaching_report(
            blueprint_name=str(bp_row["name"]),
            user_metrics=user_metrics,
            blueprint_profile=blueprint_profile,
            blueprint_narrative=blueprint_narrative,
            user_segments=user_segments,
            creator_label=bp_row["creator_label"],
            provider=provider,
        )

        now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                await _record_coaching_usage(
                    session, payload=payload, records=result.telemetry, now=now
                )
                await session.execute(
                    text(
                        """
                        UPDATE style_coaching_reports
                        SET status = 'completed',
                            user_video_metrics = CAST(:user_metrics_json AS json),
                            gap_analysis = CAST(:gap_json AS json),
                            alignment_score = :alignment_score,
                            dimension_scores = CAST(:dim_json AS json),
                            timestamped_actions = CAST(:actions_json AS json),
                            phase_handoff_presets = CAST(:presets_json AS json),
                            provider = :provider,
                            model = :model,
                            prompt_version = :prompt_version,
                            schema_version = :schema_version,
                            limitations_disclosure = :disclosure,
                            validation_warnings = CAST(:warnings_json AS json),
                            error_code = NULL,
                            updated_at = :now
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {
                        "id": payload.report_id,
                        "workspace_id": payload.workspace_id,
                        "user_metrics_json": user_metrics.model_dump_json(),
                        "gap_json": json.dumps(
                            [item.model_dump(mode="json") for item in result.gap_analysis.items]
                        ),
                        "alignment_score": result.gap_analysis.alignment_score,
                        "dim_json": json.dumps(
                            {k: str(v) for k, v in result.gap_analysis.dimension_scores.items()}
                        ),
                        "actions_json": json.dumps(
                            [
                                act.model_dump(mode="json")
                                for act in result.coaching_output.timestamped_actions
                            ]
                        ),
                        "presets_json": json.dumps(result.phase_handoff_presets),
                        "provider": result.provider_name,
                        "model": result.model_name,
                        "prompt_version": result.prompt_version,
                        "schema_version": result.schema_version,
                        "disclosure": result.limitations_disclosure,
                        "warnings_json": json.dumps(list(result.warnings)),
                        "now": now,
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
                    {"job_id": payload.job_id, "now": now},
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="completed",
                    stage="completed",
                    message=(
                        f"Style coaching report ready (alignment_score={result.gap_analysis.alignment_score})."
                    ),
                )

        return {
            "report_id": str(payload.report_id),
            "status": "completed",
            "alignment_score": str(result.gap_analysis.alignment_score),
            "actions_count": len(result.coaching_output.timestamped_actions),
        }

    except (LLMError, MediaProcessingError) as exc:
        err_code = getattr(exc, "code", "style_coaching_failed")
        retryable = bool(getattr(exc, "retryable", False))
        job_try = int(ctx.get("job_try", 1))
        max_tries = int(ctx.get("max_tries", 3))
        next_status = "retrying" if retryable and job_try < max_tries else "failed"
        now = datetime.now(timezone.utc)
        detail = redact_secrets(str(exc))[:500]

        async with session_factory() as session:
            async with session.begin():
                if getattr(exc, "telemetry_records", ()):
                    await _record_coaching_usage(
                        session,
                        payload=payload,
                        records=exc.telemetry_records,  # type: ignore[arg-type]
                        now=now,
                    )
                await session.execute(
                    text(
                        """
                        UPDATE style_coaching_reports
                        SET status = :status, error_code = :error_code, updated_at = :now
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {
                        "id": payload.report_id,
                        "workspace_id": payload.workspace_id,
                        "status": next_status,
                        "error_code": str(err_code)[:64],
                        "now": now,
                    },
                )
                await session.execute(
                    text(
                        """
                        UPDATE processing_jobs
                        SET status = :status, stage = 'failed', error_code = :error_code,
                            error_detail = :detail, updated_at = :now
                        WHERE id = :job_id
                        """
                    ),
                    {
                        "job_id": payload.job_id,
                        "status": next_status,
                        "error_code": str(err_code)[:64],
                        "detail": detail,
                        "now": now,
                    },
                )
                await _append_job_event(
                    session,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status=next_status,
                    stage="failed",
                    message=detail,
                )
        if retryable and job_try < max_tries:
            raise Retry(defer=job_try * 10) from exc
        raise RuntimeError(detail) from exc
