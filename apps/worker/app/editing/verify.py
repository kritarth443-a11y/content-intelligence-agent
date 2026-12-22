from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.editing.schemas import (
    AspectRatio,
    ExportQualityReport,
    OutputFormat,
    QualityCheckItem,
    ResolutionPreset,
    SubtitleCueItem,
    resolve_output_dimensions,
)
from app.editing.subtitles import validate_subtitle_cues
from app.media.errors import MediaErrorCode, MediaProcessingError
from app.media.ffprobe import (
    ExtractedVideoMetadata,
    parse_ffprobe_output,
)
from app.media.runner import run_media_command, truncate_stderr

_EXPECTED_VIDEO_CODECS: dict[OutputFormat, set[str]] = {
    "mp4": {"h264", "avc1"},
    "mov": {"h264", "avc1"},
    "webm": {"vp9", "vp8"},
}
_EXPECTED_AUDIO_CODECS: dict[OutputFormat, set[str]] = {
    "mp4": {"aac"},
    "mov": {"aac"},
    "webm": {"opus"},
}


@dataclass(frozen=True, slots=True)
class ExportProbeDetails:
    metadata: ExtractedVideoMetadata
    video_duration_ms: int | None
    audio_duration_ms: int | None
    video_start_ms: int | None
    audio_start_ms: int | None
    pix_fmt: str | None


def parse_export_probe_details(raw_stdout: str, file_size_bytes: int) -> ExportProbeDetails:
    import json

    meta = parse_ffprobe_output(raw_stdout, file_size_bytes)
    payload = json.loads(raw_stdout)
    streams = payload.get("streams") or []

    v_dur: int | None = None
    a_dur: int | None = None
    v_start: int | None = None
    a_start: int | None = None
    pix_fmt: str | None = None

    for stream in streams:
        if not isinstance(stream, dict):
            continue
        stype = str(stream.get("codec_type") or "")
        raw_d = stream.get("duration")
        raw_s = stream.get("start_time")
        dur_ms = int(round(float(raw_d) * 1000)) if raw_d not in (None, "", "N/A") else None
        start_ms = int(round(float(raw_s) * 1000)) if raw_s not in (None, "", "N/A") else 0
        if stype == "video" and v_dur is None:
            v_dur = dur_ms if dur_ms is not None else meta.duration_ms
            v_start = start_ms
            pix_fmt = str(stream.get("pix_fmt") or "") or None
        elif stype == "audio" and a_dur is None:
            a_dur = dur_ms
            a_start = start_ms

    return ExportProbeDetails(
        metadata=meta,
        video_duration_ms=v_dur,
        audio_duration_ms=a_dur,
        video_start_ms=v_start,
        audio_start_ms=a_start,
        pix_fmt=pix_fmt,
    )


