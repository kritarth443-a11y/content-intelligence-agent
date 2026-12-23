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
    AuthTokenType,
    BillingProviderType,
    BrandAssetType,
    ClipReviewStatus,
    ClipRunStatus,
    ClipSourceType,
    CostCategory,
    CostUnitKind,
    DeadLetterJobStatus,
    ExportAspectRatio,
    ExportBackgroundStyle,
    ExportJobStatus,
    ExportLogoPlacement,
    ExportOutputFormat,
    ExportQualityPreset,
    ExportResolution,
    FeedbackCategory,
    FeedbackSeverity,
    FeedbackStatus,
    InvitationStatus,
    PipelineJobStatus,
    PlanCode,
    PublishingApprovalStatus,
    PublishingChangeType,
    PublishingStatus,
    PublishingTone,
    PublishingVideoPurpose,
    StyleBlueprintStatus,
    StyleCoachingStatus,
    StyleReferenceVideoStatus,
    SubscriptionStatus,
    TranscriptStatus,
    VideoAssetKind,
    VideoStatus,
    WebhookEventStatus,
    WorkspaceRole,
)
from app.infrastructure.db.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    """SaaS user identity table (supports Phase 10 auth + legacy dev placeholder flag)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("failed_login_attempts >= 0", name="users_failed_logins_non_negative"),
        Index("ix_users_email", "email"),
        Index("ix_users_deleted_at", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_dev_placeholder: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspaces: Mapped[list[Workspace]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        foreign_keys="Workspace.owner_id",
    )
    projects: Mapped[list[Project]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    tokens: Mapped[list[AuthToken]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memberships: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="WorkspaceMember.user_id",
    )


class Workspace(Base):
    """Multi-tenant workspace boundary owning creator projects, quotas, and storage prefix."""

    __tablename__ = "workspaces"
    __table_args__ = (
        CheckConstraint(
            f"plan_code IN ('{PlanCode.FREE.value}', '{PlanCode.PRO.value}', '{PlanCode.TEAM.value}')",
            name="workspaces_plan_code_valid",
        ),
        Index("ix_workspaces_owner_id", "owner_id"),
        Index("ix_workspaces_owner_user_id", "owner_user_id"),
        Index("ix_workspaces_slug", "slug"),
        Index("ix_workspaces_deleted_at", "deleted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    plan_code: Mapped[str] = mapped_column(
        String(32), default=PlanCode.FREE.value, nullable=False
    )
    storage_prefix: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    is_personal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    owner: Mapped[User] = relationship(
        back_populates="workspaces",
        foreign_keys=[owner_id],
    )
    projects: Mapped[list[Project]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    members: Mapped[list[WorkspaceMember]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    invitations: Mapped[list[WorkspaceInvitation]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )
    subscription: Mapped[WorkspaceSubscription | None] = relationship(
        back_populates="workspace", cascade="all, delete-orphan", uselist=False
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
    creator_mode: Mapped[str] = mapped_column(String(32), default="general", nullable=False)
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
    upload_mode: Mapped[str] = mapped_column(String(32), default="api_stream", nullable=False)
    upload_part_etags: Mapped[list[dict[str, object]] | None] = mapped_column(JSON, nullable=True)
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
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    language_mode: Mapped[str] = mapped_column(String(32), default="auto", nullable=False)
    script_style: Mapped[str] = mapped_column(String(24), default="native", nullable=False)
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
            "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair', 'publishing_full', 'publishing_section', 'publishing_repair', 'style_blueprint', 'style_coaching', 'style_repair')",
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
        Index("ix_llm_usage_records_style_blueprint_id", "style_blueprint_id"),
        Index("ix_llm_usage_records_style_coaching_report_id", "style_coaching_report_id"),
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
    style_blueprint_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("style_blueprints.id", ondelete="CASCADE"), nullable=True
    )
    style_coaching_report_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("style_coaching_reports.id", ondelete="CASCADE"), nullable=True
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
    style_blueprint: Mapped[StyleBlueprint | None] = relationship(back_populates="usage_records")
    style_coaching_report: Mapped[StyleCoachingReport | None] = relationship(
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


class BrandAsset(Base):
    """Workspace-scoped creator branding assets (logos, intro clips, outro clips)."""

    __tablename__ = "brand_assets"
    __table_args__ = (
        CheckConstraint(
            f"asset_type IN ('{BrandAssetType.LOGO.value}', "
            f"'{BrandAssetType.INTRO.value}', '{BrandAssetType.OUTRO.value}')",
            name="brand_assets_type_valid",
        ),
        CheckConstraint("file_size_bytes > 0", name="brand_assets_size_positive"),
        Index("ix_brand_assets_workspace_id", "workspace_id"),
        Index("ix_brand_assets_project_id", "project_id"),
        Index("ix_brand_assets_asset_type", "asset_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    asset_type: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_audio: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ExportTemplate(Base):
    """Built-in system or workspace-owned export styling, layout, and branding template."""

    __tablename__ = "export_templates"
    __table_args__ = (
        CheckConstraint(
            f"aspect_ratio IN ('{ExportAspectRatio.VERTICAL_9_16.value}', "
            f"'{ExportAspectRatio.LANDSCAPE_16_9.value}', '{ExportAspectRatio.SQUARE_1_1.value}')",
            name="export_templates_aspect_ratio_valid",
        ),
        CheckConstraint(
            f"background_style IN ('{ExportBackgroundStyle.CROP_FILL.value}', "
            f"'{ExportBackgroundStyle.FIT_SOLID.value}', '{ExportBackgroundStyle.FIT_BLUR.value}')",
            name="export_templates_background_style_valid",
        ),
        CheckConstraint(
            f"logo_placement IN ('{ExportLogoPlacement.NONE.value}', "
            f"'{ExportLogoPlacement.TOP_LEFT.value}', '{ExportLogoPlacement.TOP_RIGHT.value}', "
            f"'{ExportLogoPlacement.BOTTOM_LEFT.value}', '{ExportLogoPlacement.BOTTOM_RIGHT.value}')",
            name="export_templates_logo_placement_valid",
        ),
        CheckConstraint(
            "logo_opacity >= 0.1 AND logo_opacity <= 1.0",
            name="export_templates_logo_opacity_range",
        ),
        CheckConstraint(
            "logo_scale_pct >= 5 AND logo_scale_pct <= 35",
            name="export_templates_logo_scale_range",
        ),
        CheckConstraint("logo_margin_px >= 0 AND logo_margin_px <= 200", name="export_templates_logo_margin_range"),
        CheckConstraint("audio_fade_ms >= 0 AND audio_fade_ms <= 5000", name="export_templates_audio_fade_range"),
        Index("ix_export_templates_workspace_id", "workspace_id"),
        Index("ix_export_templates_is_system", "is_system"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(
        String(16), default=ExportAspectRatio.VERTICAL_9_16.value, nullable=False
    )
    background_style: Mapped[str] = mapped_column(
        String(24), default=ExportBackgroundStyle.CROP_FILL.value, nullable=False
    )
    background_color: Mapped[str] = mapped_column(String(7), default="#09090B", nullable=False)
    caption_style: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    logo_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brand_assets.id", ondelete="SET NULL"), nullable=True
    )
    logo_placement: Mapped[str] = mapped_column(
        String(24), default=ExportLogoPlacement.NONE.value, nullable=False
    )
    logo_opacity: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    logo_scale_pct: Mapped[int] = mapped_column(Integer, default=14, nullable=False)
    logo_margin_px: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    intro_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brand_assets.id", ondelete="SET NULL"), nullable=True
    )
    outro_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("brand_assets.id", ondelete="SET NULL"), nullable=True
    )
    audio_normalize: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    audio_fade_ms: Mapped[int] = mapped_column(Integer, default=150, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class SubtitleTrack(Base):
    """Clip-relative editable subtitle cues with reversible baseline transcript snapshot."""

    __tablename__ = "subtitle_tracks"
    __table_args__ = (
        CheckConstraint("revision_number >= 1", name="subtitle_tracks_revision_positive"),
        Index("ix_subtitle_tracks_workspace_id", "workspace_id"),
        Index("ix_subtitle_tracks_project_id", "project_id"),
        Index("ix_subtitle_tracks_video_id", "video_id"),
        Index("ix_subtitle_tracks_clip_id", "clip_id"),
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
    clip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clip_candidates.id", ondelete="CASCADE"), nullable=False
    )
    source_transcript_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transcripts.id", ondelete="SET NULL"), nullable=True
    )
    cues: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    romanized_cues: Mapped[list[dict[str, object]] | None] = mapped_column(JSON, nullable=True)
    script_style: Mapped[str] = mapped_column(String(24), default="native", nullable=False)
    original_cues_snapshot: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    srt_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ExportJob(Base):
    """Non-destructive video export render job with progress, template snapshot, and quality report."""

    __tablename__ = "export_jobs"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{ExportJobStatus.QUEUED.value}', '{ExportJobStatus.PROCESSING.value}', "
            f"'{ExportJobStatus.VERIFYING.value}', '{ExportJobStatus.COMPLETED.value}', "
            f"'{ExportJobStatus.FAILED.value}', '{ExportJobStatus.CANCELLED.value}', "
            f"'{ExportJobStatus.RETRYING.value}')",
            name="export_jobs_status_valid",
        ),
        CheckConstraint("progress_pct >= 0 AND progress_pct <= 100", name="export_jobs_progress_range"),
        CheckConstraint("source_start_ms >= 0 AND source_end_ms > source_start_ms", name="export_jobs_bounds_valid"),
        CheckConstraint(
            f"aspect_ratio IN ('{ExportAspectRatio.VERTICAL_9_16.value}', "
            f"'{ExportAspectRatio.LANDSCAPE_16_9.value}', '{ExportAspectRatio.SQUARE_1_1.value}')",
            name="export_jobs_aspect_ratio_valid",
        ),
        CheckConstraint(
            f"resolution IN ('{ExportResolution.R720P.value}', "
            f"'{ExportResolution.R1080P.value}', '{ExportResolution.R2160P.value}')",
            name="export_jobs_resolution_valid",
        ),
        CheckConstraint(
            f"output_format IN ('{ExportOutputFormat.MP4.value}', "
            f"'{ExportOutputFormat.WEBM.value}', '{ExportOutputFormat.MOV.value}')",
            name="export_jobs_output_format_valid",
        ),
        CheckConstraint(
            f"quality_preset IN ('{ExportQualityPreset.DRAFT.value}', "
            f"'{ExportQualityPreset.STANDARD.value}', '{ExportQualityPreset.HIGH.value}')",
            name="export_jobs_quality_preset_valid",
        ),
        Index("ix_export_jobs_workspace_id", "workspace_id"),
        Index("ix_export_jobs_project_id", "project_id"),
        Index("ix_export_jobs_video_id", "video_id"),
        Index("ix_export_jobs_clip_id", "clip_id"),
        Index("ix_export_jobs_status", "status"),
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
    clip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clip_candidates.id", ondelete="CASCADE"), nullable=False
    )
    processing_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="SET NULL"), nullable=True
    )
    subtitle_track_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subtitle_tracks.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default=ExportJobStatus.QUEUED.value, nullable=False
    )
    current_stage: Mapped[str] = mapped_column(String(64), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    eta_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    out_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    source_end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    concat_segments: Mapped[list[dict[str, int]] | None] = mapped_column(JSON, nullable=True)
    aspect_ratio: Mapped[str] = mapped_column(
        String(16), default=ExportAspectRatio.VERTICAL_9_16.value, nullable=False
    )
    resolution: Mapped[str] = mapped_column(
        String(16), default=ExportResolution.R1080P.value, nullable=False
    )
    output_format: Mapped[str] = mapped_column(
        String(16), default=ExportOutputFormat.MP4.value, nullable=False
    )
    quality_preset: Mapped[str] = mapped_column(
        String(16), default=ExportQualityPreset.STANDARD.value, nullable=False
    )
    burn_subtitles: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    export_srt_sidecar: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    template_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    output_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    srt_storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    output_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    output_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    output_codec_video: Mapped[str | None] = mapped_column(String(64), nullable=True)
    output_codec_audio: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quality_report: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Phase 10: SaaS Auth, Multi-Tenant Workspaces, Quotas, Billing & Audit Logs
# ---------------------------------------------------------------------------


class AuthSession(Base):
    """Server-side opaque session registry (stores SHA-256 token & CSRF hashes only)."""

    __tablename__ = "auth_sessions"
    __table_args__ = (
        Index("ix_auth_sessions_user_id", "user_id"),
        Index("ix_auth_sessions_expires_at", "expires_at"),
        Index("ix_auth_sessions_revoked_at", "revoked_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    active_workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    user_agent: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    ip_prefix: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class AuthToken(Base):
    """Single-use hashed verification and password reset tokens with short TTL."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            f"token_type IN ('{AuthTokenType.EMAIL_VERIFICATION.value}', "
            f"'{AuthTokenType.PASSWORD_RESET.value}')",
            name="auth_tokens_type_valid",
        ),
        Index("ix_auth_tokens_user_id_type", "user_id", "token_type"),
        Index("ix_auth_tokens_expires_at", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_type: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    target_email: Mapped[str] = mapped_column(String(320), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user: Mapped[User] = relationship(back_populates="tokens")


class WorkspaceMember(Base):
    """RBAC membership associating a user with a workspace under one strict role."""

    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
        CheckConstraint(
            f"role IN ('{WorkspaceRole.OWNER.value}', '{WorkspaceRole.ADMIN.value}', "
            f"'{WorkspaceRole.EDITOR.value}', '{WorkspaceRole.VIEWER.value}')",
            name="workspace_members_role_valid",
        ),
        Index("ix_workspace_members_workspace_id", "workspace_id"),
        Index("ix_workspace_members_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    invited_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(
        back_populates="memberships",
        foreign_keys=[user_id],
    )


class WorkspaceInvitation(Base):
    """Hashed single-use email invitation bound to a normalized recipient email."""

    __tablename__ = "workspace_invitations"
    __table_args__ = (
        CheckConstraint(
            f"role IN ('{WorkspaceRole.ADMIN.value}', '{WorkspaceRole.EDITOR.value}', "
            f"'{WorkspaceRole.VIEWER.value}')",
            name="workspace_invitations_role_valid",
        ),
        CheckConstraint(
            f"status IN ('{InvitationStatus.PENDING.value}', '{InvitationStatus.ACCEPTED.value}', "
            f"'{InvitationStatus.REVOKED.value}', '{InvitationStatus.EXPIRED.value}')",
            name="workspace_invitations_status_valid",
        ),
        Index("ix_workspace_invitations_workspace_id", "workspace_id"),
        Index("ix_workspace_invitations_email", "email"),
        Index("ix_workspace_invitations_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    invited_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), default=InvitationStatus.PENDING.value, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    workspace: Mapped[Workspace] = relationship(back_populates="invitations")


class PlanDefinition(Base):
    """Configurable SaaS plan quota catalog (seedable defaults; display price is preview metadata)."""

    __tablename__ = "plan_definitions"
    __table_args__ = (
        CheckConstraint(
            f"code IN ('{PlanCode.FREE.value}', '{PlanCode.PRO.value}', '{PlanCode.TEAM.value}')",
            name="plan_definitions_code_valid",
        ),
        CheckConstraint("max_workspaces >= 1", name="plan_definitions_max_workspaces_positive"),
        CheckConstraint("max_members_per_workspace >= 1", name="plan_definitions_max_members_positive"),
        CheckConstraint("max_video_duration_seconds >= 1", name="plan_definitions_max_dur_positive"),
        CheckConstraint("max_monthly_videos >= 0", name="plan_definitions_max_videos_non_neg"),
        CheckConstraint("max_storage_bytes >= 0", name="plan_definitions_max_storage_non_neg"),
        CheckConstraint("max_monthly_exports >= 0", name="plan_definitions_max_exports_non_neg"),
    )

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    max_workspaces: Mapped[int] = mapped_column(Integer, nullable=False)
    max_members_per_workspace: Mapped[int] = mapped_column(Integer, nullable=False)
    max_video_duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    max_monthly_videos: Mapped[int] = mapped_column(Integer, nullable=False)
    max_storage_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    max_monthly_exports: Mapped[int] = mapped_column(Integer, nullable=False)
    max_monthly_llm_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0.000000"), nullable=False
    )
    display_price_monthly_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class WorkspaceSubscription(Base):
    """Workspace billing/subscription state linked to BillingProvider seam."""

    __tablename__ = "workspace_subscriptions"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{SubscriptionStatus.FREE.value}', '{SubscriptionStatus.TRIALING.value}', "
            f"'{SubscriptionStatus.ACTIVE.value}', '{SubscriptionStatus.PAST_DUE.value}', "
            f"'{SubscriptionStatus.CANCELED.value}', '{SubscriptionStatus.INCOMPLETE.value}')",
            name="workspace_subscriptions_status_valid",
        ),
        CheckConstraint(
            f"billing_provider IN ('{BillingProviderType.NONE.value}', "
            f"'{BillingProviderType.STRIPE.value}', '{BillingProviderType.RAZORPAY.value}', "
            f"'{BillingProviderType.MANUAL.value}')",
            name="workspace_subscriptions_provider_valid",
        ),
        Index("ix_workspace_subscriptions_external_customer_id", "external_customer_id"),
        Index("ix_workspace_subscriptions_external_subscription_id", "external_subscription_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    plan_code: Mapped[str] = mapped_column(
        String(32), ForeignKey("plan_definitions.code", ondelete="RESTRICT"), default=PlanCode.FREE.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(24), default=SubscriptionStatus.FREE.value, nullable=False
    )
    billing_provider: Mapped[str] = mapped_column(
        String(24), default=BillingProviderType.NONE.value, nullable=False
    )
    external_customer_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    external_subscription_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    current_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    workspace: Mapped[Workspace] = relationship(back_populates="subscription")


class UsageCounter(Base):
    """Atomic monthly usage counter per workspace (`YYYY-MM` UTC)."""

    __tablename__ = "usage_counters"
    __table_args__ = (
        UniqueConstraint("workspace_id", "period_key", name="uq_usage_counters_workspace_period"),
        CheckConstraint("videos_uploaded >= 0", name="usage_counters_videos_non_neg"),
        CheckConstraint("processing_jobs_started >= 0", name="usage_counters_jobs_non_neg"),
        CheckConstraint("exports_rendered >= 0", name="usage_counters_exports_non_neg"),
        CheckConstraint("storage_bytes_used >= 0", name="usage_counters_storage_non_neg"),
        Index("ix_usage_counters_workspace_period", "workspace_id", "period_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    period_key: Mapped[str] = mapped_column(String(7), nullable=False)
    videos_uploaded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processing_jobs_started: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    exports_rendered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    storage_bytes_used: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    llm_cost_usd_used: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0.000000"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class BillingWebhookEvent(Base):
    """Idempotent webhook receipt ledger per billing provider."""

    __tablename__ = "billing_webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "external_event_id", name="uq_billing_webhooks_provider_event"),
        CheckConstraint(
            f"status IN ('{WebhookEventStatus.RECEIVED.value}', '{WebhookEventStatus.PROCESSED.value}', "
            f"'{WebhookEventStatus.IGNORED.value}', '{WebhookEventStatus.FAILED.value}')",
            name="billing_webhook_events_status_valid",
        ),
        Index("ix_billing_webhook_events_received_at", "received_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=WebhookEventStatus.RECEIVED.value, nullable=False
    )
    payload_sanitized: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(300), nullable=True)


class SecurityAuditLog(Base):
    """Sanitized security and multi-tenant audit trail (zero passwords or raw tokens)."""

    __tablename__ = "security_audit_logs"
    __table_args__ = (
        Index("ix_security_audit_logs_workspace_created", "workspace_id", "created_at"),
        Index("ix_security_audit_logs_actor_user", "actor_user_id"),
        Index("ix_security_audit_logs_action", "action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    ip_prefix: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class StyleBlueprint(Base):
    """Reusable workspace-owned structural pacing & narrative style blueprint (Phase 11.5)."""

    __tablename__ = "style_blueprints"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{StyleBlueprintStatus.DRAFT.value}', '{StyleBlueprintStatus.QUEUED.value}', "
            f"'{StyleBlueprintStatus.PROCESSING.value}', '{StyleBlueprintStatus.READY.value}', "
            f"'{StyleBlueprintStatus.FAILED.value}', '{StyleBlueprintStatus.ARCHIVED.value}')",
            name="style_blueprints_status_valid",
        ),
        CheckConstraint("reference_count >= 0", name="style_blueprints_ref_count_non_neg"),
        Index("ix_style_blueprints_workspace_id", "workspace_id"),
        Index("ix_style_blueprints_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    creator_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=StyleBlueprintStatus.DRAFT.value, nullable=False
    )
    inspiration_attestation_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    auto_delete_references_after_extract: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    reference_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quantitative_profile: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    narrative_profile: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    generated_export_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    schema_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    limitations_disclosure: Mapped[str] = mapped_column(Text, default="", nullable=False)
    validation_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    references: Mapped[list[StyleReferenceVideo]] = relationship(
        back_populates="blueprint", cascade="all, delete-orphan"
    )
    coaching_reports: Mapped[list[StyleCoachingReport]] = relationship(
        back_populates="blueprint", cascade="all, delete-orphan"
    )
    usage_records: Mapped[list[LLMUsageRecord]] = relationship(
        back_populates="style_blueprint", cascade="all, delete-orphan"
    )


class StyleReferenceVideo(Base):
    """Reference clip uploaded for quantitative extraction only (never stores full copyrighted scripts)."""

    __tablename__ = "style_reference_videos"
    __table_args__ = (
        UniqueConstraint("blueprint_id", "sha256", name="uq_style_ref_blueprint_sha256"),
        CheckConstraint(
            f"status IN ('{StyleReferenceVideoStatus.UPLOADED.value}', "
            f"'{StyleReferenceVideoStatus.QUEUED.value}', "
            f"'{StyleReferenceVideoStatus.EXTRACTING.value}', "
            f"'{StyleReferenceVideoStatus.COMPLETED.value}', "
            f"'{StyleReferenceVideoStatus.FAILED.value}', "
            f"'{StyleReferenceVideoStatus.CLEANED_UP.value}')",
            name="style_reference_videos_status_valid",
        ),
        CheckConstraint("file_size_bytes >= 0", name="style_reference_videos_size_non_neg"),
        Index("ix_style_reference_videos_workspace_id", "workspace_id"),
        Index("ix_style_reference_videos_blueprint_id", "blueprint_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    blueprint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("style_blueprints.id", ondelete="CASCADE"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_source_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    has_audio: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=StyleReferenceVideoStatus.UPLOADED.value, nullable=False
    )
    extracted_metrics: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    blueprint: Mapped[StyleBlueprint] = relationship(back_populates="references")


class StyleCoachingReport(Base):
    """Per-video deterministic gap analysis, style alignment score, and timestamped editing checklist."""

    __tablename__ = "style_coaching_reports"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{StyleCoachingStatus.QUEUED.value}', '{StyleCoachingStatus.PROCESSING.value}', "
            f"'{StyleCoachingStatus.COMPLETED.value}', '{StyleCoachingStatus.FAILED.value}', "
            f"'{StyleCoachingStatus.CANCELLED.value}', '{StyleCoachingStatus.RETRYING.value}')",
            name="style_coaching_reports_status_valid",
        ),
        CheckConstraint(
            "alignment_score IS NULL OR (alignment_score >= 0 AND alignment_score <= 100)",
            name="style_coaching_reports_alignment_range",
        ),
        Index("ix_style_coaching_reports_workspace_id", "workspace_id"),
        Index("ix_style_coaching_reports_project_id", "project_id"),
        Index("ix_style_coaching_reports_video_id", "video_id"),
        Index("ix_style_coaching_reports_blueprint_id", "blueprint_id"),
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
    blueprint_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("style_blueprints.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=StyleCoachingStatus.QUEUED.value, nullable=False
    )
    user_video_metrics: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    gap_analysis: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list, nullable=False)
    alignment_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    dimension_scores: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    timestamped_actions: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    phase_handoff_presets: Mapped[dict[str, object]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    generated_export_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("export_templates.id", ondelete="SET NULL"), nullable=True
    )
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    schema_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    limitations_disclosure: Mapped[str] = mapped_column(Text, default="", nullable=False)
    validation_warnings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    blueprint: Mapped[StyleBlueprint] = relationship(back_populates="coaching_reports")
    usage_records: Mapped[list[LLMUsageRecord]] = relationship(
        back_populates="style_coaching_report", cascade="all, delete-orphan"
    )


class CostLedgerEvent(Base):
    """Per-workspace cost attribution ledger across LLM, transcription, media, export, and storage."""

    __tablename__ = "cost_ledger_events"
    __table_args__ = (
        CheckConstraint(
            f"category IN ('{CostCategory.LLM_ANALYSIS.value}', '{CostCategory.LLM_CLIPS.value}', "
            f"'{CostCategory.LLM_PUBLISHING.value}', '{CostCategory.LLM_STYLE_COACH.value}', "
            f"'{CostCategory.TRANSCRIPTION.value}', '{CostCategory.COMPUTE_MEDIA.value}', "
            f"'{CostCategory.VIDEO_EXPORT.value}', '{CostCategory.STORAGE.value}')",
            name="cost_ledger_events_category_valid",
        ),
        CheckConstraint("units >= 0", name="cost_ledger_events_units_non_neg"),
        CheckConstraint("estimated_cost_usd >= 0", name="cost_ledger_events_cost_non_neg"),
        Index("ix_cost_ledger_events_ws_period_cat", "workspace_id", "billing_period", "category"),
        Index("ix_cost_ledger_events_ws_created", "workspace_id", "created_at"),
        Index("ix_cost_ledger_events_job_id", "job_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    operation: Mapped[str] = mapped_column(String(96), nullable=False)
    units: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), default=Decimal("0.000000"), nullable=False
    )
    unit_kind: Mapped[str] = mapped_column(
        String(24), default=CostUnitKind.REQUEST.value, nullable=False
    )
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("0.000000"), nullable=False
    )
    billing_period: Mapped[str] = mapped_column(String(7), nullable=False)
    metadata_json: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class WorkspaceCostPolicy(Base):
    """Per-workspace cost guardrails, soft/hard spending caps, and concurrency circuit breakers."""

    __tablename__ = "workspace_cost_policies"
    __table_args__ = (
        UniqueConstraint("workspace_id", name="uq_workspace_cost_policies_workspace_id"),
        CheckConstraint(
            "alert_threshold_pct >= 1 AND alert_threshold_pct <= 100",
            name="workspace_cost_policies_alert_pct_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    monthly_soft_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    monthly_hard_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    daily_hard_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    per_job_max_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    max_concurrent_jobs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enforce_hard_caps: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    alert_threshold_pct: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    display_currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    fx_rate_inr_per_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("84.0000"), nullable=False
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DeadLetterJob(Base):
    """Persistent dead-letter queue record for worker jobs exceeding retry thresholds."""

    __tablename__ = "dead_letter_jobs"
    __table_args__ = (
        CheckConstraint(
            f"status IN ('{DeadLetterJobStatus.PENDING_REVIEW.value}', "
            f"'{DeadLetterJobStatus.REPLAYED.value}', '{DeadLetterJobStatus.DISCARDED.value}')",
            name="dead_letter_jobs_status_valid",
        ),
        CheckConstraint("attempts >= 1", name="dead_letter_jobs_attempts_pos"),
        CheckConstraint("max_attempts >= 1", name="dead_letter_jobs_max_attempts_pos"),
        Index("ix_dead_letter_jobs_status_failed", "status", "last_failed_at"),
        Index("ix_dead_letter_jobs_ws_status", "workspace_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    processing_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True
    )
    arq_job_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    task_name: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_sanitized: Mapped[dict[str, object]] = mapped_column(JSON, default=dict, nullable=False)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    error_message: Mapped[str] = mapped_column(String(500), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default=DeadLetterJobStatus.PENDING_REVIEW.value, nullable=False
    )
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    first_failed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    last_failed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    replayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replayed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class FeedbackSubmission(Base):
    """Structured in-app launch feedback & operational bug triage record."""

    __tablename__ = "feedback_submissions"
    __table_args__ = (
        CheckConstraint(
            f"category IN ('{FeedbackCategory.BUG.value}', '{FeedbackCategory.FEATURE_REQUEST.value}', "
            f"'{FeedbackCategory.QUALITY_ISSUE.value}', '{FeedbackCategory.BILLING_QUESTION.value}', "
            f"'{FeedbackCategory.OTHER.value}')",
            name="feedback_submissions_category_valid",
        ),
        CheckConstraint(
            f"severity IN ('{FeedbackSeverity.LOW.value}', '{FeedbackSeverity.MEDIUM.value}', "
            f"'{FeedbackSeverity.HIGH.value}', '{FeedbackSeverity.CRITICAL.value}')",
            name="feedback_submissions_severity_valid",
        ),
        CheckConstraint(
            f"status IN ('{FeedbackStatus.OPEN.value}', '{FeedbackStatus.TRIAGED.value}', "
            f"'{FeedbackStatus.RESOLVED.value}', '{FeedbackStatus.WONT_FIX.value}')",
            name="feedback_submissions_status_valid",
        ),
        Index("ix_feedback_submissions_ws_created", "workspace_id", "created_at"),
        Index("ix_feedback_submissions_status_sev_created", "status", "severity", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(24), default=FeedbackSeverity.MEDIUM.value, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    page_route: Mapped[str | None] = mapped_column(String(256), nullable=True)
    browser_info: Mapped[str | None] = mapped_column(String(256), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default=FeedbackStatus.OPEN.value, nullable=False)
    triage_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    triaged_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )



