from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, Field, field_validator

from app.domain.ingestion import (
    StyleActionStatus,
    StyleBlueprintStatus,
    StyleCoachingStatus,
    StyleReferenceVideoStatus,
)


class StyleBlueprintCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    creator_label: str | None = Field(default=None, max_length=120)
    inspiration_attestation_accepted: bool
    auto_delete_references_after_extract: bool = True

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Blueprint name must be at least 2 non-whitespace characters.")
        return cleaned


class StyleBlueprintUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    creator_label: str | None = Field(default=None, max_length=120)
    auto_delete_references_after_extract: bool | None = None
    status: StyleBlueprintStatus | None = None


class StyleReferenceVideoResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    blueprint_id: uuid.UUID
    original_filename: str
    storage_key: str | None = None
    is_source_deleted: bool
    sha256: str
    file_size_bytes: int
    duration_ms: int | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio: bool | None = None
    status: StyleReferenceVideoStatus
    extracted_metrics: dict[str, object] = Field(default_factory=dict)
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime


class StyleBlueprintResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    created_by_user_id: uuid.UUID
    name: str
    description: str | None = None
    creator_label: str | None = None
    status: StyleBlueprintStatus
    inspiration_attestation_accepted: bool
    auto_delete_references_after_extract: bool
    reference_count: int
    quantitative_profile: dict[str, object] = Field(default_factory=dict)
    narrative_profile: dict[str, object] = Field(default_factory=dict)
    generated_export_template_id: uuid.UUID | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    schema_version: str | None = None
    limitations_disclosure: str
    validation_warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    references: list[StyleReferenceVideoResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class StyleBlueprintListResponse(BaseModel):
    total: int = 0
    items: list[StyleBlueprintResponse] = Field(default_factory=list)


class StyleExtractTriggerRequest(BaseModel):
    use_heuristic_fallback: bool = False


class StyleExtractTriggerResponse(BaseModel):
    blueprint_id: uuid.UUID
    status: StyleBlueprintStatus
    arq_job_id: str | None = None
    already_active: bool = False


class GenerateTemplateFromBlueprintResponse(BaseModel):
    blueprint_id: uuid.UUID
    export_template_id: uuid.UUID
    name: str
    aspect_ratio: str
    audio_normalize: bool


class StyleCoachingTriggerRequest(BaseModel):
    video_id: uuid.UUID
    blueprint_id: uuid.UUID
    use_heuristic_fallback: bool = False


class StyleCoachingTriggerResponse(BaseModel):
    report_id: uuid.UUID
    job_id: uuid.UUID
    arq_job_id: str | None = None
    status: StyleCoachingStatus
    already_active: bool = False


class StyleCoachingActionUpdateRequest(BaseModel):
    status: StyleActionStatus


class StyleCoachingReportResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID
    video_id: uuid.UUID
    transcript_id: uuid.UUID
    blueprint_id: uuid.UUID
    created_by_user_id: uuid.UUID
    status: StyleCoachingStatus
    user_video_metrics: dict[str, object] = Field(default_factory=dict)
    gap_analysis: list[dict[str, object]] = Field(default_factory=list)
    alignment_score: Decimal | None = None
    dimension_scores: dict[str, object] = Field(default_factory=dict)
    timestamped_actions: list[dict[str, object]] = Field(default_factory=list)
    phase_handoff_presets: dict[str, object] = Field(default_factory=dict)
    generated_export_template_id: uuid.UUID | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    schema_version: str | None = None
    limitations_disclosure: str
    validation_warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime


class StyleCoachingReportListResponse(BaseModel):
    total: int = 0
    items: list[StyleCoachingReportResponse] = Field(default_factory=list)


class StyleUsageRecordItemResponse(BaseModel):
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


class StyleUsageSummaryResponse(BaseModel):
    blueprint_id: uuid.UUID
    total_calls: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_estimated_cost_usd: Decimal = Decimal("0.00000000")
    records: list[StyleUsageRecordItemResponse] = Field(default_factory=list)
