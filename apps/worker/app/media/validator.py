from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.media.errors import MediaErrorCode, MediaProcessingError
from app.media.ffprobe import ExtractedVideoMetadata

DEFAULT_MEDIA_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".mkv", ".webm"})


def resolve_confined_storage_path(
    storage_root: Path,
    storage_key: str,
    *,
    allowed_extensions: frozenset[str] = DEFAULT_MEDIA_EXTENSIONS,
) -> Path:
    """Resolve storage_key strictly inside storage_root, rejecting traversal and unsafe chars."""
    if (
        not storage_key
        or "\x00" in storage_key
        or "\\" in storage_key
        or storage_key.startswith("/")
        or ":" in storage_key
    ):
        raise MediaProcessingError(
            MediaErrorCode.INVALID_STORAGE_KEY,
            "Unsafe storage key rejected by media worker.",
            retryable=False,
            stage="validating_source",
        )

    posix = PurePosixPath(storage_key)
    if any(part in ("", ".", "..") for part in posix.parts):
        raise MediaProcessingError(
            MediaErrorCode.INVALID_STORAGE_KEY,
            "Traversal segment rejected in storage key.",
            retryable=False,
            stage="validating_source",
        )

    if posix.suffix.lower() not in allowed_extensions:
        raise MediaProcessingError(
            MediaErrorCode.INVALID_STORAGE_KEY,
            f"Disallowed media extension: {posix.suffix!r}",
            retryable=False,
            stage="validating_source",
        )

    root = storage_root.resolve()
    resolved = (root / posix.as_posix()).resolve()
    if not resolved.is_relative_to(root):
        raise MediaProcessingError(
            MediaErrorCode.INVALID_STORAGE_KEY,
            "Resolved storage path escapes storage root.",
            retryable=False,
            stage="validating_source",
        )
    return resolved


@dataclass(frozen=True, slots=True)
class MediaValidationPolicy:
    """Configurable guardrails enforced against FFprobe-extracted stream metadata."""

    min_duration_ms: int = 100
    max_duration_seconds: int = 7200
    require_audio_stream: bool = False
    allowed_video_codecs: frozenset[str] | None = None


@dataclass(frozen=True, slots=True)
class StreamValidationResult:
    """Outcome of semantic metadata & container stream checks."""

    valid: bool
    warnings: tuple[str, ...]
    metadata: ExtractedVideoMetadata


def validate_extracted_metadata(
    metadata: ExtractedVideoMetadata,
    policy: MediaValidationPolicy | None = None,
) -> StreamValidationResult:
    """Validate FFprobe metadata bounds without mutating source files."""
    rules = policy or MediaValidationPolicy()
    warnings: list[str] = []

    if metadata.duration_ms < rules.min_duration_ms:
        raise MediaProcessingError(
            MediaErrorCode.INVALID_DURATION,
            f"Video duration {metadata.duration_ms}ms is below minimum {rules.min_duration_ms}ms.",
            retryable=False,
            stage="probing_metadata",
        )

    max_duration_ms = rules.max_duration_seconds * 1000
    if metadata.duration_ms > max_duration_ms:
        raise MediaProcessingError(
            MediaErrorCode.DURATION_EXCEEDED,
            f"Video duration {metadata.duration_ms / 1000:.1f}s exceeds limit of {rules.max_duration_seconds}s.",
            retryable=False,
            stage="probing_metadata",
        )

    if metadata.width <= 0 or metadata.height <= 0:
        raise MediaProcessingError(
            MediaErrorCode.INVALID_DIMENSIONS,
            "Video width and height must be positive.",
            retryable=False,
            stage="probing_metadata",
        )

    codec_normalized = metadata.video_codec.strip().lower()
    if rules.allowed_video_codecs is not None and codec_normalized not in rules.allowed_video_codecs:
        raise MediaProcessingError(
            MediaErrorCode.UNSUPPORTED_CODEC,
            f"Unsupported video codec {metadata.video_codec!r}.",
            retryable=False,
            stage="probing_metadata",
        )

    if not metadata.has_audio:
        if rules.require_audio_stream:
            raise MediaProcessingError(
                MediaErrorCode.MISSING_AUDIO_STREAM,
                "Media file contains no audio stream.",
                retryable=False,
                stage="probing_metadata",
            )
        warnings.append("no_audio_stream")

    return StreamValidationResult(
        valid=True,
        warnings=tuple(warnings),
        metadata=metadata,
    )
