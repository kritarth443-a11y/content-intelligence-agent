from __future__ import annotations

from datetime import datetime
import uuid

from pydantic import BaseModel, Field

from app.domain.ingestion import (
    PipelineJobStatus,
    TranscriptStatus,
    VideoAssetKind,
    VideoStatus,
)


class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)


class ProjectResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    description: str
    video_count: int = 0
    latest_job_status: PipelineJobStatus | None = None
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    items: list[ProjectResponse]
    total: int


class UploadInitiateRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str | None = Field(default=None, max_length=120)
    file_size_bytes: int | None = Field(default=None, ge=1)


class UploadInitiateResponse(BaseModel):
    upload_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    extension: str
    content_type: str
    status: VideoStatus
    staging_key: str


class UploadStreamResponse(BaseModel):
    upload_id: uuid.UUID
    video_id: uuid.UUID
    file_size_bytes: int
    sha256: str
    status: VideoStatus


class UploadCompleteResponse(BaseModel):
    video_id: uuid.UUID
    job_id: uuid.UUID
    arq_job_id: str | None
    storage_key: str
    status: PipelineJobStatus


class VideoMetadataResponse(BaseModel):
    duration_ms: int | None
    width: int | None
    height: int | None
    fps: float | None
    aspect_ratio: str | None
    video_codec: str | None
    audio_codec: str | None
    bitrate_kbps: int | None
    has_audio: bool | None
    audio_channels: int | None
    audio_sample_rate: int | None


class VideoAssetResponse(BaseModel):
    id: uuid.UUID
    asset_kind: VideoAssetKind
    storage_key: str
    mime_type: str
    file_size_bytes: int
    sha256: str | None
    created_at: datetime


class VideoResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    original_filename: str
    content_type: str
    extension: str
    file_size_bytes: int
    sha256: str | None
    status: VideoStatus
    storage_key: str | None
    metadata: VideoMetadataResponse
    assets: list[VideoAssetResponse] = Field(default_factory=list)
    has_audio_asset: bool = False
    audio_asset_ready: bool = False
    missing_audio: bool = False
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class VideoAssetsSummaryResponse(BaseModel):
    video_id: uuid.UUID
    video_status: VideoStatus
    has_audio: bool | None
    missing_audio: bool
    audio_asset_ready: bool
    metadata: VideoMetadataResponse
    assets: list[VideoAssetResponse] = Field(default_factory=list)


class VideoListResponse(BaseModel):
    items: list[VideoResponse]
    total: int


class JobEventResponse(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    video_id: uuid.UUID
    status: PipelineJobStatus
    stage: str
    message: str
    detail_json: dict[str, object] | None = None
    created_at: datetime


class ProcessingJobResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    job_type: str
    arq_job_id: str | None
    status: PipelineJobStatus
    stage: str
    percent: int
    attempt: int
    max_attempts: int
    error_code: str | None
    error_detail: str | None
    retryable: bool = True
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    events: list[JobEventResponse] = Field(default_factory=list)


class JobRetryRequest(BaseModel):
    force: bool = False


class TranscribeRequest(BaseModel):
    language_hint: str | None = Field(default=None, min_length=2, max_length=16)
    vad_filter: bool = True


class TranscriptTriggerResponse(BaseModel):
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    job_id: uuid.UUID
    arq_job_id: str | None = None
    status: TranscriptStatus
    job_status: PipelineJobStatus
    already_active: bool = False


class TranscriptSegmentResponse(BaseModel):
    id: uuid.UUID
    segment_index: int
    start_ms: int
    end_ms: int
    text: str
    language: str | None = None
    avg_logprob: float | None = None
    confidence: float | None = None
    no_speech_prob: float | None = None
    speaker_label: str | None = None


class TranscriptDetailResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    audio_asset_id: uuid.UUID | None = None
    provider: str
    model_name: str
    language: str | None = None
    language_probability: float | None = None
    status: TranscriptStatus
    duration_ms: int | None = None
    segment_count: int = 0
    word_count: int = 0
    warnings: list[str] = Field(default_factory=list)
    limitation_note: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    active_job_id: uuid.UUID | None = None
    active_job_status: PipelineJobStatus | None = None
    created_at: datetime
    updated_at: datetime
    segments: list[TranscriptSegmentResponse] = Field(default_factory=list)
    total_segments: int = 0
    limit: int = 50
    offset: int = 0
