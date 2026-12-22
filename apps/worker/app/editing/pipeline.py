from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
import hashlib
import inspect
import os
from pathlib import Path, PurePosixPath
import shutil
import time
import uuid

from app.editing.ffmpeg_builder import RenderPlan, build_ffmpeg_export_command
from app.editing.progress import FFmpegProgressParser, RenderProgressSnapshot
from app.editing.schemas import (
    EffectiveTemplateConfig,
    ExportQualityReport,
    OutputFormat,
    QualityPreset,
    ResolutionPreset,
    SubtitleCueItem,
    TrimSegmentSpec,
    resolve_output_dimensions,
)
from app.editing.subtitles import serialize_cues_to_ass, serialize_cues_to_srt
from app.editing.verify import ExportProbeDetails, probe_and_verify_export
from app.media.errors import (
    MediaErrorCode,
    MediaProcessingError,
    MediaTimeoutError,
    TransientMediaError,
)
from app.media.runner import ensure_sufficient_disk_space, truncate_stderr
from app.media.validator import resolve_confined_storage_path
from app.media.workspace import TempMediaWorkspace

ALLOWED_EXPORT_STORAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".mp4", ".mov", ".mkv", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".srt", ".wav"}
)


class QualityVerificationError(MediaProcessingError):
    """Permanent failure raised when rendered export fails 6-check verification."""

    def __init__(
        self,
        message: str,
        *,
        report: ExportQualityReport,
    ) -> None:
        super().__init__(
            "quality_verification_failed",
            message,
            retryable=False,
            stage="verifying_quality",
        )
        self.report = report


@dataclass(frozen=True, slots=True)
class ExportRenderConfig:
    export_id: uuid.UUID
    video_id: uuid.UUID
    source_storage_key: str
    output_storage_key: str
    srt_storage_key: str | None
    segments: tuple[TrimSegmentSpec, ...]
    source_has_audio: bool
    resolution: ResolutionPreset
    output_format: OutputFormat
    quality_preset: QualityPreset
    template: EffectiveTemplateConfig
    burn_subtitles: bool
    export_srt_sidecar: bool
    cues: tuple[SubtitleCueItem, ...]
    storage_root: Path
    temp_root: Path | None = None
    min_free_disk_bytes: int = 512 * 1024 * 1024
    ffmpeg_timeout_seconds: float = 600.0
    ffprobe_timeout_seconds: float = 30.0
    logo_storage_key: str | None = None
    intro_storage_key: str | None = None
    intro_duration_ms: int = 0
    intro_has_audio: bool = False
    outro_storage_key: str | None = None
    outro_duration_ms: int = 0
    outro_has_audio: bool = False
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    ffmpeg_threads: int = 2


@dataclass(frozen=True, slots=True)
class ExportRenderResult:
    output_storage_key: str
    srt_storage_key: str | None
    output_size_bytes: int
    output_sha256: str
    probe_details: ExportProbeDetails
    quality_report: ExportQualityReport
    warnings: tuple[str, ...]


ProgressCallback = Callable[[RenderProgressSnapshot], Awaitable[None] | None]
CancelChecker = Callable[[], Awaitable[bool] | bool]
StageCallback = Callable[[str, int, str], Awaitable[None] | None]
ProbeRunner = Callable[..., Awaitable[tuple[ExportQualityReport, ExportProbeDetails | None]]]


async def _maybe_await(res: object) -> None:
    if inspect.isawaitable(res):
        await res


async def _check_cancelled(checker: CancelChecker | None) -> bool:
    if checker is None:
        return False
    res = checker()
    if inspect.isawaitable(res):
        return bool(await res)
    return bool(res)


