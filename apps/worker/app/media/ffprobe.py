from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

from app.media.errors import MediaProcessingError


class FFprobeError(MediaProcessingError):
    """Error raised when FFprobe inspection fails."""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False,
        stage: str | None = "probing_metadata",
    ) -> None:
        super().__init__(code, message, retryable=retryable, stage=stage)


@dataclass(frozen=True, slots=True)
class ExtractedVideoMetadata:
    duration_ms: int
    width: int
    height: int
    fps: float
    aspect_ratio: str
    video_codec: str
    audio_codec: str | None
    file_size_bytes: int
    bitrate_kbps: int
    has_audio: bool
    audio_channels: int
    audio_sample_rate: int | None


def parse_fps(rate_str: str | None) -> float:
    """Safely parse FFprobe frame rate strings such as '30000/1001' or '60/1'."""
    if not rate_str:
        return 0.0
    text = rate_str.strip()
    if "/" in text:
        num_s, den_s = text.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
        except ValueError:
            return 0.0
        if den <= 0.0 or num <= 0.0:
            return 0.0
        return round(num / den, 3)
    try:
        val = float(text)
        return round(val, 3) if val > 0.0 else 0.0
    except ValueError:
        return 0.0


def compute_aspect_ratio(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "unknown"
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def parse_ffprobe_output(raw_stdout: str, file_size_bytes: int) -> ExtractedVideoMetadata:
    """Parse FFprobe JSON output into normalized video and audio metadata."""
    if not raw_stdout.strip():
        raise FFprobeError("ffprobe_empty_output", "FFprobe returned empty JSON output.")

    try:
        payload: dict[str, Any] = json.loads(raw_stdout)
    except json.JSONDecodeError as exc:
        raise FFprobeError("ffprobe_invalid_json", f"FFprobe output is not valid JSON: {exc}") from exc

    streams = payload.get("streams")
    fmt = payload.get("format")
    if not isinstance(streams, list) or not isinstance(fmt, dict):
        raise FFprobeError("ffprobe_missing_sections", "FFprobe output lacks format/streams sections.")

    video_stream = next(
        (s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"),
        None,
    )
    if video_stream is None:
        raise FFprobeError("missing_video_stream", "Media file does not contain a video stream.")

    audio_stream = next(
        (s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"),
        None,
    )

    raw_duration = fmt.get("duration") or video_stream.get("duration")
    try:
        duration_sec = float(raw_duration) if raw_duration is not None else 0.0
    except (TypeError, ValueError) as exc:
        raise FFprobeError("invalid_duration", "Unable to parse video duration.") from exc

    if duration_sec <= 0.0:
        raise FFprobeError("invalid_duration", "Video duration must be greater than 0 seconds.")

    try:
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
    except (TypeError, ValueError) as exc:
        raise FFprobeError("invalid_dimensions", "Unable to parse video dimensions.") from exc

    if width <= 0 or height <= 0:
        raise FFprobeError("invalid_dimensions", "Video width and height must be positive.")

    fps = parse_fps(video_stream.get("avg_frame_rate")) or parse_fps(video_stream.get("r_frame_rate"))
    video_codec = str(video_stream.get("codec_name") or "unknown")
    aspect_ratio = str(video_stream.get("display_aspect_ratio") or "").strip()
    if not aspect_ratio or aspect_ratio == "0:1":
        aspect_ratio = compute_aspect_ratio(width, height)

    raw_bitrate = fmt.get("bit_rate") or video_stream.get("bit_rate")
    try:
        bitrate_bps = int(float(raw_bitrate)) if raw_bitrate is not None else 0
    except (TypeError, ValueError):
        bitrate_bps = 0

    raw_size = fmt.get("size")
    try:
        resolved_size = int(raw_size) if raw_size is not None else file_size_bytes
    except (TypeError, ValueError):
        resolved_size = file_size_bytes

    has_audio = audio_stream is not None
    audio_codec = str(audio_stream.get("codec_name")) if audio_stream and audio_stream.get("codec_name") else None
    try:
        audio_channels = int(audio_stream.get("channels") or 0) if audio_stream else 0
    except (TypeError, ValueError):
        audio_channels = 0
    try:
        audio_sample_rate = (
            int(audio_stream["sample_rate"])
            if audio_stream and audio_stream.get("sample_rate") is not None
            else None
        )
    except (TypeError, ValueError):
        audio_sample_rate = None

    return ExtractedVideoMetadata(
        duration_ms=int(round(duration_sec * 1000)),
        width=width,
        height=height,
        fps=fps,
        aspect_ratio=aspect_ratio,
        video_codec=video_codec,
        audio_codec=audio_codec,
        file_size_bytes=max(0, resolved_size),
        bitrate_kbps=max(0, bitrate_bps // 1000),
        has_audio=has_audio,
        audio_channels=max(0, audio_channels),
        audio_sample_rate=audio_sample_rate,
    )


async def run_ffprobe(file_path: Path, timeout_seconds: float = 30.0) -> ExtractedVideoMetadata:
    """Invoke ffprobe safely via argument list (never shell=True) with hard timeout."""
    if not file_path.is_file():
        raise FFprobeError("missing_source_file", f"Source file not found: {file_path.name}")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise FFprobeError("ffprobe_exec_failed", f"Failed to start ffprobe: {type(exc).__name__}", retryable=True) from exc

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise FFprobeError(
            "ffprobe_timeout",
            f"ffprobe exceeded timeout of {timeout_seconds}s.",
            retryable=True,
        ) from exc

    if proc.returncode != 0:
        err_preview = stderr_bytes.decode("utf-8", errors="replace").strip()[:300]
        raise FFprobeError(
            "ffprobe_nonzero_exit",
            f"ffprobe exited with code {proc.returncode}: {err_preview or 'corrupt or unreadable media'}",
            retryable=False,
        )

    return parse_ffprobe_output(
        stdout_bytes.decode("utf-8", errors="replace"),
        file_size_bytes=file_path.stat().st_size,
    )
