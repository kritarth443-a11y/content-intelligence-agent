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

    async def enqueue_probe_metadata(self, payload: ProbeMetadataJobPayload) -> DispatchedJob:
        """Enqueue a Phase 3 FFprobe metadata extraction job."""
        ...
