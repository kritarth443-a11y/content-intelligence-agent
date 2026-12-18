from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import uuid

from app.media.errors import MediaErrorCode, MediaProcessingError
from app.media.ffprobe import ExtractedVideoMetadata
from app.media.runner import run_media_command, truncate_stderr


@dataclass(frozen=True, slots=True)
class AudioExtractionConfig:
    """FFmpeg audio normalization configuration targeting Phase 5 speech-to-text."""

    sample_rate_hz: int = 16000
    channels: int = 1
    codec: str = "pcm_s16le"
    timeout_seconds: float = 120.0


@dataclass(frozen=True, slots=True)
class AudioExtractionResult:
    """Metadata describing the extracted normalized WAV audio asset."""

    produced: bool
    local_path: Path | None
    storage_key: str | None
    mime_type: str
    file_size_bytes: int
    sha256: str | None
    duration_ms: int | None
    sample_rate_hz: int | None
    channels: int | None
    reason: str | None = None


def generate_audio_storage_key(project_id: uuid.UUID | str, video_id: uuid.UUID | str) -> str:
    """Return canonical UUID-keyed storage path for normalized extracted audio."""
    return f"videos/{project_id}/{video_id}/audio.wav"


def build_audio_extract_command(
    source_path: Path,
    output_path: Path,
    config: AudioExtractionConfig | None = None,
) -> list[str]:
    """Construct an argument-list FFmpeg invocation for mono 16 kHz PCM WAV extraction."""
    cfg = config or AudioExtractionConfig()
    return [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        str(cfg.channels),
        "-ar",
        str(cfg.sample_rate_hz),
        "-c:a",
        cfg.codec,
        str(output_path),
    ]


def compute_file_sha256(file_path: Path, chunk_size: int = 65536) -> str:
    """Stream-compute hex SHA256 digest without loading entire media into RAM."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


async def extract_audio_track(
    source_path: Path,
    output_path: Path,
    metadata: ExtractedVideoMetadata,
    *,
    config: AudioExtractionConfig | None = None,
    target_storage_key: str | None = None,
) -> AudioExtractionResult:
    """Extract normalized mono 16 kHz WAV audio when the source video contains an audio stream."""
    if not metadata.has_audio:
        return AudioExtractionResult(
            produced=False,
            local_path=None,
            storage_key=None,
            mime_type="audio/wav",
            file_size_bytes=0,
            sha256=None,
            duration_ms=None,
            sample_rate_hz=None,
            channels=None,
            reason="no_audio_stream",
        )

    if not source_path.is_file():
        raise MediaProcessingError(
            MediaErrorCode.MISSING_SOURCE_FILE,
            f"Staged source file missing before audio extraction: {source_path.name}",
            retryable=False,
            stage="extracting_audio",
        )

    cfg = config or AudioExtractionConfig()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    argv = build_audio_extract_command(source_path, output_path, cfg)

    result = await run_media_command(
        argv,
        timeout_seconds=cfg.timeout_seconds,
        exec_error_code=MediaErrorCode.FFMPEG_EXEC_FAILED,
        timeout_error_code=MediaErrorCode.FFMPEG_TIMEOUT,
        stage="extracting_audio",
    )

    if result.returncode != 0:
        err_preview = truncate_stderr(result.stderr) or "ffmpeg failed during audio extraction"
        raise MediaProcessingError(
            MediaErrorCode.FFMPEG_NONZERO_EXIT,
            f"ffmpeg exited with code {result.returncode}: {err_preview}",
            retryable=False,
            stage="extracting_audio",
        )

    if not output_path.is_file():
        raise MediaProcessingError(
            MediaErrorCode.EMPTY_OUTPUT_ARTIFACT,
            "ffmpeg finished without producing audio WAV output.",
            retryable=False,
            stage="extracting_audio",
        )

    size_bytes = output_path.stat().st_size
    if size_bytes <= 0:
        raise MediaProcessingError(
            MediaErrorCode.EMPTY_OUTPUT_ARTIFACT,
            "ffmpeg produced an empty (0-byte) audio WAV artifact.",
            retryable=False,
            stage="extracting_audio",
        )

    sha256_hex = compute_file_sha256(output_path)
    return AudioExtractionResult(
        produced=True,
        local_path=output_path,
        storage_key=target_storage_key,
        mime_type="audio/wav",
        file_size_bytes=size_bytes,
        sha256=sha256_hex,
        duration_ms=metadata.duration_ms,
        sample_rate_hz=cfg.sample_rate_hz,
        channels=cfg.channels,
        reason=None,
    )