def verify_rendered_export(
    *,
    file_exists: bool,
    file_size_bytes: int,
    probe: ExportProbeDetails | None,
    expected_total_duration_ms: int,
    expected_clip_duration_ms: int,
    aspect_ratio: AspectRatio,
    resolution: ResolutionPreset,
    output_format: OutputFormat,
    cues: Sequence[SubtitleCueItem] = (),
    expect_audio: bool = True,
    duration_tolerance_ms: int | None = None,
    av_duration_drift_tolerance_ms: int = 350,
    av_start_offset_tolerance_ms: int = 150,
) -> ExportQualityReport:
    """Run all 6 automated post-render quality & A/V sync checks before export completion."""
    checks: list[QualityCheckItem] = []
    warnings: list[str] = []
    failed: list[str] = []

    exp_w, exp_h = resolve_output_dimensions(aspect_ratio, resolution)
    dur_tol = (
        duration_tolerance_ms
        if duration_tolerance_ms is not None
        else max(500, int(round(expected_total_duration_ms * 0.02)))
    )

    # 1. File integrity
    if not file_exists or file_size_bytes <= 0 or probe is None:
        checks.append(
            QualityCheckItem(
                name="file_integrity",
                status="fail",
                expected="Non-empty readable media file",
                actual=f"exists={file_exists}, size={file_size_bytes}",
                message="Rendered output artifact is missing, empty, or unreadable by ffprobe.",
            )
        )
        failed.append("file_integrity")
        return ExportQualityReport(
            passed=False,
            checks=checks,
            warnings=warnings,
            failed_reasons=["file_integrity: Rendered file missing, empty, or unreadable."],
        )

    meta = probe.metadata
    checks.append(
        QualityCheckItem(
            name="file_integrity",
            status="pass",
            expected="size > 0 bytes",
            actual=f"{file_size_bytes} bytes",
            message="Rendered container opened and parsed cleanly.",
        )
    )

    # 2. Timestamps and duration
    dur_diff = abs(meta.duration_ms - expected_total_duration_ms)
    if dur_diff <= dur_tol:
        checks.append(
            QualityCheckItem(
                name="timestamps_and_duration",
                status="pass",
                expected=f"{expected_total_duration_ms}ms ± {dur_tol}ms",
                actual=f"{meta.duration_ms}ms",
                message="Output duration matches trimmed/concat timeline within tolerance.",
            )
        )
    else:
        msg = f"Output duration {meta.duration_ms}ms drifted from expected {expected_total_duration_ms}ms by {dur_diff}ms."
        checks.append(
            QualityCheckItem(
                name="timestamps_and_duration",
                status="fail",
                expected=f"{expected_total_duration_ms}ms ± {dur_tol}ms",
                actual=f"{meta.duration_ms}ms",
                message=msg,
            )
        )
        failed.append(f"timestamps_and_duration: {msg}")

    # 3. A/V sync
    if not meta.has_audio:
        if expect_audio:
            msg = "Audio stream missing when audio was expected."
            checks.append(
                QualityCheckItem(
                    name="av_sync",
                    status="fail",
                    expected="Synced video + audio streams",
                    actual="has_audio=False",
                    message=msg,
                )
            )
            failed.append(f"av_sync: {msg}")
        else:
            warn_msg = "Source media contained no audio stream; exported with silent audio track or muted."
            warnings.append(warn_msg)
            checks.append(
                QualityCheckItem(
                    name="av_sync",
                    status="warn",
                    expected="Source audio absent (warning expected)",
                    actual="has_audio=False",
                    message=warn_msg,
                )
            )
    else:
        v_dur = probe.video_duration_ms if probe.video_duration_ms is not None else meta.duration_ms
        a_dur = probe.audio_duration_ms if probe.audio_duration_ms is not None else meta.duration_ms
        v_start = probe.video_start_ms or 0
        a_start = probe.audio_start_ms or 0
        stream_drift = abs(v_dur - a_dur)
        pts_offset = abs(v_start - a_start)
        if stream_drift <= av_duration_drift_tolerance_ms and pts_offset <= av_start_offset_tolerance_ms:
            checks.append(
                QualityCheckItem(
                    name="av_sync",
                    status="pass",
                    expected=f"drift <= {av_duration_drift_tolerance_ms}ms, PTS offset <= {av_start_offset_tolerance_ms}ms",
                    actual=f"drift={stream_drift}ms, PTS offset={pts_offset}ms",
                    message="Video and audio streams start cleanly and stay synchronized.",
                )
            )
        else:
            msg = (
                f"A/V sync tolerance exceeded (stream drift={stream_drift}ms, "
                f"start PTS offset={pts_offset}ms)."
            )
            checks.append(
                QualityCheckItem(
                    name="av_sync",
                    status="fail",
                    expected=f"drift <= {av_duration_drift_tolerance_ms}ms, PTS offset <= {av_start_offset_tolerance_ms}ms",
                    actual=f"drift={stream_drift}ms, PTS offset={pts_offset}ms",
                    message=msg,
                )
            )
            failed.append(f"av_sync: {msg}")

    # 4. Subtitle timing
    try:
        validate_subtitle_cues(cues, clip_duration_ms=expected_clip_duration_ms)
        checks.append(
            QualityCheckItem(
                name="subtitle_timing",
                status="pass",
                expected=f"Monotonic non-overlapping cues inside [0, {expected_clip_duration_ms}ms]",
                actual=f"{len(cues)} cues validated",
                message="Subtitle timestamps are monotonic, bounded, and non-overlapping.",
            )
        )
    except ValueError as exc:
        msg = str(exc)
        checks.append(
            QualityCheckItem(
                name="subtitle_timing",
                status="fail",
                expected=f"Monotonic non-overlapping cues inside [0, {expected_clip_duration_ms}ms]",
                actual="invalid_cues",
                message=msg,
            )
        )
        failed.append(f"subtitle_timing: {msg}")

    # 5. Aspect ratio and dimensions
    if meta.width == exp_w and meta.height == exp_h and meta.width % 2 == 0 and meta.height % 2 == 0:
        checks.append(
            QualityCheckItem(
                name="aspect_ratio_and_dimensions",
                status="pass",
                expected=f"{exp_w}x{exp_h} ({aspect_ratio})",
                actual=f"{meta.width}x{meta.height} ({meta.aspect_ratio})",
                message="Rendered resolution matches target aspect ratio and even-pixel requirement.",
            )
        )
    else:
        msg = f"Expected {exp_w}x{exp_h}, got {meta.width}x{meta.height}."
        checks.append(
            QualityCheckItem(
                name="aspect_ratio_and_dimensions",
                status="fail",
                expected=f"{exp_w}x{exp_h} ({aspect_ratio})",
                actual=f"{meta.width}x{meta.height}",
                message=msg,
            )
        )
        failed.append(f"aspect_ratio_and_dimensions: {msg}")

    # 6. Encoding quality
    exp_vc = _EXPECTED_VIDEO_CODECS[output_format]
    exp_ac = _EXPECTED_AUDIO_CODECS[output_format]
    vc_ok = meta.video_codec.lower() in exp_vc
    ac_ok = (not meta.has_audio) or ((meta.audio_codec or "").lower() in exp_ac)
    pix_ok = output_format == "webm" or probe.pix_fmt in (None, "yuv420p")
    sr_ok = (not meta.has_audio) or (meta.audio_sample_rate == 48000)
    bitrate_ok = meta.bitrate_kbps > 0

    if vc_ok and ac_ok and pix_ok and sr_ok and bitrate_ok:
        checks.append(
            QualityCheckItem(
                name="encoding_quality",
                status="pass",
                expected=f"video in {sorted(exp_vc)}, audio in {sorted(exp_ac)}, yuv420p, 48kHz",
                actual=f"video={meta.video_codec}, audio={meta.audio_codec}, pix={probe.pix_fmt}, sr={meta.audio_sample_rate}, kbps={meta.bitrate_kbps}",
                message="Encoding codecs, pixel format, sample rate, and bitrate verified.",
            )
        )
    else:
        msg = (
            f"Codec/format compatibility check failed (video={meta.video_codec}, "
            f"audio={meta.audio_codec}, pix_fmt={probe.pix_fmt}, sample_rate={meta.audio_sample_rate})."
        )
        checks.append(
            QualityCheckItem(
                name="encoding_quality",
                status="fail",
                expected=f"video in {sorted(exp_vc)}, audio in {sorted(exp_ac)}, 48000Hz",
                actual=f"video={meta.video_codec}, audio={meta.audio_codec}, pix={probe.pix_fmt}, sr={meta.audio_sample_rate}",
                message=msg,
            )
        )
        failed.append(f"encoding_quality: {msg}")

    return ExportQualityReport(
        passed=len(failed) == 0,
        checks=checks,
        warnings=warnings,
        failed_reasons=failed,
    )


