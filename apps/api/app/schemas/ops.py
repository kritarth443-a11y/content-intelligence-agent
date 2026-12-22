from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, Field, model_validator

from app.domain.ingestion import (
    DeadLetterJobStatus,
    FeedbackCategory,
    FeedbackSeverity,
    FeedbackStatus,
)


class CostCategoryBreakdownItem(BaseModel):
    category: str
    event_count: int
    total_units: str
    estimated_cost_usd: str


class CostPolicyResponse(BaseModel):
    workspace_id: uuid.UUID
    monthly_soft_cap_usd: str | None = None
    monthly_hard_cap_usd: str | None = None
    daily_hard_cap_usd: str | None = None
    per_job_max_cost_usd: str | None = None
    max_concurrent_jobs: int | None = None
    enforce_hard_caps: bool = True
    alert_threshold_pct: int = 80
    updated_at: datetime | None = None


class CostPolicyUpdateRequest(BaseModel):
    monthly_soft_cap_usd: Decimal | None = Field(default=None, ge=0, le=100000)
    monthly_hard_cap_usd: Decimal | None = Field(default=None, ge=0, le=100000)
    daily_hard_cap_usd: Decimal | None = Field(default=None, ge=0, le=50000)
    per_job_max_cost_usd: Decimal | None = Field(default=None, ge=0, le=1000)
    max_concurrent_jobs: int | None = Field(default=None, ge=1, le=200)
    enforce_hard_caps: bool = True
    alert_threshold_pct: int = Field(default=80, ge=1, le=100)

    @model_validator(mode="after")
    def validate_cap_order(self) -> CostPolicyUpdateRequest:
        if (
            self.monthly_soft_cap_usd is not None
            and self.monthly_hard_cap_usd is not None
            and self.monthly_soft_cap_usd > self.monthly_hard_cap_usd
        ):
            raise ValueError("monthly_soft_cap_usd must not exceed monthly_hard_cap_usd.")
        return self


class WorkspaceCostSummaryResponse(BaseModel):
    workspace_id: uuid.UUID
    billing_period: str
    monthly_total_usd: str
    daily_total_usd: str
    soft_cap_warning: bool
    policy: CostPolicyResponse
    by_category: list[CostCategoryBreakdownItem] = Field(default_factory=list)


class DeadLetterJobResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    processing_job_id: uuid.UUID | None = None
    arq_job_id: str | None = None
    task_name: str
    payload_sanitized: dict[str, object] = Field(default_factory=dict)
    error_code: str
    error_message: str
    attempts: int
    max_attempts: int
    status: DeadLetterJobStatus
    correlation_id: str | None = None
    first_failed_at: datetime
    last_failed_at: datetime
    replayed_at: datetime | None = None
    discarded_at: datetime | None = None
    resolution_note: str | None = None


class DeadLetterActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class DeadLetterListResponse(BaseModel):
    items: list[DeadLetterJobResponse] = Field(default_factory=list)
    total: int = 0


class FeedbackCreateRequest(BaseModel):
    category: FeedbackCategory
    severity: FeedbackSeverity = FeedbackSeverity.MEDIUM
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=4000)
    project_id: uuid.UUID | None = None
    page_route: str | None = Field(default=None, max_length=256)
    browser_info: str | None = Field(default=None, max_length=256)


class FeedbackTriageRequest(BaseModel):
    status: FeedbackStatus
    triage_note: str | None = Field(default=None, max_length=2000)


class FeedbackResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    category: FeedbackCategory
    severity: FeedbackSeverity
    title: str
    description: str
    page_route: str | None = None
    correlation_id: str | None = None
    status: FeedbackStatus
    triage_note: str | None = None
    created_at: datetime
    updated_at: datetime


class FeedbackListResponse(BaseModel):
    items: list[FeedbackResponse] = Field(default_factory=list)
    total: int = 0


class DeepHealthCheckItem(BaseModel):
    name: str
    status: str
    latency_ms: float | None = None
    detail: str | None = None


class DeepHealthResponse(BaseModel):
    overall_status: str
    env: str
    version: str
    checks: list[DeepHealthCheckItem] = Field(default_factory=list)
    pending_dead_letter_jobs: int = 0
    active_worker_heartbeats: int = 0
