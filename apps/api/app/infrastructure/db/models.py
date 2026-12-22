from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.ingestion import (
    AnalysisStatus,
    ClipReviewStatus,
    ClipRunStatus,
    ClipSourceType,
    PipelineJobStatus,
    PublishingApprovalStatus,
    PublishingChangeType,
    PublishingStatus,
    PublishingTone,
    PublishingVideoPurpose,
    TranscriptStatus,
    VideoAssetKind,
    VideoStatus,
)
from app.infrastructure.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """User identity table (dev placeholder in Phase 3; auth arrives in Phase 10)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspaces: Mapped[list[Workspace]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    projects: Mapped[list[Project]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Workspace(Base):
    """Workspace boundary owning creator projects."""

    __tablename__ = "workspaces"
    __table_args__ = (Index("ix_workspaces_owner_id", "owner_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    owner: Mapped[User] = relationship(back_populates="workspaces")
    projects: Mapped[list[Project]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class Project(Base):
    """Creator project grouping uploaded videos and processing jobs."""

    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_workspace_id", "workspace_id"),
        Index("ix_projects_owner_id", "owner_id"),
        Index("ix_projects_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspace: Mapped[Workspace] = relationship(back_populates="projects")
    owner: Mapped[User] = relationship(back_populates="projects")
    videos: Mapped[list[Video]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[ProcessingJob]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    transcripts: Mapped[list[Transcript]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Video(Base):
    """Uploaded source video record and extracted technical metadata."""

    __tablename__ = "videos"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_videos_project_sha256"),
        CheckConstraint("file_size_bytes >= 0", name="videos_file_size_non_negative"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="videos_duration_non_negative"),
        CheckConstraint(
            "status IN ('uploaded', 'queued', 'processing', 'completed', 'failed', 'cancelled')",
            name="videos_status_valid",
        ),
        Index("ix_videos_project_id", "project_id"),
        Index("ix_videos_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    extension: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=VideoStatus.UPLOADED.value, nullable=False
    )
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)

    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    aspect_ratio: Mapped[str | None] = mapped_column(String(32), nullable=True)
    video_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bitrate_kbps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_audio: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    audio_channels: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_sample_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    project: Mapped[Project] = relationship(back_populates="videos")
    assets: Mapped[list[VideoAsset]] = relationship(
        back_populates="video", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[ProcessingJob]] = relationship(
        back_populates="video", cascade="all, delete-orphan"
    )
    transcripts: Mapped[list[Transcript]] = relationship(
        back_populates="video", cascade="all, delete-orphan"
    )


class VideoAsset(Base):
    """Stored media artifact linked to a Video (source, audio, thumbnail, export)."""

    __tablename__ = "video_assets"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="video_assets_file_size_non_negative"),
        CheckConstraint(
            "asset_kind IN ('source', 'audio', 'thumbnail', 'export')",
            name="video_assets_kind_valid",
        ),
        Index("ix_video_assets_video_id", "video_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    asset_kind: Mapped[str] = mapped_column(
        String(32), default=VideoAssetKind.SOURCE.value, nullable=False
    )
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    video: Mapped[Video] = relationship(back_populates="assets")
    transcripts: Mapped[list[Transcript]] = relationship(back_populates="audio_asset")


class ProcessingJob(Base):
    """Background ARQ job state for a Video."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        CheckConstraint("percent >= 0 AND percent <= 100", name="processing_jobs_percent_range"),
        CheckConstraint("attempt >= 1", name="processing_jobs_attempt_min"),
        CheckConstraint(
            "status IN ('uploaded', 'queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="processing_jobs_status_valid",
        ),
        Index("ix_processing_jobs_project_id", "project_id"),
        Index("ix_processing_jobs_video_id", "video_id"),
        Index("ix_processing_jobs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    job_type: Mapped[str] = mapped_column(String(64), default="probe_metadata", nullable=False)
    arq_job_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=PipelineJobStatus.QUEUED.value, nullable=False
    )
    stage: Mapped[str] = mapped_column(String(64), default="queued", nullable=False)
    percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    project: Mapped[Project] = relationship(back_populates="jobs")
    video: Mapped[Video] = relationship(back_populates="jobs")
    events: Mapped[list[JobEvent]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class JobEvent(Base):
    """Immutable audit trail of stage transitions and failure details per job."""

    __tablename__ = "job_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('uploaded', 'queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="job_events_status_valid",
        ),
        Index("ix_job_events_job_id_created_at", "job_id", "created_at"),
        Index("ix_job_events_video_id", "video_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    detail_json: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    job: Mapped[ProcessingJob] = relationship(back_populates="events")


class Transcript(Base):
    """Speech-to-text transcript metadata tied to a Video and derived audio asset."""

    __tablename__ = "transcripts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled')",
            name="transcripts_status_valid",
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="transcripts_duration_non_negative",
        ),
        CheckConstraint("segment_count >= 0", name="transcripts_segment_count_non_negative"),
        CheckConstraint("word_count >= 0", name="transcripts_word_count_non_negative"),
        Index("ix_transcripts_project_id", "project_id"),
        Index("ix_transcripts_video_id", "video_id"),
        Index("ix_transcripts_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    audio_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("video_assets.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str] = mapped_column(String(64), default="faster_whisper", nullable=False)
    model_name: Mapped[str] = mapped_column(String(64), default="base", nullable=False)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    language_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=TranscriptStatus.QUEUED.value, nullable=False
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    segment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warnings_json: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    limitation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    project: Mapped[Project] = relationship(back_populates="transcripts")
    video: Mapped[Video] = relationship(back_populates="transcripts")
    audio_asset: Mapped[VideoAsset | None] = relationship(back_populates="transcripts")
    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="transcript", cascade="all, delete-orphan"
    )


