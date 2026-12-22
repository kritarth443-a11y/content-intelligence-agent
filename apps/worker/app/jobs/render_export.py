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

from app.observability.redaction import correlation_id_ctx
from app.reliability import (
    compute_backoff_seconds,
    record_dead_letter_job,
    record_worker_cost_event,
)

from app.editing.pipeline import (
    ExportRenderConfig,
    QualityVerificationError,
    execute_export_pipeline,
)
from app.editing.progress import RenderProgressSnapshot
from app.editing.schemas import (
    EffectiveTemplateConfig,
    OutputFormat,
    QualityPreset,
    ResolutionPreset,
    SubtitleCueItem,
    TrimSegmentSpec,
)
from app.editing.subtitles import SourceTranscriptCueInput, rebase_segments_to_cues
from app.media.errors import MediaErrorCode, MediaProcessingError
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace

logger = logging.getLogger(__name__)


class RenderExportPayload(BaseModel):
    """Validated ARQ payload for Phase 9 video export rendering."""

    job_id: uuid.UUID
    export_job_id: uuid.UUID
    clip_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID


def _coerce_json(val: Any, default: Any) -> Any:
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


async def _fail_export(
    session: AsyncSession,
    *,
    payload: RenderExportPayload,
    error_code: str,
    error_message: str,
    now: datetime,
    quality_report: dict[str, Any] | None = None,
    status_value: str = "failed",
) -> dict[str, Any]:
    safe_msg = error_message[:500]
    await session.execute(
        text(
            """
            UPDATE export_jobs
            SET status = :status_val,
                current_stage = :status_val,
                quality_report = COALESCE(CAST(:quality_report AS json), quality_report),
                error_code = :error_code,
                error_message = :error_message,
                updated_at = :now
            WHERE id = :export_job_id
            """
        ),
        {
            "status_val": status_value,
            "quality_report": json.dumps(quality_report) if quality_report is not None else None,
            "error_code": error_code,
            "error_message": safe_msg,
            "now": now,
            "export_job_id": payload.export_job_id,
        },
    )
    await session.execute(
        text(
            """
            UPDATE processing_jobs
            SET status = :status_val,
                stage = :status_val,
                error_code = :error_code,
                error_message = :error_message,
                completed_at = :now,
                updated_at = :now
            WHERE id = :job_id
            """
        ),
        {
            "status_val": status_value,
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
        status=status_value,
        stage=status_value,
        message=safe_msg,
        detail={"export_job_id": str(payload.export_job_id), "error_code": error_code},
    )
    if status_value == "failed":
        await record_dead_letter_job(
            session,
            task_name="render_video_export",
            error_code=error_code,
            error_message=safe_msg,
            payload=payload.model_dump(mode="json"),
            workspace_id=payload.workspace_id,
            project_id=payload.project_id,
            processing_job_id=payload.job_id,
            attempts=1,
            max_attempts=3,
            correlation_id=correlation_id_ctx.get(),
        )
    return {
        "status": status_value,
        "job_id": str(payload.job_id),
        "export_job_id": str(payload.export_job_id),
        "error_code": error_code,
    }


async def render_video_export(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Execute Phase 9 non-destructive video export, subtitle burn-in, and 6-check quality verification."""
    job_try = int(ctx.get("job_try", 1))
    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    max_tries = int(ctx.get("max_tries", 3))
    storage_root = Path(str(ctx.get("storage_root", "./storage")))
    temp_root_raw = ctx.get("media_temp_root")
    temp_root = Path(str(temp_root_raw)) if temp_root_raw else None
    min_free_disk_bytes = int(ctx.get("min_free_disk_bytes", 512 * 1024 * 1024))
    ffmpeg_timeout_seconds = float(ctx.get("export_ffmpeg_timeout_seconds", 600.0))
    ffprobe_timeout_seconds = float(ctx.get("ffprobe_timeout_seconds", 30.0))

    payload = RenderExportPayload.model_validate(raw_payload)
    now = datetime.now(timezone.utc)

    render_config: ExportRenderConfig | None = None

    async with session_factory() as session:
        async with session.begin():
            job_row = (
                await session.execute(
                    text("SELECT status FROM processing_jobs WHERE id = :job_id"),
                    {"job_id": payload.job_id},
                )
            ).first()
            if job_row is None:
                return {"status": "missing", "job_id": str(payload.job_id)}
            if str(job_row[0]) in {"completed", "cancelled"}:
                return {"status": str(job_row[0]), "job_id": str(payload.job_id), "skipped": True}

            exp_row = (
                await session.execute(
                    text(
                        """
                        SELECT status, workspace_id, source_start_ms, source_end_ms, concat_segments,
                               aspect_ratio, resolution, output_format, quality_preset,
                               burn_subtitles, export_srt_sidecar, subtitle_track_id,
                               template_snapshot
                        FROM export_jobs
                        WHERE id = :export_job_id AND workspace_id = :workspace_id
                        """
                    ),
                    {"export_job_id": payload.export_job_id, "workspace_id": payload.workspace_id},
                )
            ).first()
            if exp_row is None:
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code="export_job_not_found",
                    error_message="Target export job record was not found.",
                    now=now,
                )
            if str(exp_row[0]) in {"completed", "cancelled"}:
                return {"status": str(exp_row[0]), "export_job_id": str(payload.export_job_id), "skipped": True}

            clip_row = (
                await session.execute(
                    text(
                        "SELECT review_status, workspace_id FROM clip_candidates WHERE id = :clip_id AND video_id = :video_id"
                    ),
                    {"clip_id": payload.clip_id, "video_id": payload.video_id},
                )
            ).first()
            if clip_row is None:
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code="clip_candidate_not_found",
                    error_message="Target clip candidate was not found.",
                    now=now,
                )
            if str(clip_row[0]) != "approved" or str(clip_row[1]) != str(payload.workspace_id):
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code="clip_not_approved",
                    error_message="Clip candidate must have review_status='approved' in the same workspace before exporting video.",
                    now=now,
                )

            vid_row = (
                await session.execute(
                    text(
                        "SELECT v.storage_key, NULL::jsonb, p.workspace_id, "
                        "v.duration_ms, v.has_audio, v.audio_codec "
                        "FROM videos v JOIN projects p ON v.project_id = p.id "
                        "WHERE v.id = :video_id"
                    ),
                    {"video_id": payload.video_id},
                )
            ).first()
            if vid_row is None or not vid_row[0] or str(vid_row[2]) != str(payload.workspace_id):
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code=MediaErrorCode.MISSING_SOURCE_FILE,
                    error_message="Source video record or storage key missing.",
                    now=now,
                )

            source_storage_key = str(vid_row[0])
            assert_storage_key_belongs_to_workspace(
                source_storage_key, payload.workspace_id, allow_legacy_prefixes=True
            )
            source_has_audio = bool(vid_row[4]) if vid_row[4] is not None else True

            template_snap = _coerce_json(exp_row[12], {})
            template_cfg = EffectiveTemplateConfig.model_validate(
                {
                    "name": template_snap.get("name", "Custom Export"),
                    "aspect_ratio": exp_row[5],
                    "background_style": template_snap.get("background_style", "crop_fill"),
                    "background_color": template_snap.get("background_color", "#09090B"),
                    "caption_style": template_snap.get("caption_style") or {},
                    "logo_placement": template_snap.get("logo_placement", "none"),
                    "logo_opacity": template_snap.get("logo_opacity", 0.85),
                    "logo_scale_pct": template_snap.get("logo_scale_pct", 14),
                    "logo_margin_px": template_snap.get("logo_margin_px", 24),
                    "audio_normalize": template_snap.get("audio_normalize", True),
                    "audio_fade_ms": template_snap.get("audio_fade_ms", 150),
                }
            )

            async def _resolve_brand_asset(
                asset_id_raw: object, expected_type: str
            ) -> tuple[str | None, int, bool]:
                if not asset_id_raw:
                    return None, 0, False
                asset_row = (
                    await session.execute(
                        text(
                            """
                            SELECT storage_key, asset_type, duration_ms, has_audio
                            FROM brand_assets
                            WHERE id = :aid AND workspace_id = :wid
                            """
                        ),
                        {"aid": uuid.UUID(str(asset_id_raw)), "wid": payload.workspace_id},
                    )
                ).first()
                if asset_row is None or str(asset_row[1]) != expected_type:
                    raise MediaProcessingError(
                        "missing_asset",
                        f"Referenced {expected_type} brand asset is missing or inaccessible in workspace.",
                        retryable=False,
                        stage="preparing_assets",
                    )
                return str(asset_row[0]), int(asset_row[2] or 0), bool(asset_row[3])

            try:
                logo_key, _, _ = await _resolve_brand_asset(template_snap.get("logo_asset_id"), "logo")
                intro_key, intro_dur_ms, intro_audio = await _resolve_brand_asset(
                    template_snap.get("intro_asset_id"), "intro"
                )
                outro_key, outro_dur_ms, outro_audio = await _resolve_brand_asset(
                    template_snap.get("outro_asset_id"), "outro"
                )
            except MediaProcessingError as asset_exc:
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code=asset_exc.code,
                    error_message=asset_exc.message,
                    now=now,
                )

            raw_concat = _coerce_json(exp_row[4], None)
            if raw_concat:
                segments = tuple(TrimSegmentSpec.model_validate(s) for s in raw_concat)
            else:
                segments = (
                    TrimSegmentSpec(start_ms=int(exp_row[2]), end_ms=int(exp_row[3])),
                )

            subtitle_track_id = exp_row[11]
            cues_list: list[SubtitleCueItem] = []
            if subtitle_track_id is not None:
                st_row = (
                    await session.execute(
                        text("SELECT cues FROM subtitle_tracks WHERE id = :stid AND workspace_id = :wid"),
                        {"stid": subtitle_track_id, "wid": payload.workspace_id},
                    )
                ).first()
                if st_row is not None:
                    cues_list = [
                        SubtitleCueItem.model_validate(item)
                        for item in _coerce_json(st_row[0], [])
                    ]
            if not cues_list:
                seg_rows = (
                    await session.execute(
                        text(
                            """
                            SELECT ts.id, ts.start_ms, ts.end_ms, ts.text, ts.speaker_label
                            FROM transcript_segments ts
                            JOIN transcripts t ON t.id = ts.transcript_id
                            WHERE t.video_id = :video_id AND t.status = 'completed'
                            ORDER BY ts.segment_index ASC
                            """
                        ),
                        {"video_id": payload.video_id},
                    )
                ).fetchall()
                src_inputs = [
                    SourceTranscriptCueInput(
                        segment_id=str(r[0]),
                        start_ms=int(r[1]),
                        end_ms=int(r[2]),
                        text=str(r[3]),
                        speaker=str(r[4]) if r[4] is not None else None,
                    )
                    for r in seg_rows
                ]
                cues_list = rebase_segments_to_cues(
                    src_inputs,
                    clip_start_ms=int(exp_row[2]),
                    clip_end_ms=int(exp_row[3]),
                    concat_segments=segments,
                    aspect_ratio=template_cfg.aspect_ratio,
                    max_chars_per_line=template_cfg.caption_style.max_chars_per_line,
                    max_lines=template_cfg.caption_style.max_lines,
                )

            out_fmt: OutputFormat = str(exp_row[7])  # type: ignore[assignment]
            res_preset: ResolutionPreset = str(exp_row[6])  # type: ignore[assignment]
            qual_preset: QualityPreset = str(exp_row[8])  # type: ignore[assignment]

            output_key = (
                f"workspaces/{payload.workspace_id}/exports/{payload.project_id}/"
                f"{payload.clip_id}/{payload.export_job_id}.{out_fmt}"
            )
            srt_key = (
                f"workspaces/{payload.workspace_id}/exports/{payload.project_id}/"
                f"{payload.clip_id}/{payload.export_job_id}.srt"
                if bool(exp_row[10])
                else None
            )

            render_config = ExportRenderConfig(
                export_id=payload.export_job_id,
                video_id=payload.video_id,
                source_storage_key=source_storage_key,
                output_storage_key=output_key,
                srt_storage_key=srt_key,
                segments=segments,
                source_has_audio=source_has_audio,
                resolution=res_preset,
                output_format=out_fmt,
                quality_preset=qual_preset,
                template=template_cfg,
                burn_subtitles=bool(exp_row[9]),
                export_srt_sidecar=bool(exp_row[10]),
                cues=tuple(cues_list),
                storage_root=storage_root,
                temp_root=temp_root,
                min_free_disk_bytes=min_free_disk_bytes,
                ffmpeg_timeout_seconds=ffmpeg_timeout_seconds,
                ffprobe_timeout_seconds=ffprobe_timeout_seconds,
                logo_storage_key=logo_key,
                intro_storage_key=intro_key,
                intro_duration_ms=intro_dur_ms,
                intro_has_audio=intro_audio,
                outro_storage_key=outro_key,
                outro_duration_ms=outro_dur_ms,
                outro_has_audio=outro_audio,
                ffmpeg_threads=int(ctx.get("ffmpeg_threads", 2)),
            )

            await session.execute(
                text(
                    """
                    UPDATE export_jobs
                    SET status = 'processing', current_stage = 'preparing_assets',
                        progress_pct = 5, error_code = NULL, error_message = NULL, updated_at = :now
                    WHERE id = :export_job_id
                    """
                ),
                {"now": now, "export_job_id": payload.export_job_id},
            )
            await session.execute(
                text(
                    """
                    UPDATE processing_jobs
                    SET status = 'processing', stage = 'preparing_assets', percent = 5,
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
                stage="preparing_assets",
                message="Starting Phase 9 video export pipeline",
                detail={"export_job_id": str(payload.export_job_id), "clip_id": str(payload.clip_id)},
            )

    async def _on_stage(stage: str, pct: int, message: str) -> None:
        ts = datetime.now(timezone.utc)
        exp_status = "verifying" if stage == "verifying_quality" else "processing"
        async with session_factory() as s:
            async with s.begin():
                await s.execute(
                    text(
                        """
                        UPDATE export_jobs
                        SET status = :exp_status, current_stage = :stage, progress_pct = :pct, updated_at = :now
                        WHERE id = :export_job_id AND status != 'cancelled'
                        """
                    ),
                    {
                        "exp_status": exp_status,
                        "stage": stage,
                        "pct": pct,
                        "now": ts,
                        "export_job_id": payload.export_job_id,
                    },
                )
                await s.execute(
                    text(
                        "UPDATE processing_jobs SET stage = :stage, percent = :pct, updated_at = :now WHERE id = :job_id"
                    ),
                    {"stage": stage, "pct": pct, "now": ts, "job_id": payload.job_id},
                )
                await _append_job_event(
                    s,
                    job_id=payload.job_id,
                    video_id=payload.video_id,
                    status="processing",
                    stage=stage,
                    message=message,
                    detail={"export_job_id": str(payload.export_job_id)},
                )

    async def _on_progress(snap: RenderProgressSnapshot) -> None:
        ts = datetime.now(timezone.utc)
        mapped_pct = min(90, 20 + int(round(snap.progress_pct * 0.7)))
        async with session_factory() as s:
            async with s.begin():
                await s.execute(
                    text(
                        """
                        UPDATE export_jobs
                        SET progress_pct = :pct, eta_seconds = :eta, fps = :fps,
                            out_time_ms = :out_time_ms, updated_at = :now
                        WHERE id = :export_job_id AND status NOT IN ('cancelled', 'completed')
                        """
                    ),
                    {
                        "pct": mapped_pct,
                        "eta": snap.eta_seconds,
                        "fps": snap.fps,
                        "out_time_ms": snap.out_time_ms,
                        "now": ts,
                        "export_job_id": payload.export_job_id,
                    },
                )
                await s.execute(
                    text("UPDATE processing_jobs SET percent = :pct, updated_at = :now WHERE id = :job_id"),
                    {"pct": mapped_pct, "now": ts, "job_id": payload.job_id},
                )

    async def _is_cancelled() -> bool:
        async with session_factory() as s:
            row = (
                await s.execute(
                    text("SELECT status FROM export_jobs WHERE id = :export_job_id"),
                    {"export_job_id": payload.export_job_id},
                )
            ).first()
            return bool(row is not None and str(row[0]) == "cancelled")

    pipeline_runner = ctx.get("export_pipeline_runner") or execute_export_pipeline
    assert render_config is not None

    try:
        result = await pipeline_runner(
            render_config,
            on_stage=_on_stage,
            on_progress=_on_progress,
            cancel_checker=_is_cancelled,
        )
    except QualityVerificationError as exc:
        err_now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=exc.message,
                    now=err_now,
                    quality_report=exc.report.model_dump(mode="json"),
                )
    except MediaProcessingError as exc:
        err_now = datetime.now(timezone.utc)
        if exc.code == MediaErrorCode.CANCELLED:
            async with session_factory() as session:
                async with session.begin():
                    return await _fail_export(
                        session,
                        payload=payload,
                        error_code=exc.code,
                        error_message=exc.message,
                        now=err_now,
                        status_value="cancelled",
                    )
        if exc.retryable and job_try < max_tries:
            async with session_factory() as session:
                async with session.begin():
                    await session.execute(
                        text(
                            """
                            UPDATE export_jobs
                            SET status = 'retrying', current_stage = 'retrying',
                                error_code = :error_code, error_message = :error_message, updated_at = :now
                            WHERE id = :export_job_id
                            """
                        ),
                        {
                            "error_code": exc.code,
                            "error_message": exc.message[:500],
                            "now": err_now,
                            "export_job_id": payload.export_job_id,
                        },
                    )
                    await session.execute(
                        text(
                            """
                            UPDATE processing_jobs
                            SET status = 'retrying', stage = 'retrying',
                                error_code = :error_code, error_message = :error_message, updated_at = :now
                            WHERE id = :job_id
                            """
                        ),
                        {
                            "error_code": exc.code,
                            "error_message": exc.message[:500],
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
                        message=f"Retrying export job after transient error: {exc.code}",
                        detail={"job_try": job_try, "error_code": exc.code},
                    )
            raise Retry(defer=compute_backoff_seconds(job_try, base_seconds=5.0, max_seconds=60.0)) from exc

        async with session_factory() as session:
            async with session.begin():
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code=exc.code,
                    error_message=exc.message,
                    now=err_now,
                )
    except Exception as exc:
        err_now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                return await _fail_export(
                    session,
                    payload=payload,
                    error_code="export_unexpected_error",
                    error_message=f"Export render failed: {type(exc).__name__}: {exc}",
                    now=err_now,
                )

    done_now = datetime.now(timezone.utc)
    probe_meta = result.probe_details.metadata
    report_json = result.quality_report.model_dump(mode="json")

    async with session_factory() as session:
        async with session.begin():
            await session.execute(
                text(
                    """
                    UPDATE export_jobs
                    SET status = 'completed',
                        current_stage = 'completed',
                        progress_pct = 100,
                        eta_seconds = 0,
                        output_storage_key = :output_storage_key,
                        srt_storage_key = :srt_storage_key,
                        output_size_bytes = :output_size_bytes,
                        output_duration_ms = :output_duration_ms,
                        output_width = :output_width,
                        output_height = :output_height,
                        output_sha256 = :output_sha256,
                        output_codec_video = :output_codec_video,
                        output_codec_audio = :output_codec_audio,
                        quality_report = CAST(:quality_report AS json),
                        warnings = CAST(:warnings AS json),
                        error_code = NULL,
                        error_message = NULL,
                        completed_at = :now,
                        updated_at = :now
                    WHERE id = :export_job_id
                    """
                ),
                {
                    "output_storage_key": result.output_storage_key,
                    "srt_storage_key": result.srt_storage_key,
                    "output_size_bytes": result.output_size_bytes,
                    "output_duration_ms": probe_meta.duration_ms,
                    "output_width": probe_meta.width,
                    "output_height": probe_meta.height,
                    "output_sha256": result.output_sha256,
                    "output_codec_video": probe_meta.video_codec,
                    "output_codec_audio": probe_meta.audio_codec,
                    "quality_report": json.dumps(report_json),
                    "warnings": json.dumps(list(result.warnings)),
                    "now": done_now,
                    "export_job_id": payload.export_job_id,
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
                message="Rendered video export and passed all 6 quality verification checks.",
                detail={
                    "export_job_id": str(payload.export_job_id),
                    "output_storage_key": result.output_storage_key,
                    "output_size_bytes": result.output_size_bytes,
                },
            )
            export_sec = max(1.0, float(probe_meta.duration_ms or 0) / 1000.0)
            est_export_cost = (Decimal(str(export_sec)) / Decimal("60")) * Decimal("0.006000")
            await record_worker_cost_event(
                session,
                workspace_id=payload.workspace_id,
                project_id=payload.project_id,
                job_id=payload.job_id,
                category="video_export",
                provider="ffmpeg",
                operation="render_video_export",
                units=export_sec,
                unit_kind="seconds",
                estimated_cost_usd=est_export_cost,
                metadata={"export_job_id": str(payload.export_job_id)},
            )

    return {
        "status": "completed",
        "job_id": str(payload.job_id),
        "export_job_id": str(payload.export_job_id),
        "output_storage_key": result.output_storage_key,
        "output_size_bytes": result.output_size_bytes,
    }
