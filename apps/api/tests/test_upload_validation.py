from __future__ import annotations

import pytest

from app.domain.ingestion import PipelineJobStatus
from app.domain.validation import (
    UploadValidationError,
    validate_declared_upload,
    validate_job_transition,
    validate_video_magic_bytes,
)


def test_validate_declared_upload_accepts_supported_video() -> None:
    ext, mime = validate_declared_upload(
        filename="../../my-recording.MP4",
        content_type="video/mp4",
        declared_size_bytes=1024,
        max_upload_bytes=10_000,
    )
    assert ext == ".mp4"
    assert mime == "video/mp4"


def test_validate_declared_upload_rejects_bad_extension() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_declared_upload("payload.exe", "application/octet-stream", 512, 10_000)
    assert exc_info.value.code == "unsupported_file_extension"
    assert exc_info.value.status_code == 422


def test_validate_declared_upload_rejects_spoofed_mime() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_declared_upload("clip.mp4", "text/plain", 512, 10_000)
    assert exc_info.value.code == "unsupported_mime_type"
    assert exc_info.value.status_code == 422


def test_validate_declared_upload_rejects_oversize_and_zero_bytes() -> None:
    with pytest.raises(UploadValidationError) as oversize:
        validate_declared_upload("clip.mov", "video/quicktime", 20_000, 10_000)
    assert oversize.value.code == "upload_too_large"
    assert oversize.value.status_code == 413

    with pytest.raises(UploadValidationError) as empty:
        validate_declared_upload("clip.mov", "video/quicktime", 0, 10_000)
    assert empty.value.code == "empty_upload"
    assert empty.value.status_code == 422


def test_validate_video_magic_bytes_accepts_mp4_and_webm() -> None:
    validate_video_magic_bytes(b"\x00\x00\x00\x18ftypisom", ".mp4")
    validate_video_magic_bytes(b"\x1a\x45\xdf\xa3\x9f\x42", ".webm")


def test_validate_video_magic_bytes_rejects_spoofed_text_file() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_video_magic_bytes(b"#!/bin/sh\nrm -rf /", ".mp4")
    assert exc_info.value.code == "invalid_magic_bytes"

    with pytest.raises(UploadValidationError) as webm_bad:
        validate_video_magic_bytes(b"NOT_EBML_HEADER", ".webm")
    assert webm_bad.value.code == "invalid_magic_bytes"


def test_job_transition_guards() -> None:
    validate_job_transition(PipelineJobStatus.QUEUED, PipelineJobStatus.PROCESSING)
    validate_job_transition(PipelineJobStatus.PROCESSING, PipelineJobStatus.COMPLETED)
    validate_job_transition(PipelineJobStatus.FAILED, PipelineJobStatus.QUEUED)

    with pytest.raises(ValueError):
        validate_job_transition(PipelineJobStatus.COMPLETED, PipelineJobStatus.PROCESSING)
    with pytest.raises(ValueError):
        validate_job_transition(PipelineJobStatus.QUEUED, PipelineJobStatus.COMPLETED)
