from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_worker_config
from app.core.prod_validator import validate_worker_production_config
from app.jobs.analyze_content import analyze_video_content
from app.jobs.cleanup_workspace_storage import cleanup_deleted_workspace_storage
from app.jobs.discover_clips import discover_video_clips
from app.jobs.extract_style_blueprint import extract_style_blueprint
from app.jobs.generate_publishing import generate_clip_publishing
from app.jobs.generate_style_coaching import generate_style_coaching_report
from app.jobs.health_ping import ping_job
from app.jobs.probe_metadata import probe_video_metadata
from app.jobs.render_export import render_video_export
from app.jobs.transcribe_audio import transcribe_video_audio
from app.logging import configure_worker_logging
from app.media.workspace import sweep_stale_workspaces
from app.reliability import WorkerHeartbeatReporter, select_worker_tasks

logger = logging.getLogger(__name__)
_config = get_worker_config()


async def on_startup(ctx: dict[str, Any]) -> None:
    configure_worker_logging(log_level=_config.log_level, env=_config.env)
    startup_warnings = validate_worker_production_config(_config)
    for warn in startup_warnings:
        logger.warning(warn)
    statement_timeout = int(getattr(_config, "db_statement_timeout_ms", 15000))
    engine = create_async_engine(
        _config.database_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"server_settings": {"statement_timeout": str(statement_timeout)}},
    )
    ctx["env"] = _config.env
    ctx["db_engine"] = engine
    ctx["db_session_factory"] = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    ctx["storage_root"] = _config.storage_root
    ctx["ffprobe_timeout_seconds"] = _config.ffprobe_timeout_seconds
    ctx["ffmpeg_timeout_seconds"] = _config.ffmpeg_timeout_seconds
    ctx["min_free_disk_bytes"] = _config.min_free_disk_mb * 1024 * 1024
    ctx["media_temp_root"] = _config.media_temp_root
    ctx["max_video_duration_seconds"] = _config.max_video_duration_seconds
    ctx["max_tries"] = _config.arq_max_tries
    ctx["transcription_provider"] = _config.transcription_provider
    ctx["transcription_model_size"] = _config.transcription_model_size
    ctx["transcription_device"] = _config.transcription_device
    ctx["transcription_compute_type"] = _config.transcription_compute_type
    ctx["transcription_cpu_threads"] = _config.transcription_cpu_threads
    ctx["transcription_download_root"] = _config.transcription_download_root
    ctx["transcription_vad_filter"] = _config.transcription_vad_filter
    ctx["transcription_timeout_seconds"] = _config.transcription_timeout_seconds
    ctx["llm_provider"] = _config.llm_provider
    ctx["llm_model_id"] = _config.llm_model_id
    ctx["llm_timeout_seconds"] = _config.llm_timeout_seconds
    ctx["llm_max_repair_attempts"] = _config.llm_max_repair_attempts
    ctx["max_llm_calls_per_analysis"] = _config.max_llm_calls_per_analysis
    ctx["max_estimated_cost_usd_per_analysis"] = str(_config.max_estimated_cost_usd_per_analysis)
    ctx["clip_prompt_version"] = _config.clip_prompt_version
    ctx["max_clip_llm_calls_per_run"] = _config.max_clip_llm_calls_per_run
    ctx["max_clip_estimated_cost_usd_per_run"] = str(_config.max_clip_estimated_cost_usd_per_run)
    ctx["publishing_prompt_version"] = _config.publishing_prompt_version
    ctx["max_publishing_llm_calls_per_run"] = _config.max_publishing_llm_calls_per_run
    ctx["max_publishing_estimated_cost_usd_per_run"] = str(
        _config.max_publishing_estimated_cost_usd_per_run
    )
    ctx["style_prompt_version"] = _config.style_prompt_version
    ctx["max_style_llm_calls_per_run"] = _config.max_style_llm_calls_per_run
    ctx["max_style_estimated_cost_usd_per_run"] = str(
        _config.max_style_estimated_cost_usd_per_run
    )
    ctx["style_reference_max_duration_seconds"] = _config.style_reference_max_duration_seconds
    ctx["export_ffmpeg_timeout_seconds"] = _config.export_ffmpeg_timeout_seconds
    ctx["ffmpeg_threads"] = _config.ffmpeg_threads
    ctx["worker_profile"] = _config.worker_profile
    ctx["worker_concurrency_max_per_workspace"] = _config.worker_concurrency_max_per_workspace
    heartbeat = WorkerHeartbeatReporter(
        redis_client=ctx.get("redis"),
        worker_profile=_config.worker_profile,
        ttl_seconds=_config.worker_heartbeat_ttl_seconds,
    )
    await heartbeat.start()
    ctx["heartbeat_reporter"] = heartbeat
    temp_root = Path(_config.media_temp_root) if _config.media_temp_root else None
    swept = sweep_stale_workspaces(
        temp_root,
        max_age_seconds=_config.stale_workspace_max_age_seconds,
    )
    swept_transcribe = sweep_stale_workspaces(
        temp_root,
        max_age_seconds=_config.stale_workspace_max_age_seconds,
        prefix="cia_transcribe_",
    )
    swept_export = sweep_stale_workspaces(
        temp_root,
        max_age_seconds=_config.stale_workspace_max_age_seconds,
        prefix="cia_export_",
    )
    logger.info(
        "ARQ worker started",
        extra={
            "extra_fields": {
                "max_tries": _config.arq_max_tries,
                "swept_workspaces": swept + swept_transcribe + swept_export,
            }
        },
    )


async def on_shutdown(ctx: dict[str, Any]) -> None:
    heartbeat = ctx.get("heartbeat_reporter")
    if heartbeat is not None:
        await heartbeat.stop()
    engine = ctx.get("db_engine")
    if engine is not None:
        await engine.dispose()
    logger.info("ARQ worker shutting down", extra={"extra_fields": {"env": ctx.get("env")}})


_ALL_WORKER_FUNCTIONS = [
    ping_job,
    probe_video_metadata,
    transcribe_video_audio,
    analyze_video_content,
    discover_video_clips,
    generate_clip_publishing,
    render_video_export,
    extract_style_blueprint,
    generate_style_coaching_report,
    cleanup_deleted_workspace_storage,
]


class WorkerSettings:
    """ARQ WorkerSettings entrypoint (`arq app.main.WorkerSettings`)."""

    functions = select_worker_tasks(_ALL_WORKER_FUNCTIONS, _config.worker_profile)
    redis_settings = _config.to_redis_settings()
    max_tries = _config.arq_max_tries
    job_timeout = _config.arq_job_timeout_seconds
    poll_delay = _config.arq_poll_delay_seconds
    on_startup = on_startup
    on_shutdown = on_shutdown
