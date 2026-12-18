"""Worker media processing engine, FFmpeg/FFprobe safety wrappers, and visual hooks."""

from app.media.audio import (
    AudioExtractionConfig,
    AudioExtractionResult,
    build_audio_extract_command,
    compute_file_sha256,
    extract_audio_track,
    generate_audio_storage_key,
)
from app.media.errors import MediaErrorCode, MediaProcessingError
from app.media.ffprobe import (
    ExtractedVideoMetadata,
    FFprobeError,
    compute_aspect_ratio,
    parse_ffprobe_output,
    parse_fps,
    run_ffprobe,
)
from app.media.pipeline import (
    PIPELINE_STAGES,
    MediaPipelineOrchestrator,
    MediaPipelineRequest,
    MediaPipelineResult,
    MediaPipelineStageEvent,
    publish_file_atomically,
)
from app.media.runner import (
    CommandResult,
    ensure_sufficient_disk_space,
    run_media_command,
    truncate_stderr,
)
from app.media.validator import (
    DEFAULT_MEDIA_EXTENSIONS,
    MediaValidationPolicy,
    StreamValidationResult,
    resolve_confined_storage_path,
    validate_extracted_metadata,
)
from app.media.visual_hooks import (
    BoundingBox,
    MediaContext,
    NoOpVisualContextExtractor,
    TranscriptSegmentStub,
    VisualContextExtractor,
    VisualSegment,
)
from app.media.workspace import TempMediaWorkspace, sweep_stale_workspaces

__all__ = [
    "AudioExtractionConfig",
    "AudioExtractionResult",
    "BoundingBox",
    "CommandResult",
    "DEFAULT_MEDIA_EXTENSIONS",
    "ExtractedVideoMetadata",
    "FFprobeError",
    "MediaContext",
    "MediaErrorCode",
    "MediaPipelineOrchestrator",
    "MediaPipelineRequest",
    "MediaPipelineResult",
    "MediaPipelineStageEvent",
    "MediaProcessingError",
    "MediaValidationPolicy",
    "NoOpVisualContextExtractor",
    "PIPELINE_STAGES",
    "StreamValidationResult",
    "TempMediaWorkspace",
    "TranscriptSegmentStub",
    "VisualContextExtractor",
    "VisualSegment",
    "build_audio_extract_command",
    "compute_aspect_ratio",
    "compute_file_sha256",
    "ensure_sufficient_disk_space",
    "extract_audio_track",
    "generate_audio_storage_key",
    "parse_ffprobe_output",
    "parse_fps",
    "publish_file_atomically",
    "resolve_confined_storage_path",
    "run_ffprobe",
    "run_media_command",
    "sweep_stale_workspaces",
    "truncate_stderr",
    "validate_extracted_metadata",
]
