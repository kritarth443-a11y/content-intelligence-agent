from __future__ import annotations

from pathlib import PurePosixPath

from app.domain.ingestion import PipelineJobStatus

ALLOWED_VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".mkv", ".webm"})
ALLOWED_VIDEO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "video/mp4",
        "video/quicktime",
        "video/x-matroska",
        "video/webm",
    }
)

_EXTENSION_TO_DEFAULT_MIME: dict[str, str] = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}

_ALLOWED_JOB_TRANSITIONS: dict[PipelineJobStatus, frozenset[PipelineJobStatus]] = {
    PipelineJobStatus.UPLOADED: frozenset(
        {PipelineJobStatus.QUEUED, PipelineJobStatus.CANCELLED, PipelineJobStatus.FAILED}
    ),
    PipelineJobStatus.QUEUED: frozenset(
        {PipelineJobStatus.PROCESSING, PipelineJobStatus.CANCELLED, PipelineJobStatus.FAILED}
    ),
    PipelineJobStatus.PROCESSING: frozenset(
        {
            PipelineJobStatus.COMPLETED,
            PipelineJobStatus.RETRYING,
            PipelineJobStatus.FAILED,
            PipelineJobStatus.CANCELLED,
        }
    ),
    PipelineJobStatus.RETRYING: frozenset(
        {PipelineJobStatus.PROCESSING, PipelineJobStatus.FAILED, PipelineJobStatus.CANCELLED}
    ),
    PipelineJobStatus.FAILED: frozenset({PipelineJobStatus.QUEUED}),
    PipelineJobStatus.CANCELLED: frozenset({PipelineJobStatus.QUEUED}),
    PipelineJobStatus.COMPLETED: frozenset(),
}


class UploadValidationError(ValueError):
    """Raised when an upload fails extension, MIME, size, or magic-byte validation."""

    def __init__(self, code: str, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def extract_safe_extension(filename: str) -> str:
    clean_name = PurePosixPath(filename.replace("\\", "/")).name
    suffix = PurePosixPath(clean_name).suffix.lower()
    if suffix not in ALLOWED_VIDEO_EXTENSIONS:
        raise UploadValidationError(
            code="unsupported_file_extension",
            message=f"Unsupported file extension {suffix or 'none'}. Allowed: {sorted(ALLOWED_VIDEO_EXTENSIONS)}.",
            status_code=422,
        )
    return suffix


def validate_declared_upload(
    filename: str,
    content_type: str | None,
    declared_size_bytes: int | None,
    max_upload_bytes: int,
) -> tuple[str, str]:
    """Validate filename extension, optional MIME type, and declared size bounds."""
    ext = extract_safe_extension(filename)
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime and normalized_mime != "application/octet-stream":
        if normalized_mime not in ALLOWED_VIDEO_MIME_TYPES:
            raise UploadValidationError(
                code="unsupported_mime_type",
                message=f"Unsupported MIME type {normalized_mime!r}.",
                status_code=422,
            )
    resolved_mime = (
        normalized_mime
        if normalized_mime in ALLOWED_VIDEO_MIME_TYPES
        else _EXTENSION_TO_DEFAULT_MIME[ext]
    )

    if declared_size_bytes is not None:
        if declared_size_bytes <= 0:
            raise UploadValidationError(
                code="empty_upload",
                message="Upload file size must be greater than 0 bytes.",
                status_code=422,
            )
        if declared_size_bytes > max_upload_bytes:
            raise UploadValidationError(
                code="upload_too_large",
                message=f"File exceeds maximum upload size of {max_upload_bytes} bytes.",
                status_code=413,
            )

    return ext, resolved_mime


def validate_video_magic_bytes(header: bytes, extension: str) -> None:
    """Inspect leading header bytes to reject disguised or non-media files."""
    ext = extension.lower()
    if ext in {".mp4", ".mov"}:
        # ISO Base Media File Format: 4-byte box size followed by 'ftyp'
        if len(header) < 12 or header[4:8] != b"ftyp":
            raise UploadValidationError(
                code="invalid_magic_bytes",
                message="File header does not match a valid MP4/QuickTime container signature.",
                status_code=422,
            )
        return

    if ext in {".mkv", ".webm"}:
        # EBML header magic bytes
        if len(header) < 4 or not header.startswith(b"\x1a\x45\xdf\xa3"):
            raise UploadValidationError(
                code="invalid_magic_bytes",
                message="File header does not match a valid Matroska/WebM EBML container signature.",
                status_code=422,
            )
        return

    raise UploadValidationError(
        code="unsupported_file_extension",
        message=f"Unsupported extension for magic-byte check: {extension!r}",
        status_code=422,
    )


PERMANENT_MEDIA_ERROR_CODES: frozenset[str] = frozenset(
    {
        "invalid_storage_key",
        "missing_source_file",
        "corrupt_media",
        "missing_video_stream",
        "missing_audio_stream",
        "invalid_duration",
        "invalid_dimensions",
        "unsupported_codec",
        "duration_exceeded",
        "ffprobe_empty_output",
        "ffprobe_invalid_json",
        "ffprobe_missing_sections",
        "ffprobe_nonzero_exit",
        "ffmpeg_nonzero_exit",
        "empty_output_artifact",
        "duplicate_video",
    }
)


def is_retryable_job_error(error_code: str | None) -> bool:
    """Return False when a job failed due to a permanent validation/media defect."""
    if not error_code:
        return True
    return error_code.strip().lower() not in PERMANENT_MEDIA_ERROR_CODES


def validate_job_transition(current: PipelineJobStatus, target: PipelineJobStatus) -> None:
    allowed = _ALLOWED_JOB_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ValueError(f"Illegal job transition from {current.value} to {target.value}.")
