from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Protocol
import uuid

from pydantic import BaseModel, Field


class JobState(StrEnum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class PingJobPayload(BaseModel):
    """Minimal Phase 1 background job payload for queue verification."""

    correlation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(default="ping", min_length=1, max_length=256)


class ProbeMetadataJobPayload(BaseModel):
    """Phase 3 ARQ job payload for extracting FFprobe metadata."""

    job_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    storage_key: str = Field(min_length=1, max_length=512)
    workspace_id: uuid.UUID | None = None


class TranscribeAudioJobPayload(BaseModel):
    """Phase 5 ARQ job payload for running speech transcription on extracted audio."""

    job_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    audio_asset_id: uuid.UUID | None = None
    audio_storage_key: str = Field(min_length=1, max_length=512)
    language_hint: str | None = Field(default=None, max_length=16)
    vad_filter: bool = True
    workspace_id: uuid.UUID | None = None


class AnalyzeContentJobPayload(BaseModel):
    """Phase 6 ARQ job payload for running hierarchical content intelligence."""

    job_id: uuid.UUID
    analysis_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID


class DiscoverClipsJobPayload(BaseModel):
    """Phase 7 ARQ job payload for short-form clip discovery and scoring."""

    job_id: uuid.UUID
    clip_run_id: uuid.UUID
    transcript_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    target_min_duration_ms: int = Field(default=20_000, ge=5_000, le=180_000)
    target_max_duration_ms: int = Field(default=60_000, ge=5_000, le=180_000)
    max_candidates: int = Field(default=12, ge=1, le=50)


class GeneratePublishingJobPayload(BaseModel):
    """Phase 8 ARQ job payload for clip publishing content generation."""

    job_id: uuid.UUID
    publishing_package_id: uuid.UUID
    clip_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID
    transcript_id: uuid.UUID
    analysis_id: uuid.UUID | None = None
    mode: str = Field(default="full")
    section_key: str | None = None
    video_purpose: str = Field(default="educational")
    target_platforms: list[str] = Field(default_factory=list)
    tone: str = Field(default="informative")
    audience: str | None = Field(default=None, max_length=200)
    instruction_note: str | None = Field(default=None, max_length=240)
    overwrite_user_edits: bool = False
    use_heuristic_fallback: bool = False


class RenderExportJobPayload(BaseModel):
    """Contract passed to ARQ render_video_export job (Phase 9)."""

    job_id: uuid.UUID
    export_job_id: uuid.UUID
    clip_id: uuid.UUID
    video_id: uuid.UUID
    project_id: uuid.UUID
    workspace_id: uuid.UUID


class CleanupWorkspaceStorageJobPayload(BaseModel):
    """Contract passed to ARQ cleanup_deleted_workspace_storage job (Phase 10)."""

    workspace_id: uuid.UUID
    storage_prefix: str
    actor_user_id: uuid.UUID | None = None


class ExtractStyleBlueprintJobPayload(BaseModel):
    """Contract passed to ARQ extract_style_blueprint job (Phase 11.5)."""

    blueprint_id: uuid.UUID
    workspace_id: uuid.UUID
    use_heuristic_fallback: bool = False


class GenerateStyleCoachingJobPayload(BaseModel):
    """Contract passed to ARQ generate_style_coaching_report job (Phase 11.5)."""

    job_id: uuid.UUID
    report_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    blueprint_id: uuid.UUID
    workspace_id: uuid.UUID
    use_heuristic_fallback: bool = False


class DispatchedJob(BaseModel):
    """Result returned when a job is accepted into the queue."""

    job_id: str
    job_name: str
    state: JobState = JobState.PENDING
    enqueued_at: datetime


class JobDispatcher(Protocol):
    """Boundary interface separating route/service logic from ARQ transport."""

    async def enqueue_ping(self, payload: PingJobPayload) -> DispatchedJob:
        """Enqueue a minimal ping verification job."""
        ...

    async def enqueue_probe_metadata(
        self, payload: ProbeMetadataJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 3 FFprobe metadata extraction job."""
        ...

    async def enqueue_transcribe_video_audio(
        self, payload: TranscribeAudioJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 5 speech-to-text transcription job."""
        ...

    async def enqueue_analyze_content(
        self, payload: AnalyzeContentJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 6 hierarchical transcript intelligence job."""
        ...

    async def enqueue_discover_clips(
        self, payload: DiscoverClipsJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 7 short-form clip discovery and scoring job."""
        ...

    async def enqueue_generate_publishing(
        self, payload: GeneratePublishingJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 8 clip publishing content generation job."""
        ...

    async def enqueue_render_export(
        self, payload: RenderExportJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 9 non-destructive video export render job."""
        ...

    async def enqueue_cleanup_workspace_storage(
        self, payload: CleanupWorkspaceStorageJobPayload
    ) -> DispatchedJob:
        """Enqueue an idempotent Phase 10 cleanup job for deleted workspace storage."""
        ...

    async def enqueue_extract_style_blueprint(
        self, payload: ExtractStyleBlueprintJobPayload
    ) -> DispatchedJob:
        """Enqueue a Phase 11.5 reference-video style blueprint extraction job."""
        ...

    async def enqueue_generate_style_coaching(
        self, payload: GenerateStyleCoachingJobPayload, *, queue_job_id: str | None = None
    ) -> DispatchedJob:
        """Enqueue a Phase 11.5 per-video gap-analysis coaching job."""
        ...
