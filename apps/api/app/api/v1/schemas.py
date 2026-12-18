from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, Field

from app.domain.ingestion import (
    AnalysisStatus,
    PipelineJobStatus,
    ReviewDecisionStatus,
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


class AnalyzeContentRequest(BaseModel):
    force_rerun: bool = False


class ContentAnalysisTriggerResponse(BaseModel):
    analysis_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    job_id: uuid.UUID
    arq_job_id: str | None = None
    status: AnalysisStatus
    job_status: PipelineJobStatus
    already_active: bool = False


class AnalysisTimestampEvidenceResponse(BaseModel):
    start_ms: int
    end_ms: int
    segment_ids: list[str]
    verbatim_excerpt: str


class AnalysisTopicResponse(BaseModel):
    id: str
    title: str
    is_main_topic: bool = True
    subtopics: list[str] = Field(default_factory=list)
    is_topic_shift: bool = False
    is_repeated_theme: bool = False
    discussion_summary: str
    evidence: AnalysisTimestampEvidenceResponse


class AnalysisKeyMomentResponse(BaseModel):
    id: str
    category: str
    title: str
    why_it_matters: str
    evidence: AnalysisTimestampEvidenceResponse
    confidence: float


class AnalysisRepeatedSectionResponse(BaseModel):
    id: str
    repetition_type: str
    what_section_contains: str
    rationale: str
    related_segment_ids: list[str] = Field(default_factory=list)
    potential_context_loss: str
    confidence: float
    evidence: AnalysisTimestampEvidenceResponse
    human_review_required: bool = True


class AnalysisUnnecessarySectionResponse(BaseModel):
    id: str
    issue_type: str
    what_section_contains: str
    rationale: str
    potential_context_loss: str
    uncertainty_note: str
    confidence: float
    evidence: AnalysisTimestampEvidenceResponse
    human_review_required: bool = True


class AnalysisImportantTimestampResponse(BaseModel):
    label: str
    timestamp_ms: int
    segment_ids: list[str]
    reason: str


class FindingReviewEntryResponse(BaseModel):
    decision: ReviewDecisionStatus = ReviewDecisionStatus.PENDING
    note: str | None = None
    updated_at: str | None = None


class ContentAnalysisSummaryResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    status: AnalysisStatus
    provider: str
    model: str
    prompt_version: str
    schema_version: str
    overall_summary: str = ""
    overall_confidence: float | None = None
    uncertainty_notes: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    topics_count: int = 0
    key_moments_count: int = 0
    repeated_sections_count: int = 0
    unnecessary_sections_count: int = 0
    important_timestamps_count: int = 0
    is_complete: bool = False
    error_code: str | None = None
    error_message: str | None = None
    active_job_id: uuid.UUID | None = None
    active_job_status: PipelineJobStatus | None = None
    created_at: datetime
    updated_at: datetime


class ContentAnalysisDetailResponse(ContentAnalysisSummaryResponse):
    topics: list[AnalysisTopicResponse] = Field(default_factory=list)
    key_moments: list[AnalysisKeyMomentResponse] = Field(default_factory=list)
    repeated_sections: list[AnalysisRepeatedSectionResponse] = Field(default_factory=list)
    unnecessary_sections: list[AnalysisUnnecessarySectionResponse] = Field(default_factory=list)
    important_timestamps: list[AnalysisImportantTimestampResponse] = Field(default_factory=list)
    human_review_state: dict[str, FindingReviewEntryResponse] = Field(default_factory=dict)


class FindingReviewRequest(BaseModel):
    decision: ReviewDecisionStatus
    note: str | None = Field(default=None, max_length=500)


class FindingReviewResponse(BaseModel):
    analysis_id: uuid.UUID
    finding_id: str
    decision: ReviewDecisionStatus
    note: str | None = None
    updated_at: str


class LLMUsageRecordResponse(BaseModel):
    id: uuid.UUID
    stage: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal
    latency_ms: int
    status: str
    error_code: str | None = None
    created_at: datetime


class LLMUsageStageBreakdownResponse(BaseModel):
    stage: str
    call_count: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal


class LLMUsageSummaryResponse(BaseModel):
    video_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    call_count: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: Decimal = Decimal("0.00000000")
    by_stage: list[LLMUsageStageBreakdownResponse] = Field(default_factory=list)
    records: list[LLMUsageRecordResponse] = Field(default_factory=list)
