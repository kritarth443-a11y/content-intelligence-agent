from __future__ import annotations


class MediaErrorCode:
    """Canonical error codes emitted by the worker media processing engine."""

    INVALID_STORAGE_KEY = "invalid_storage_key"
    MISSING_SOURCE_FILE = "missing_source_file"
    CORRUPT_MEDIA = "corrupt_media"
    MISSING_VIDEO_STREAM = "missing_video_stream"
    MISSING_AUDIO_STREAM = "missing_audio_stream"
    INVALID_DURATION = "invalid_duration"
    INVALID_DIMENSIONS = "invalid_dimensions"
    UNSUPPORTED_CODEC = "unsupported_codec"
    DURATION_EXCEEDED = "duration_exceeded"
    INSUFFICIENT_DISK_SPACE = "insufficient_disk_space"
    FFPROBE_EXEC_FAILED = "ffprobe_exec_failed"
    FFPROBE_TIMEOUT = "ffprobe_timeout"
    FFPROBE_NONZERO_EXIT = "ffprobe_nonzero_exit"
    FFMPEG_EXEC_FAILED = "ffmpeg_exec_failed"
    FFMPEG_TIMEOUT = "ffmpeg_timeout"
    FFMPEG_NONZERO_EXIT = "ffmpeg_nonzero_exit"
    EMPTY_OUTPUT_ARTIFACT = "empty_output_artifact"
    STORAGE_WRITE_FAILED = "storage_write_failed"
    VISUAL_EXTRACTION_FAILED = "visual_extraction_failed"
    CANCELLED = "cancelled"


class MediaProcessingError(Exception):
    """Typed failure raised across validation, FFprobe, FFmpeg, and storage stages."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        stage: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.stage = stage