def _compute_file_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(256 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def _atomic_store_file(src_path: Path, storage_root: Path, storage_key: str) -> int:
    dest = resolve_confined_storage_path(
        storage_root,
        storage_key,
        allowed_extensions=ALLOWED_EXPORT_STORAGE_EXTENSIONS,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = storage_root.resolve() / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_dest = tmp_dir / f"{uuid.uuid4()}.part"
    try:
        shutil.copy2(src_path, tmp_dest)
        os.replace(tmp_dest, dest)
        return dest.stat().st_size
    except BaseException:
        tmp_dest.unlink(missing_ok=True)
        raise


async def run_ffmpeg_with_progress(
    argv: Sequence[str],
    *,
    cwd: Path,
    expected_duration_ms: int,
    timeout_seconds: float,
    on_progress: ProgressCallback | None = None,
    cancel_checker: CancelChecker | None = None,
    throttle_seconds: float = 0.75,
) -> None:
    """Execute FFmpeg via list argv (never shell=True) with streaming progress, cancellation & kill cleanup."""
    if timeout_seconds <= 0:
        raise MediaProcessingError(
            MediaErrorCode.FFMPEG_EXEC_FAILED,
            "FFmpeg timeout must be positive.",
            retryable=False,
            stage="rendering_video",
        )

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise TransientMediaError(
            MediaErrorCode.FFMPEG_EXEC_FAILED,
            f"Failed to launch ffmpeg: {type(exc).__name__}",
            stage="rendering_video",
        ) from exc

    parser = FFmpegProgressParser(expected_duration_ms=expected_duration_ms)
    last_emit_ts = 0.0
    last_emit_pct = -1
    stderr_chunks: list[bytes] = []

    async def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        total_len = 0
        while True:
            chunk = await proc.stderr.read(4096)
            if not chunk:
                break
            if total_len < 32_768:
                stderr_chunks.append(chunk)
                total_len += len(chunk)

    async def _read_progress() -> None:
        nonlocal last_emit_ts, last_emit_pct
        if proc.stdout is None:
            return
        while True:
            raw_line = await proc.stdout.readline()
            if not raw_line:
                break
            if await _check_cancelled(cancel_checker):
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
                raise MediaProcessingError(
                    MediaErrorCode.CANCELLED,
                    "Export job cancelled by user during render.",
                    retryable=False,
                    stage="cancelled",
                )
            snap = parser.feed_line(raw_line.decode("utf-8", errors="replace"))
            if snap is None or on_progress is None:
                continue
            now_m = time.monotonic()
            if (
                snap.is_end
                or (now_m - last_emit_ts) >= throttle_seconds
                or abs(snap.progress_pct - last_emit_pct) >= 5
            ):
                last_emit_ts = now_m
                last_emit_pct = snap.progress_pct
                await _maybe_await(on_progress(snap))

    stderr_task = asyncio.create_task(_drain_stderr())
    try:
        await asyncio.wait_for(
            asyncio.gather(_read_progress(), stderr_task, proc.wait()),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
        stderr_task.cancel()
        raise MediaTimeoutError(
            MediaErrorCode.FFMPEG_TIMEOUT,
            f"FFmpeg render exceeded timeout of {timeout_seconds}s.",
            stage="rendering_video",
        ) from exc
    except BaseException:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
        stderr_task.cancel()
        raise

    if int(proc.returncode or 0) != 0:
        err_preview = truncate_stderr(b"".join(stderr_chunks))
        raise MediaProcessingError(
            MediaErrorCode.FFMPEG_NONZERO_EXIT,
            f"FFmpeg exited with code {proc.returncode}: {err_preview}",
            retryable=False,
            stage="rendering_video",
        )


FFmpegRunner = Callable[..., Awaitable[None]]


async def execute_export_pipeline(
    config: ExportRenderConfig,
    *,
    on_stage: StageCallback | None = None,
    on_progress: ProgressCallback | None = None,
    cancel_checker: CancelChecker | None = None,
    ffmpeg_runner: FFmpegRunner = run_ffmpeg_with_progress,
    quality_prober: ProbeRunner = probe_and_verify_export,
) -> ExportRenderResult:
    """Run non-destructive editing, subtitle burn-in, verification, and atomic storage publish."""
    ensure_sufficient_disk_space(config.storage_root, config.min_free_disk_bytes, stage="preparing_assets")
    width, height = resolve_output_dimensions(config.template.aspect_ratio, config.resolution)
    clip_duration_ms = sum(seg.duration_ms for seg in config.segments)
    total_duration_ms = clip_duration_ms + max(0, config.intro_duration_ms) + max(0, config.outro_duration_ms)

    with TempMediaWorkspace(
        video_id=config.export_id,
        temp_root=config.temp_root,
        prefix="cia_export_",
    ) as ws:
        if await _check_cancelled(cancel_checker):
            raise MediaProcessingError(
                MediaErrorCode.CANCELLED,
                "Export cancelled prior to asset staging.",
                retryable=False,
                stage="cancelled",
            )

        if on_stage is not None:
            await _maybe_await(on_stage("preparing_assets", 8, "Staging source media and brand assets"))

        src_path = resolve_confined_storage_path(
            config.storage_root,
            config.source_storage_key,
            allowed_extensions=ALLOWED_EXPORT_STORAGE_EXTENSIONS,
        )
        if not src_path.is_file():
            raise MediaProcessingError(
                MediaErrorCode.MISSING_SOURCE_FILE,
                "Source video file not found in storage.",
                retryable=False,
                stage="preparing_assets",
            )
        src_ext = PurePosixPath(config.source_storage_key).suffix.lower()
        local_source_name = f"source{src_ext}"
        await asyncio.to_thread(shutil.copy2, src_path, ws.root / local_source_name)

        local_logo_name: str | None = None
        if config.logo_storage_key and config.template.logo_placement != "none":
            lp = resolve_confined_storage_path(
                config.storage_root,
                config.logo_storage_key,
                allowed_extensions=ALLOWED_EXPORT_STORAGE_EXTENSIONS,
            )
            if not lp.is_file():
                raise MediaProcessingError(
                    MediaErrorCode.MISSING_SOURCE_FILE,
                    "Configured brand logo asset was not found.",
                    retryable=False,
                    stage="preparing_assets",
                )
            local_logo_name = f"logo{PurePosixPath(config.logo_storage_key).suffix.lower()}"
            await asyncio.to_thread(shutil.copy2, lp, ws.root / local_logo_name)

        local_intro_name: str | None = None
        if config.intro_storage_key and config.intro_duration_ms > 0:
            ip = resolve_confined_storage_path(
                config.storage_root,
                config.intro_storage_key,
                allowed_extensions=ALLOWED_EXPORT_STORAGE_EXTENSIONS,
            )
            if not ip.is_file():
                raise MediaProcessingError(
                    MediaErrorCode.MISSING_SOURCE_FILE,
                    "Configured brand intro clip was not found.",
                    retryable=False,
                    stage="preparing_assets",
                )
            local_intro_name = f"intro{PurePosixPath(config.intro_storage_key).suffix.lower()}"
            await asyncio.to_thread(shutil.copy2, ip, ws.root / local_intro_name)

        local_outro_name: str | None = None
        if config.outro_storage_key and config.outro_duration_ms > 0:
            op = resolve_confined_storage_path(
                config.storage_root,
                config.outro_storage_key,
                allowed_extensions=ALLOWED_EXPORT_STORAGE_EXTENSIONS,
            )
            if not op.is_file():
                raise MediaProcessingError(
                    MediaErrorCode.MISSING_SOURCE_FILE,
                    "Configured brand outro clip was not found.",
                    retryable=False,
                    stage="preparing_assets",
                )
            local_outro_name = f"outro{PurePosixPath(config.outro_storage_key).suffix.lower()}"
            await asyncio.to_thread(shutil.copy2, op, ws.root / local_outro_name)

        # Subtitle preparation
        if on_stage is not None:
            await _maybe_await(on_stage("generating_subtitles", 15, "Preparing clip-relative SRT & ASS subtitles"))

        local_subs_ass: str | None = None
        local_srt_path: Path | None = None
        if config.export_srt_sidecar and config.srt_storage_key:
            srt_content = serialize_cues_to_srt(config.cues, offset_ms=0)
            local_srt_path = ws.root / "sidecar.srt"
            local_srt_path.write_text(srt_content, encoding="utf-8")

        if config.burn_subtitles and config.cues:
            ass_content = serialize_cues_to_ass(
                config.cues,
                config.template.caption_style,
                width=width,
                height=height,
                offset_ms=max(0, config.intro_duration_ms),
            )
            local_subs_ass = "subs.ass"
            (ws.root / local_subs_ass).write_text(ass_content, encoding="utf-8")

        if await _check_cancelled(cancel_checker):
            raise MediaProcessingError(
                MediaErrorCode.CANCELLED,
                "Export cancelled prior to rendering.",
                retryable=False,
                stage="cancelled",
            )

        local_output_name = f"output.{config.output_format}"
        local_output_path = ws.root / local_output_name
        plan = RenderPlan(
            source_filename=local_source_name,
            output_filename=local_output_name,
            segments=config.segments,
            source_has_audio=config.source_has_audio,
            resolution=config.resolution,
            output_format=config.output_format,
            quality_preset=config.quality_preset,
            template=config.template,
            burn_subtitles=bool(local_subs_ass),
            subtitles_filename=local_subs_ass,
            logo_filename=local_logo_name,
            intro_filename=local_intro_name,
            intro_duration_ms=config.intro_duration_ms,
            intro_has_audio=config.intro_has_audio,
            outro_filename=local_outro_name,
            outro_duration_ms=config.outro_duration_ms,
            outro_has_audio=config.outro_has_audio,
        )
        argv = build_ffmpeg_export_command(
            plan,
            ffmpeg_bin=config.ffmpeg_bin,
            threads=config.ffmpeg_threads,
        )

        if on_stage is not None:
            await _maybe_await(on_stage("rendering_video", 20, "Rendering edited video with FFmpeg"))

        await ffmpeg_runner(
            argv,
            cwd=ws.root,
            expected_duration_ms=total_duration_ms,
            timeout_seconds=config.ffmpeg_timeout_seconds,
            on_progress=on_progress,
            cancel_checker=cancel_checker,
        )

        if await _check_cancelled(cancel_checker):
            raise MediaProcessingError(
                MediaErrorCode.CANCELLED,
                "Export cancelled after FFmpeg render before publishing.",
                retryable=False,
                stage="cancelled",
            )

        if on_stage is not None:
            await _maybe_await(on_stage("verifying_quality", 92, "Running 6-check quality & A/V sync verification"))

        expect_audio = bool(
            config.source_has_audio or config.intro_has_audio or config.outro_has_audio
        )
        report, details = await quality_prober(
            local_output_path,
            expected_total_duration_ms=total_duration_ms,
            expected_clip_duration_ms=clip_duration_ms,
            aspect_ratio=config.template.aspect_ratio,
            resolution=config.resolution,
            output_format=config.output_format,
            cues=config.cues,
            expect_audio=expect_audio,
            ffprobe_bin=config.ffprobe_bin,
            timeout_seconds=config.ffprobe_timeout_seconds,
        )
        if not report.passed or details is None:
            local_output_path.unlink(missing_ok=True)
            raise QualityVerificationError(
                "Rendered export failed automated quality verification: "
                + "; ".join(report.failed_reasons or ["unknown_failure"]),
                report=report,
            )

        if on_stage is not None:
            await _maybe_await(on_stage("uploading_artifacts", 96, "Storing verified video & subtitle artifacts"))

        output_sha256 = await asyncio.to_thread(_compute_file_sha256, local_output_path)
        stored_size = await asyncio.to_thread(
            _atomic_store_file,
            local_output_path,
            config.storage_root,
            config.output_storage_key,
        )

        published_srt_key: str | None = None
        if local_srt_path is not None and config.srt_storage_key and local_srt_path.is_file():
            await asyncio.to_thread(
                _atomic_store_file,
                local_srt_path,
                config.storage_root,
                config.srt_storage_key,
            )
            published_srt_key = config.srt_storage_key

        return ExportRenderResult(
            output_storage_key=config.output_storage_key,
            srt_storage_key=published_srt_key,
            output_size_bytes=stored_size,
            output_sha256=output_sha256,
            probe_details=details,
            quality_report=report,
            warnings=tuple(report.warnings),
        )
