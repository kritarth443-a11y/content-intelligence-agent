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
    AudioExtractionConfig,
    MediaProcessingError,
    TempMediaWorkspace,
    extract_audio_track,
    resolve_confined_storage_path,
    run_ffprobe,
)
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace
from app.style_coach import (
    StyleCoachEngine,
    StyleCoachEngineConfig,
    TranscriptSegmentInput,
    VideoStyleMetrics,
    aggregate_reference_metrics,
    extract_video_style_metrics,
)
from app.transcription import (
    EmptySpeechError,
    TranscriptionBackend,
    TranscriptionError,
    TranscriptionRequest,
    create_transcription_backend,
)

logger = logging.getLogger(__name__)


class ExtractStyleBlueprintPayload(BaseModel):
    """Validated ARQ payload for Phase 11.5 style blueprint extraction."""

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


def _resolve_transcription_backend(ctx: dict[str, Any]) -> TranscriptionBackend:
    override = ctx.get("transcription_backend_instance")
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
    )


async def _record_blueprint_usage(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    blueprint_id: uuid.UUID,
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
                    id, workspace_id, style_blueprint_id, stage, provider, model,
                    input_tokens, output_tokens, estimated_cost_usd, latency_ms,
                    status, error_code, created_at
                )
                VALUES (
                    :id, :workspace_id, :style_blueprint_id, :stage, :provider, :model,
                    :input_tokens, :output_tokens, :estimated_cost_usd, :latency_ms,
                    :status, :error_code, :created_at
                )
                """
            ),
            {
                "id": uuid.uuid4(),
                "workspace_id": workspace_id,
                "style_blueprint_id": blueprint_id,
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
            {"delta": total_cost, "workspace_id": workspace_id, "period_key": period_key, "now": now},
        )


def _delete_local_storage_file(storage_root: str, storage_key: str) -> None:
    target = resolve_confined_storage_path(Path(storage_root), storage_key)
    if target.exists() and target.is_file():
        target.unlink()


async def extract_style_blueprint(
    ctx: dict[str, Any], raw_payload: dict[str, Any]
) -> dict[str, Any]:
    """ARQ task: extract quantitative pacing & narrative style from 1-5 reference clips."""
    payload = ExtractStyleBlueprintPayload.model_validate(raw_payload)
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    storage_root = str(ctx.get("storage_root", "./storage"))
    temp_root = Path(str(ctx["media_temp_root"])) if ctx.get("media_temp_root") else None
    max_ref_duration_sec = int(ctx.get("style_reference_max_duration_seconds", 300))
    ffprobe_timeout = float(ctx.get("ffprobe_timeout_seconds", 30.0))
    ffmpeg_timeout = float(ctx.get("ffmpeg_timeout_seconds", 120.0))
    transcribe_timeout = float(ctx.get("transcription_timeout_seconds", 600.0))

    async with session_factory() as session:
        async with session.begin():
            bp_row = (
                await session.execute(
                    text(
                        """
                        SELECT id, workspace_id, creator_label, status,
                               inspiration_attestation_accepted, auto_delete_references_after_extract
                        FROM style_blueprints
                        WHERE id = :blueprint_id AND workspace_id = :workspace_id
                        """
                    ),
                    {"blueprint_id": payload.blueprint_id, "workspace_id": payload.workspace_id},
                )
            ).mappings().first()

            if bp_row is None:
                raise PermissionError(
                    f"StyleBlueprint {payload.blueprint_id} does not belong to workspace {payload.workspace_id}."
                )
            if not bp_row["inspiration_attestation_accepted"]:
                raise ValueError("Blueprint attestation must be accepted before extraction.")

            if bp_row["status"] == "ready":
                return {"blueprint_id": str(payload.blueprint_id), "status": "ready", "skipped": True}

            refs = (
                await session.execute(
                    text(
                        """
                        SELECT id, workspace_id, storage_key, file_size_bytes, is_source_deleted, status
                        FROM style_reference_videos
                        WHERE blueprint_id = :blueprint_id AND workspace_id = :workspace_id
                        ORDER BY created_at ASC
                        """
                    ),
                    {"blueprint_id": payload.blueprint_id, "workspace_id": payload.workspace_id},
                )
            ).mappings().all()

            active_refs = [r for r in refs if not r["is_source_deleted"] and r["storage_key"]]
            if not (1 <= len(active_refs) <= 5):
                raise ValueError(
                    f"StyleBlueprint extraction requires 1-5 active reference videos; found {len(active_refs)}."
                )

            for r in active_refs:
                assert_storage_key_belongs_to_workspace(
                    str(r["storage_key"]),
                    payload.workspace_id,
                    allow_legacy_prefixes=False,
                )

            await session.execute(
                text("UPDATE style_blueprints SET status = 'processing', error_code = NULL, updated_at = :now WHERE id = :id"),
                {"id": payload.blueprint_id, "now": datetime.now(timezone.utc)},
            )

    auto_delete = bool(bp_row["auto_delete_references_after_extract"])
    creator_label: str | None = bp_row["creator_label"]

    ephemeral_transcripts: list[list[TranscriptSegmentInput]] = []
    ref_metrics_list: list[VideoStyleMetrics] = []
    per_ref_updates: list[dict[str, Any]] = []
    total_cleaned_bytes = 0

    try:
        for ref in active_refs:
            storage_key = str(ref["storage_key"])
            source_path = resolve_confined_storage_path(Path(storage_root), storage_key)

            with TempMediaWorkspace(
                video_id=ref["id"],
                temp_root=temp_root,
                prefix="cia_style_ref_",
            ) as ws:
                if "probe_runner" in ctx:
                    metadata = await ctx["probe_runner"](source_path, ref["file_size_bytes"])
                else:
                    metadata = await run_ffprobe(
                        source_path,
                        timeout_seconds=ffprobe_timeout,
                    )

                if metadata.duration_ms > max_ref_duration_sec * 1000:
                    raise MediaProcessingError(
                        "style_ref_duration_exceeded",
                        f"Reference video duration ({metadata.duration_ms}ms) exceeds max {max_ref_duration_sec}s cap.",
                        retryable=False,
                        stage="style_ref_extract",
                    )

                segments: list[TranscriptSegmentInput] = []
                if metadata.has_audio:
                    if "ephemeral_transcriber" in ctx:
                        segments = list(await ctx["ephemeral_transcriber"](source_path, metadata))
                    else:
                        audio_out = ws.artifacts_dir / "ref_audio.wav"
                        audio_res = await extract_audio_track(
                            source_path,
                            audio_out,
                            metadata,
                            config=AudioExtractionConfig(timeout_seconds=ffmpeg_timeout),
                        )
                        if audio_res.produced and audio_res.local_path is not None:
                            backend = _resolve_transcription_backend(ctx)
                            try:
                                tr_res = await backend.transcribe(
                                    TranscriptionRequest(
                                        project_id=payload.blueprint_id,
                                        video_id=uuid.UUID(str(ref["id"])),
                                        audio_path=audio_res.local_path,
                                        allowed_root=ws.root,
                                        vad_filter=bool(ctx.get("transcription_vad_filter", True)),
                                        timeout_seconds=transcribe_timeout,
                                    )
                                )
                                segments = [
                                    TranscriptSegmentInput(
                                        id=f"ref-{ref['id']}-{seg.segment_index}",
                                        start_ms=seg.start_ms,
                                        end_ms=seg.end_ms,
                                        text=seg.text,
                                        speaker_label=seg.speaker_label,
                                    )
                                    for seg in tr_res.segments
                                ]
                            except EmptySpeechError:
                                segments = []

                if "metrics_extractor" in ctx:
                    vid_metrics, _ = await ctx["metrics_extractor"](source_path, metadata, segments)
                else:
                    vid_metrics, _ = await extract_video_style_metrics(
                        input_path=source_path,
                        metadata=metadata,
                        transcript_segments=segments,
                        ffmpeg_timeout_seconds=ffmpeg_timeout,
                    )

                ref_metrics_list.append(vid_metrics)
                # Reference transcript stays strictly in local memory; NEVER persisted to DB.
                ephemeral_transcripts.append(segments)
                per_ref_updates.append(
                    {
                        "id": ref["id"],
                        "storage_key": storage_key,
                        "file_size_bytes": int(ref["file_size_bytes"]),
                        "metadata": metadata,
                        "metrics": vid_metrics,
                    }
                )

        quant_profile = aggregate_reference_metrics(ref_metrics_list)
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
        synthesis = await engine.synthesize_blueprint_narrative(
            quantitative_profile=quant_profile,
            reference_transcripts=ephemeral_transcripts,
            creator_label=creator_label,
            provider=provider,
        )

        # Explicitly drop reference transcript text from memory right after synthesis.
        ephemeral_transcripts.clear()

        now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                for item in per_ref_updates:
                    next_status = "cleaned_up" if auto_delete else "completed"
                    next_key = None if auto_delete else item["storage_key"]
                    meta = item["metadata"]
                    await session.execute(
                        text(
                            """
                            UPDATE style_reference_videos
                            SET duration_ms = :duration_ms,
                                width = :width,
                                height = :height,
                                fps = :fps,
                                has_audio = :has_audio,
                                status = :status,
                                is_source_deleted = :is_source_deleted,
                                storage_key = :storage_key,
                                extracted_metrics = CAST(:extracted_metrics AS json),
                                error_code = NULL,
                                updated_at = :now
                            WHERE id = :id AND workspace_id = :workspace_id
                            """
                        ),
                        {
                            "id": item["id"],
                            "workspace_id": payload.workspace_id,
                            "duration_ms": meta.duration_ms,
                            "width": meta.width,
                            "height": meta.height,
                            "fps": meta.fps,
                            "has_audio": meta.has_audio,
                            "status": next_status,
                            "is_source_deleted": auto_delete,
                            "storage_key": next_key,
                            "extracted_metrics": item["metrics"].model_dump_json(),
                            "now": now,
                        },
                    )

                await _record_blueprint_usage(
                    session,
                    workspace_id=payload.workspace_id,
                    blueprint_id=payload.blueprint_id,
                    records=synthesis.telemetry,
                    now=now,
                )

                await session.execute(
                    text(
                        """
                        UPDATE style_blueprints
                        SET status = 'ready',
                            reference_count = :ref_count,
                            quantitative_profile = CAST(:quant_json AS json),
                            narrative_profile = CAST(:nar_json AS json),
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
                        "id": payload.blueprint_id,
                        "workspace_id": payload.workspace_id,
                        "ref_count": len(per_ref_updates),
                        "quant_json": quant_profile.model_dump_json(),
                        "nar_json": synthesis.narrative_profile.model_dump_json(),
                        "provider": synthesis.provider_name,
                        "model": synthesis.model_name,
                        "prompt_version": synthesis.prompt_version,
                        "schema_version": synthesis.schema_version,
                        "disclosure": synthesis.limitations_disclosure,
                        "warnings_json": json.dumps(list(synthesis.warnings)),
                        "now": now,
                    },
                )

                if auto_delete:
                    total_cleaned_bytes = sum(item["file_size_bytes"] for item in per_ref_updates)
                    if total_cleaned_bytes > 0:
                        period_key = now.strftime("%Y-%m")
                        await session.execute(
                            text(
                                """
                                UPDATE usage_counters
                                SET storage_bytes_used = GREATEST(0, storage_bytes_used - :delta),
                                    updated_at = :now
                                WHERE workspace_id = :workspace_id AND period_key = :period_key
                                """
                            ),
                            {
                                "delta": total_cleaned_bytes,
                                "workspace_id": payload.workspace_id,
                                "period_key": period_key,
                                "now": now,
                            },
                        )

        if auto_delete:
            delete_fn = ctx.get("storage_delete_fn")
            for item in per_ref_updates:
                if delete_fn is not None:
                    await delete_fn(item["storage_key"])
                else:
                    _delete_local_storage_file(storage_root, item["storage_key"])

        return {
            "blueprint_id": str(payload.blueprint_id),
            "status": "ready",
            "reference_count": len(per_ref_updates),
            "auto_deleted_sources": auto_delete,
        }

    except (LLMError, MediaProcessingError, TranscriptionError) as exc:
        err_code = getattr(exc, "code", "style_extract_failed")
        retryable = bool(getattr(exc, "retryable", False))
        job_try = int(ctx.get("job_try", 1))
        max_tries = int(ctx.get("max_tries", 3))
        now = datetime.now(timezone.utc)

        async with session_factory() as session:
            async with session.begin():
                if getattr(exc, "telemetry_records", ()):
                    await _record_blueprint_usage(
                        session,
                        workspace_id=payload.workspace_id,
                        blueprint_id=payload.blueprint_id,
                        records=exc.telemetry_records,  # type: ignore[arg-type]
                        now=now,
                    )
                await session.execute(
                    text(
                        """
                        UPDATE style_blueprints
                        SET status = :status, error_code = :error_code, updated_at = :now
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {
                        "id": payload.blueprint_id,
                        "workspace_id": payload.workspace_id,
                        "status": "queued" if retryable and job_try < max_tries else "failed",
                        "error_code": str(err_code)[:64],
                        "now": now,
                    },
                )
        if retryable and job_try < max_tries:
            raise Retry(defer=job_try * 10) from exc
        raise RuntimeError(redact_secrets(str(exc))) from exc
    except Exception as exc:
        now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                await session.execute(
                    text(
                        """
                        UPDATE style_blueprints
                        SET status = 'failed', error_code = 'style_extract_unexpected', updated_at = :now
                        WHERE id = :id AND workspace_id = :workspace_id
                        """
                    ),
                    {"id": payload.blueprint_id, "workspace_id": payload.workspace_id, "now": now},
                )
        raise RuntimeError(redact_secrets(str(exc))) from exc
