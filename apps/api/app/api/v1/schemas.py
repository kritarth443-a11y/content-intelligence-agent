from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, Field, field_validator, model_validator

from app.domain.ingestion import (
    AnalysisStatus,
    ClipReviewStatus,
    ClipRunStatus,
    ClipSourceType,
    PipelineJobStatus,
    PublishingApprovalStatus,
    PublishingChangeType,
    PublishingPlatform,
    PublishingStatus,
    PublishingTone,
    PublishingVideoPurpose,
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


class DiscoverClipsRequest(BaseModel):
    analysis_id: uuid.UUID | None = None
    target_min_duration_ms: int = Field(default=20_000, ge=5_000, le=180_000)
    target_max_duration_ms: int = Field(default=60_000, ge=5_000, le=180_000)
    max_candidates: int = Field(default=12, ge=1, le=50)

    @model_validator(mode="after")
    def _validate_duration_range(self) -> DiscoverClipsRequest:
        if self.target_max_duration_ms < self.target_min_duration_ms:
            raise ValueError("target_max_duration_ms must be >= target_min_duration_ms")
        return self


class ClipRunTriggerResponse(BaseModel):
    clip_run_id: uuid.UUID
    transcript_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    video_id: uuid.UUID
    project_id: uuid.UUID
    job_id: uuid.UUID
    arq_job_id: str | None = None
    status: ClipRunStatus
    job_status: PipelineJobStatus
    already_active: bool = False


class ClipRunSummaryResponse(BaseModel):
    clip_run_id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    status: ClipRunStatus
    provider: str
    model: str
    prompt_version: str
    schema_version: str
    source_mode: str
    target_min_duration_ms: int
    target_max_duration_ms: int
    max_candidates: int
    input_fingerprint: str | None = None
    candidate_count: int = 0
    suppressed_count: int = 0
    rubric_weights: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    job_id: uuid.UUID | None = None
    job_status: PipelineJobStatus | None = None
    job_stage: str | None = None
    job_percent: int | None = None
    created_at: datetime
    updated_at: datetime


class ClipStructureMarkersResponse(BaseModel):
    opening_start_ms: int = Field(ge=0)
    opening_end_ms: int = Field(gt=0)
    context_start_ms: int = Field(ge=0)
    context_end_ms: int = Field(gt=0)
    main_point_start_ms: int = Field(ge=0)
    main_point_end_ms: int = Field(gt=0)
    ending_start_ms: int = Field(ge=0)
    ending_end_ms: int = Field(gt=0)


class ClipRubricSignalsResponse(BaseModel):
    hook_strength: float = Field(ge=0.0, le=100.0)
    context_completeness: float = Field(ge=0.0, le=100.0)
    standalone_value: float = Field(ge=0.0, le=100.0)
    information_density: float = Field(ge=0.0, le=100.0)
    storytelling_quality: float = Field(ge=0.0, le=100.0)
    opening_and_ending_quality: float = Field(ge=0.0, le=100.0)
    duration_suitability: float = Field(ge=0.0, le=100.0)
    score_reasoning: dict[str, str] = Field(default_factory=dict)


class ClipCandidateResponse(BaseModel):
    id: uuid.UUID
    clip_run_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    rank_order: int
    candidate_index: int
    source_type: ClipSourceType
    start_ms: int
    end_ms: int
    original_start_ms: int
    original_end_ms: int
    duration_ms: int
    title_hint: str
    opening_hook_excerpt: str
    transcript_excerpt: str
    segment_ids: list[str] = Field(default_factory=list)
    structure_markers: ClipStructureMarkersResponse
    signals: ClipRubricSignalsResponse
    overall_score: float = Field(ge=0.0, le=100.0)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    boundary_warnings: list[str] = Field(default_factory=list)
    overlap_warnings: list[str] = Field(default_factory=list)
    is_suppressed: bool = False
    suppressed_by_candidate_id: uuid.UUID | None = None
    suppression_reason: str | None = None
    review_status: ClipReviewStatus
    reviewed_at: datetime | None = None
    boundary_adjusted: bool = False
    created_at: datetime
    updated_at: datetime


class ClipCandidateListResponse(BaseModel):
    run: ClipRunSummaryResponse
    total_active: int
    total_suppressed: int
    items: list[ClipCandidateResponse] = Field(default_factory=list)


class UpdateClipBoundariesRequest(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    snap_to_segments: bool = False

    @model_validator(mode="after")
    def _validate_bounds(self) -> UpdateClipBoundariesRequest:
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be strictly greater than start_ms")
        return self


class ReviewClipRequest(BaseModel):
    decision: ClipReviewStatus


class ClipRunUsageSummaryResponse(BaseModel):
    video_id: uuid.UUID
    clip_run_id: uuid.UUID | None = None
    call_count: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: Decimal = Decimal("0.00000000")
    by_stage: list[LLMUsageStageBreakdownResponse] = Field(default_factory=list)
    records: list[LLMUsageRecordResponse] = Field(default_factory=list)


PublishingSectionKey = Literal[
    "hooks",
    "titles",
    "captions",
    "description",
    "hashtags",
    "ctas",
]


class HookOptionSchema(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    style: Literal[
        "question",
        "contrarian",
        "curiosity_gap",
        "bold_claim",
        "direct_value",
        "story_open",
    ]
    text: str = Field(min_length=3, max_length=280)
    grounded_segment_ids: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=3, max_length=400)


class TitleOptionSchema(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    platform: PublishingPlatform
    audience_focus: str = Field(min_length=2, max_length=140)
    text: str = Field(min_length=3, max_length=360)
    char_count: int = Field(default=0, ge=0)
    platform_limit_status: Literal["within_limit", "near_limit", "over_limit"] = "within_limit"
    grounded_segment_ids: list[str] = Field(default_factory=list)


class CaptionItemSchema(BaseModel):
    text: str = Field(min_length=3, max_length=5500)
    char_count: int = Field(default=0, ge=0)
    grounded_segment_ids: list[str] = Field(default_factory=list)


class PlatformCaptionItemSchema(BaseModel):
    platform: PublishingPlatform
    text: str = Field(min_length=3, max_length=5500)
    char_count: int = Field(default=0, ge=0)
    platform_limit_status: Literal["within_limit", "near_limit", "over_limit"] = "within_limit"
    grounded_segment_ids: list[str] = Field(default_factory=list)


class CaptionSetSchema(BaseModel):
    short: CaptionItemSchema
    long: CaptionItemSchema
    informative: CaptionItemSchema
    conversational: CaptionItemSchema
    platform_specific: dict[str, PlatformCaptionItemSchema] = Field(default_factory=dict)


class DescriptionDraftSchema(BaseModel):
    text: str = Field(min_length=5, max_length=6000)
    summary_bullets: list[str] = Field(default_factory=list)
    grounded_segment_ids: list[str] = Field(default_factory=list)
    unsupported_claim_flags: list[str] = Field(default_factory=list)


class HashtagItemSchema(BaseModel):
    tag: str = Field(min_length=2, max_length=64)
    category: Literal["topic", "niche", "format", "broad"] = "topic"
    relevance_reason: str = Field(min_length=2, max_length=240)


class RejectedHashtagItemSchema(BaseModel):
    tag: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=2, max_length=240)


class HashtagSetSchema(BaseModel):
    tags: list[HashtagItemSchema] = Field(default_factory=list)
    platform_sets: dict[str, list[str]] = Field(default_factory=dict)
    rejected_tags: list[RejectedHashtagItemSchema] = Field(default_factory=list)


class CTAOptionSchema(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    cta_type: Literal[
        "discussion_question",
        "save_reference",
        "watch_full_video",
        "follow_series",
        "share_with_peer",
        "apply_step",
        "comment_takeaway",
    ]
    text: str = Field(min_length=3, max_length=320)
    fits_purpose_reason: str = Field(min_length=3, max_length=320)


class GeneratePublishingRequest(BaseModel):
    video_purpose: PublishingVideoPurpose = PublishingVideoPurpose.EDUCATIONAL
    target_platforms: list[PublishingPlatform] = Field(
        default_factory=lambda: [
            PublishingPlatform.YOUTUBE_SHORTS,
            PublishingPlatform.INSTAGRAM_REELS,
            PublishingPlatform.LINKEDIN,
        ],
        min_length=1,
        max_length=6,
    )
    tone: PublishingTone = PublishingTone.INFORMATIVE
    audience: str | None = Field(default=None, max_length=200)
    instruction_note: str | None = Field(default=None, max_length=240)
    use_heuristic_fallback: bool = False


class RegeneratePublishingRequest(BaseModel):
    section: Literal[
        "all",
        "hooks",
        "titles",
        "captions",
        "description",
        "hashtags",
        "ctas",
    ] = "all"
    instruction_note: str | None = Field(default=None, max_length=240)
    overwrite_user_edits: bool = False
    video_purpose: PublishingVideoPurpose | None = None
    target_platforms: list[PublishingPlatform] | None = Field(
        default=None, min_length=1, max_length=6
    )
    tone: PublishingTone | None = None
    audience: str | None = Field(default=None, max_length=200)
    use_heuristic_fallback: bool = False


class UpdatePublishingDraftRequest(BaseModel):
    hooks: list[HookOptionSchema] | None = None
    titles: list[TitleOptionSchema] | None = None
    captions: CaptionSetSchema | None = None
    description: DescriptionDraftSchema | None = None
    hashtags: HashtagSetSchema | None = None
    ctas: list[CTAOptionSchema] | None = None
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _require_at_least_one_section(self) -> UpdatePublishingDraftRequest:
        if all(
            getattr(self, field) is None
            for field in ("hooks", "titles", "captions", "description", "hashtags", "ctas")
        ):
            raise ValueError("At least one publishing section must be provided when saving draft.")
        return self


class ApprovePublishingRequest(BaseModel):
    approval_status: PublishingApprovalStatus
    note: str | None = Field(default=None, max_length=300)
    acknowledge_warnings: bool = False


class RevertPublishingRequest(BaseModel):
    target: Literal["ai_baseline", "revision"] = "ai_baseline"
    revision_id: uuid.UUID | None = None
    section: PublishingSectionKey | None = None
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _validate_target(self) -> RevertPublishingRequest:
        if self.target == "revision" and self.revision_id is None:
            raise ValueError("revision_id is required when target='revision'")
        return self


class PublishingPackageTriggerResponse(BaseModel):
    publishing_package_id: uuid.UUID
    clip_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    job_id: uuid.UUID
    status: PublishingStatus
    mode: Literal["full", "section"] = "full"
    section_key: PublishingSectionKey | None = None
    already_queued: bool = False


class PublishingPackageResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    clip_id: uuid.UUID
    clip_title: str = ""
    analysis_id: uuid.UUID | None = None
    status: PublishingStatus
    approval_status: PublishingApprovalStatus
    approved_at: datetime | None = None
    warnings_acknowledged: bool = False
    video_purpose: PublishingVideoPurpose
    target_platforms: list[str] = Field(default_factory=list)
    tone: PublishingTone
    audience: str | None = None
    provider: str
    model: str
    prompt_version: str
    schema_version: str
    revision_number: int = 1
    hooks: list[HookOptionSchema] = Field(default_factory=list)
    titles: list[TitleOptionSchema] = Field(default_factory=list)
    captions: CaptionSetSchema | None = None
    description: DescriptionDraftSchema | None = None
    hashtags: HashtagSetSchema | None = None
    ctas: list[CTAOptionSchema] = Field(default_factory=list)
    user_edited_sections: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    unsupported_claim_flags: list[str] = Field(default_factory=list)
    is_edited: bool = False
    ai_baseline_available: bool = False
    error_code: str | None = None
    error_message: str | None = None
    job_id: uuid.UUID | None = None
    job_status: PipelineJobStatus | None = None
    job_stage: str | None = None
    job_percent: int | None = None
    created_at: datetime
    updated_at: datetime


class PublishingPackageListResponse(BaseModel):
    project_id: uuid.UUID
    total: int = 0
    approved_count: int = 0
    items: list[PublishingPackageResponse] = Field(default_factory=list)


class PublishingRevisionResponse(BaseModel):
    id: uuid.UUID
    publishing_package_id: uuid.UUID
    revision_number: int
    change_type: PublishingChangeType
    changed_sections: list[str] = Field(default_factory=list)
    snapshot: dict[str, object] = Field(default_factory=dict)
    note: str | None = None
    created_at: datetime


class PublishingRevisionListResponse(BaseModel):
    publishing_package_id: uuid.UUID
    clip_id: uuid.UUID
    total: int = 0
    items: list[PublishingRevisionResponse] = Field(default_factory=list)


class PublishingUsageSummaryResponse(BaseModel):
    project_id: uuid.UUID
    clip_id: uuid.UUID | None = None
    publishing_package_id: uuid.UUID | None = None
    call_count: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: Decimal = Decimal("0.00000000")
    by_stage: list[LLMUsageStageBreakdownResponse] = Field(default_factory=list)
    records: list[LLMUsageRecordResponse] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 9: Video Editing, Templates, Subtitles, Branding & Export Schemas
# ---------------------------------------------------------------------------

from app.domain.editing_rules import validate_font_family, validate_hex_color  # noqa: E402
from app.domain.ingestion import (  # noqa: E402
    BrandAssetType,
    ExportAspectRatio,
    ExportBackgroundStyle,
    ExportJobStatus,
    ExportLogoPlacement,
    ExportOutputFormat,
    ExportQualityPreset,
    ExportResolution,
)


class BrandAssetResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None = None
    asset_type: BrandAssetType
    name: str
    mime_type: str
    file_size_bytes: int
    sha256: str
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    has_audio: bool | None = None
    created_at: datetime
    updated_at: datetime


class BrandAssetListResponse(BaseModel):
    total: int = 0
    items: list[BrandAssetResponse] = Field(default_factory=list)


class CaptionStyleSchema(BaseModel):
    font_family: str = Field(default="DejaVu Sans")
    font_size: int = Field(default=52, ge=16, le=120)
    bold: bool = True
    uppercase: bool = False
    primary_color: str = Field(default="#FFFFFF")
    outline_color: str = Field(default="#000000")
    back_color: str = Field(default="#09090B")
    outline_width: int = Field(default=3, ge=0, le=10)
    shadow: int = Field(default=1, ge=0, le=6)
    alignment: Literal["bottom", "middle", "top"] = "bottom"
    margin_v: int = Field(default=160, ge=10, le=600)
    max_chars_per_line: int = Field(default=26, ge=12, le=80)
    max_lines: int = Field(default=2, ge=1, le=4)

    @field_validator("font_family")
    @classmethod
    def _validate_font(cls, value: str) -> str:
        return validate_font_family(value)

    @field_validator("primary_color", "outline_color", "back_color")
    @classmethod
    def _validate_hex(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "color")
        return validate_hex_color(value, field_name=field_name)


class ExportTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    aspect_ratio: ExportAspectRatio = ExportAspectRatio.VERTICAL_9_16
    background_style: ExportBackgroundStyle = ExportBackgroundStyle.CROP_FILL
    background_color: str = Field(default="#09090B")
    caption_style: CaptionStyleSchema = Field(default_factory=CaptionStyleSchema)
    logo_asset_id: uuid.UUID | None = None
    logo_placement: ExportLogoPlacement = ExportLogoPlacement.NONE
    logo_opacity: float = Field(default=0.85, ge=0.1, le=1.0)
    logo_scale_pct: int = Field(default=14, ge=5, le=35)
    logo_margin_px: int = Field(default=24, ge=0, le=200)
    intro_asset_id: uuid.UUID | None = None
    outro_asset_id: uuid.UUID | None = None
    audio_normalize: bool = True
    audio_fade_ms: int = Field(default=150, ge=0, le=5000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Template name must not be blank.")
        return cleaned

    @field_validator("background_color")
    @classmethod
    def _validate_bg(cls, value: str) -> str:
        return validate_hex_color(value, field_name="background_color")


class ExportTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    aspect_ratio: ExportAspectRatio | None = None
    background_style: ExportBackgroundStyle | None = None
    background_color: str | None = None
    caption_style: CaptionStyleSchema | None = None
    logo_asset_id: uuid.UUID | None = None
    logo_placement: ExportLogoPlacement | None = None
    logo_opacity: float | None = Field(default=None, ge=0.1, le=1.0)
    logo_scale_pct: int | None = Field(default=None, ge=5, le=35)
    logo_margin_px: int | None = Field(default=None, ge=0, le=200)
    intro_asset_id: uuid.UUID | None = None
    outro_asset_id: uuid.UUID | None = None
    audio_normalize: bool | None = None
    audio_fade_ms: int | None = Field(default=None, ge=0, le=5000)

    @field_validator("background_color")
    @classmethod
    def _validate_bg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_hex_color(value, field_name="background_color")


class ExportTemplateResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    is_system: bool
    name: str
    description: str
    aspect_ratio: ExportAspectRatio
    background_style: ExportBackgroundStyle
    background_color: str
    caption_style: CaptionStyleSchema
    logo_asset_id: uuid.UUID | None = None
    logo_placement: ExportLogoPlacement
    logo_opacity: float
    logo_scale_pct: int
    logo_margin_px: int
    intro_asset_id: uuid.UUID | None = None
    outro_asset_id: uuid.UUID | None = None
    audio_normalize: bool
    audio_fade_ms: int
    created_at: datetime
    updated_at: datetime


class ExportTemplateListResponse(BaseModel):
    total: int = 0
    items: list[ExportTemplateResponse] = Field(default_factory=list)


class SubtitleCueSchema(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=500)
    speaker: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _check_bounds(self) -> SubtitleCueSchema:
        if self.end_ms <= self.start_ms:
            raise ValueError("Subtitle cue end_ms must be strictly greater than start_ms.")
        return self


class UpdateSubtitleTrackRequest(BaseModel):
    cues: list[SubtitleCueSchema]
    language: str | None = Field(default=None, min_length=2, max_length=16)


class SubtitleTrackResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    clip_id: uuid.UUID
    clip_duration_ms: int
    source_transcript_id: uuid.UUID | None = None
    cues: list[SubtitleCueSchema] = Field(default_factory=list)
    original_cues_available: bool = False
    is_edited: bool = False
    revision_number: int = 1
    language: str = "en"
    created_at: datetime
    updated_at: datetime


class TrimSegmentSchema(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_bounds(self) -> TrimSegmentSchema:
        if self.end_ms <= self.start_ms:
            raise ValueError("Segment end_ms must be strictly greater than start_ms.")
        return self


class TriggerExportRequest(BaseModel):
    template_id: uuid.UUID | None = None
    aspect_ratio: ExportAspectRatio | None = None
    resolution: ExportResolution = ExportResolution.R1080P
    output_format: ExportOutputFormat = ExportOutputFormat.MP4
    quality_preset: ExportQualityPreset = ExportQualityPreset.STANDARD
    burn_subtitles: bool = True
    export_srt_sidecar: bool = True
    background_style: ExportBackgroundStyle | None = None
    background_color: str | None = None
    caption_style: CaptionStyleSchema | None = None
    logo_asset_id: uuid.UUID | None = None
    logo_placement: ExportLogoPlacement | None = None
    logo_opacity: float | None = Field(default=None, ge=0.1, le=1.0)
    logo_scale_pct: int | None = Field(default=None, ge=5, le=35)
    logo_margin_px: int | None = Field(default=None, ge=0, le=200)
    intro_asset_id: uuid.UUID | None = None
    outro_asset_id: uuid.UUID | None = None
    audio_normalize: bool | None = None
    audio_fade_ms: int | None = Field(default=None, ge=0, le=5000)
    concat_segments: list[TrimSegmentSchema] | None = Field(default=None, max_length=12)

    @field_validator("background_color")
    @classmethod
    def _validate_bg(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_hex_color(value, field_name="background_color")


class QualityCheckSchema(BaseModel):
    name: str
    status: Literal["pass", "warn", "fail"]
    expected: str
    actual: str
    message: str


class ExportQualityReportSchema(BaseModel):
    passed: bool
    checks: list[QualityCheckSchema] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    failed_reasons: list[str] = Field(default_factory=list)


class ExportJobResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    clip_id: uuid.UUID
    clip_title: str = ""
    processing_job_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    subtitle_track_id: uuid.UUID | None = None
    status: ExportJobStatus
    current_stage: str
    progress_pct: int = 0
    eta_seconds: int | None = None
    fps: float | None = None
    out_time_ms: int | None = None
    source_start_ms: int
    source_end_ms: int
    concat_segments: list[TrimSegmentSchema] | None = None
    aspect_ratio: ExportAspectRatio
    resolution: ExportResolution
    output_format: ExportOutputFormat
    quality_preset: ExportQualityPreset
    burn_subtitles: bool
    export_srt_sidecar: bool
    template_snapshot: dict[str, object] = Field(default_factory=dict)
    output_size_bytes: int | None = None
    output_duration_ms: int | None = None
    output_width: int | None = None
    output_height: int | None = None
    output_sha256: str | None = None
    output_codec_video: str | None = None
    output_codec_audio: str | None = None
    quality_report: ExportQualityReportSchema | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    download_ready: bool = False
    srt_ready: bool = False
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class ExportJobListResponse(BaseModel):
    project_id: uuid.UUID | None = None
    clip_id: uuid.UUID | None = None
    total: int = 0
    completed_count: int = 0
    items: list[ExportJobResponse] = Field(default_factory=list)


class ExportJobTriggerResponse(BaseModel):
    export_job_id: uuid.UUID
    job_id: uuid.UUID
    clip_id: uuid.UUID
    status: ExportJobStatus
    message: str