class TranscriptSegment(Base):
    """Ordered timestamped speech segment belonging to a Transcript."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("transcript_id", "segment_index", name="uq_transcript_segments_order"),
        CheckConstraint("segment_index >= 0", name="transcript_segments_index_non_negative"),
        CheckConstraint("start_ms >= 0", name="transcript_segments_start_non_negative"),
        CheckConstraint("end_ms >= start_ms", name="transcript_segments_end_gte_start"),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
            name="transcript_segments_confidence_range",
        ),
        Index("ix_transcript_segments_transcript_id_start_ms", "transcript_id", "start_ms"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    segment_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    avg_logprob: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    no_speech_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    speaker_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    transcript: Mapped[Transcript] = relationship(back_populates="segments")


class ContentAnalysis(Base):
    """Structured Phase 6 content intelligence output linked to an immutable Transcript."""

    __tablename__ = "content_analyses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="content_analyses_status_valid",
        ),
        CheckConstraint(
            "overall_confidence IS NULL OR (overall_confidence >= 0.0 AND overall_confidence <= 1.0)",
            name="content_analyses_confidence_range",
        ),
        Index("ix_content_analyses_workspace_id", "workspace_id"),
        Index("ix_content_analyses_project_id", "project_id"),
        Index("ix_content_analyses_video_id", "video_id"),
        Index("ix_content_analyses_transcript_id", "transcript_id"),
        Index("ix_content_analyses_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=AnalysisStatus.QUEUED.value, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), default="fake", nullable=False)
    model: Mapped[str] = mapped_column(String(120), default="fake-intelligence-v1", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="p6-v1", nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    input_transcript_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    overall_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)

    topics: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    key_moments: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    repeated_sections: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    unnecessary_sections: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    important_timestamps: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    uncertainty_notes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    validation_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    human_review_state: Mapped[dict[str, dict[str, object]]] = mapped_column(
        JSON, default=dict, nullable=False
    )

    overall_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    usage_records: Mapped[list[LLMUsageRecord]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )


class LLMUsageRecord(Base):
    """Per-call LLM token, latency, and Decimal USD cost telemetry record."""

    __tablename__ = "llm_usage_records"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair', 'publishing_full', 'publishing_section', 'publishing_repair')",
            name="llm_usage_stage_valid",
        ),
        CheckConstraint("input_tokens >= 0", name="llm_usage_input_tokens_non_negative"),
        CheckConstraint("output_tokens >= 0", name="llm_usage_output_tokens_non_negative"),
        CheckConstraint("estimated_cost_usd >= 0", name="llm_usage_cost_non_negative"),
        CheckConstraint("latency_ms >= 0", name="llm_usage_latency_non_negative"),
        CheckConstraint("status IN ('succeeded', 'failed')", name="llm_usage_status_valid"),
        Index("ix_llm_usage_records_workspace_id", "workspace_id"),
        Index("ix_llm_usage_records_analysis_id", "analysis_id"),
        Index("ix_llm_usage_records_clip_run_id", "clip_run_id"),
        Index("ix_llm_usage_records_publishing_package_id", "publishing_package_id"),
        Index("ix_llm_usage_records_job_id", "job_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_analyses.id", ondelete="CASCADE"), nullable=True
    )
    clip_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clip_runs.id", ondelete="CASCADE"), nullable=True
    )
    publishing_package_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publishing_packages.id", ondelete="CASCADE"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 8), default=Decimal("0.00000000"), nullable=False
    )
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="succeeded", nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    analysis: Mapped[ContentAnalysis | None] = relationship(back_populates="usage_records")
    clip_run: Mapped[ClipRun | None] = relationship(back_populates="usage_records")
    publishing_package: Mapped[PublishingPackage | None] = relationship(
        back_populates="usage_records"
    )


class ClipRun(Base):
    """Phase 7 short-form clip discovery, scoring, and ranking run for a video."""

    __tablename__ = "clip_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="clip_runs_status_valid",
        ),
        CheckConstraint(
            "source_mode IN ('analysis_plus_transcript', 'transcript_fallback')",
            name="clip_runs_source_mode_valid",
        ),
        CheckConstraint(
            "target_min_duration_ms > 0 AND target_max_duration_ms >= target_min_duration_ms",
            name="clip_runs_target_duration_valid",
        ),
        CheckConstraint("max_candidates >= 1 AND max_candidates <= 50", name="clip_runs_max_candidates_range"),
        CheckConstraint("candidate_count >= 0", name="clip_runs_candidate_count_non_negative"),
        CheckConstraint("suppressed_count >= 0", name="clip_runs_suppressed_count_non_negative"),
        Index("ix_clip_runs_workspace_id", "workspace_id"),
        Index("ix_clip_runs_project_id", "project_id"),
        Index("ix_clip_runs_video_id", "video_id"),
        Index("ix_clip_runs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_analyses.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default=ClipRunStatus.QUEUED.value, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), default="fake", nullable=False)
    model: Mapped[str] = mapped_column(String(120), default="fake-clips-v1", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="p7-v1", nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    source_mode: Mapped[str] = mapped_column(
        String(48), default="analysis_plus_transcript", nullable=False
    )
    target_min_duration_ms: Mapped[int] = mapped_column(Integer, default=20000, nullable=False)
    target_max_duration_ms: Mapped[int] = mapped_column(Integer, default=60000, nullable=False)
    max_candidates: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    input_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    candidate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    suppressed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rubric_weights_json: Mapped[dict[str, float]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    warnings_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    candidates: Mapped[list[ClipCandidate]] = relationship(
        back_populates="clip_run", cascade="all, delete-orphan"
    )
    usage_records: Mapped[list[LLMUsageRecord]] = relationship(
        back_populates="clip_run", cascade="all, delete-orphan"
    )


class ClipCandidate(Base):
    """Ranked and explainably scored short-form clip recommendation."""

    __tablename__ = "clip_candidates"
    __table_args__ = (
        CheckConstraint(
            f"source_type IN ('{ClipSourceType.ANALYSIS_MOMENT.value}', "
            f"'{ClipSourceType.TOPIC_SEGMENT.value}', '{ClipSourceType.TRANSCRIPT_FALLBACK.value}')",
            name="clip_candidates_source_type_valid",
        ),
        CheckConstraint("start_ms >= 0 AND end_ms > start_ms", name="clip_candidates_bounds_valid"),
        CheckConstraint(
            "original_start_ms >= 0 AND original_end_ms > original_start_ms",
            name="clip_candidates_original_bounds_valid",
        ),
        CheckConstraint("duration_ms > 0", name="clip_candidates_duration_positive"),
        CheckConstraint(
            "overall_score >= 0.0 AND overall_score <= 100.0",
            name="clip_candidates_score_range",
        ),
        CheckConstraint(
            f"review_status IN ('{ClipReviewStatus.PENDING.value}', "
            f"'{ClipReviewStatus.APPROVED.value}', '{ClipReviewStatus.REJECTED.value}')",
            name="clip_candidates_review_status_valid",
        ),
        Index("ix_clip_candidates_clip_run_id_rank_order", "clip_run_id", "rank_order"),
        Index("ix_clip_candidates_video_id_overall_score", "video_id", "overall_score"),
        Index("ix_clip_candidates_review_status", "review_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    clip_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clip_runs.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    rank_order: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(32), default=ClipSourceType.ANALYSIS_MOMENT.value, nullable=False
    )
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    original_start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    original_end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    title_hint: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    opening_hook_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    transcript_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    segment_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    structure_markers: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    scores_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    strengths: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    weaknesses: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    boundary_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    overlap_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_suppressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    suppressed_by_candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("clip_candidates.id", ondelete="SET NULL"),
        nullable=True,
    )
    suppression_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(32), default=ClipReviewStatus.PENDING.value, nullable=False
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    boundary_adjusted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    clip_run: Mapped[ClipRun] = relationship(back_populates="candidates")
    publishing_packages: Mapped[list[PublishingPackage]] = relationship(
        back_populates="clip", cascade="all, delete-orphan"
    )


class PublishingPackage(Base):
    """Phase 8 AI-generated and creator-editable publishing package for an approved clip."""

    __tablename__ = "publishing_packages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="publishing_packages_status_valid",
        ),
        CheckConstraint(
            f"approval_status IN ('{PublishingApprovalStatus.DRAFT.value}', "
            f"'{PublishingApprovalStatus.APPROVED.value}', "
            f"'{PublishingApprovalStatus.NEEDS_REVISION.value}')",
            name="publishing_packages_approval_status_valid",
        ),
        CheckConstraint(
            "video_purpose IN ('educational', 'commentary', 'storytelling', 'product_demo', "
            "'podcast_interview', 'tutorial', 'news_analysis', 'general')",
            name="publishing_packages_video_purpose_valid",
        ),
        CheckConstraint(
            "tone IN ('neutral', 'informative', 'conversational', 'direct')",
            name="publishing_packages_tone_valid",
        ),
        CheckConstraint(
            "revision_number >= 1",
            name="publishing_packages_revision_positive",
        ),
        Index("ix_publishing_packages_workspace_id", "workspace_id"),
        Index("ix_publishing_packages_project_id", "project_id"),
        Index("ix_publishing_packages_video_id", "video_id"),
        Index("ix_publishing_packages_clip_id", "clip_id"),
        Index("ix_publishing_packages_approval_status", "approval_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    clip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clip_candidates.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("content_analyses.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default=PublishingStatus.QUEUED.value, nullable=False
    )
    approval_status: Mapped[str] = mapped_column(
        String(32), default=PublishingApprovalStatus.DRAFT.value, nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    warnings_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    video_purpose: Mapped[str] = mapped_column(
        String(32), default=PublishingVideoPurpose.EDUCATIONAL.value, nullable=False
    )
    target_platforms: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    tone: Mapped[str] = mapped_column(
        String(32), default=PublishingTone.INFORMATIVE.value, nullable=False
    )
    audience: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider: Mapped[str] = mapped_column(String(64), default="fake", nullable=False)
    model: Mapped[str] = mapped_column(String(120), default="fake-publishing-v1", nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="p8-v1", nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    hooks: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    titles: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    captions: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    description: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    hashtags: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    ctas: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    ai_baseline_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    user_edited_sections: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    validation_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    clip: Mapped[ClipCandidate] = relationship(back_populates="publishing_packages")
    revisions: Mapped[list[PublishingRevision]] = relationship(
        back_populates="publishing_package", cascade="all, delete-orphan"
    )
    usage_records: Mapped[list[LLMUsageRecord]] = relationship(
        back_populates="publishing_package", cascade="all, delete-orphan"
    )


class PublishingRevision(Base):
    """Immutable revision snapshot supporting full reversible editing history."""

    __tablename__ = "publishing_revisions"
    __table_args__ = (
        CheckConstraint(
            f"change_type IN ('{PublishingChangeType.AI_GENERATED.value}', "
            f"'{PublishingChangeType.AI_REGENERATED_SECTION.value}', "
            f"'{PublishingChangeType.USER_SAVED.value}', "
            f"'{PublishingChangeType.APPROVED.value}', "
            f"'{PublishingChangeType.REVERTED.value}')",
            name="publishing_revisions_change_type_valid",
        ),
        CheckConstraint("revision_number >= 1", name="publishing_revisions_number_positive"),
        Index(
            "ix_publishing_revisions_package_revision",
            "publishing_package_id",
            "revision_number",
        ),
        Index("ix_publishing_revisions_workspace_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    publishing_package_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("publishing_packages.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    change_type: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_sections: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    snapshot: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    publishing_package: Mapped[PublishingPackage] = relationship(back_populates="revisions")