async def probe_and_verify_export(
    output_path: Path,
    *,
    expected_total_duration_ms: int,
    expected_clip_duration_ms: int,
    aspect_ratio: AspectRatio,
    resolution: ResolutionPreset,
    output_format: OutputFormat,
    cues: Sequence[SubtitleCueItem] = (),
    expect_audio: bool = True,
    ffprobe_bin: str = "ffprobe",
    timeout_seconds: float = 30.0,
) -> tuple[ExportQualityReport, ExportProbeDetails | None]:
    """Run ffprobe on rendered export file and execute all 6 quality checks."""
    if not output_path.is_file():
        return (
            verify_rendered_export(
                file_exists=False,
                file_size_bytes=0,
                probe=None,
                expected_total_duration_ms=expected_total_duration_ms,
                expected_clip_duration_ms=expected_clip_duration_ms,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                output_format=output_format,
                cues=cues,
                expect_audio=expect_audio,
            ),
            None,
        )

    size_bytes = output_path.stat().st_size
    if size_bytes <= 0:
        return (
            verify_rendered_export(
                file_exists=True,
                file_size_bytes=0,
                probe=None,
                expected_total_duration_ms=expected_total_duration_ms,
                expected_clip_duration_ms=expected_clip_duration_ms,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                output_format=output_format,
                cues=cues,
                expect_audio=expect_audio,
            ),
            None,
        )

    argv = [
        ffprobe_bin,
        "-v",
        "error",
        "-protocol_whitelist",
        "file,pipe",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(output_path),
    ]
    res = await run_media_command(
        argv,
        timeout_seconds=timeout_seconds,
        exec_error_code=MediaErrorCode.FFPROBE_EXEC_FAILED,
        timeout_error_code=MediaErrorCode.FFPROBE_TIMEOUT,
        stage="verifying_quality",
    )
    if res.returncode != 0:
        raise MediaProcessingError(
            MediaErrorCode.FFPROBE_NONZERO_EXIT,
            f"Export ffprobe failed: {truncate_stderr(res.stderr)}",
            retryable=False,
            stage="verifying_quality",
        )

    details = parse_export_probe_details(res.stdout.decode("utf-8", errors="replace"), size_bytes)
    report = verify_rendered_export(
        file_exists=True,
        file_size_bytes=size_bytes,
        probe=details,
        expected_total_duration_ms=expected_total_duration_ms,
        expected_clip_duration_ms=expected_clip_duration_ms,
        aspect_ratio=aspect_ratio,
        resolution=resolution,
        output_format=output_format,
        cues=cues,
        expect_audio=expect_audio,
    )
    return report, details
