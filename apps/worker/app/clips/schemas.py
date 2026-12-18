from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CLIP_SCHEMA_VERSION = "1.0.0"

CLIP_SIGNAL_KEYS: tuple[str, ...] = (
    "hook_strength",
    "context_completeness",
    "standalone_value",
    "information_density",
    "storytelling_quality",
    "opening_and_ending_quality",
    "duration_suitability",
)

RUBRIC_WEIGHTS: dict[str, float] = {
    "hook_strength": 0.20,
    "context_completeness": 0.20,
    "standalone_value": 0.15,
    "information_density": 0.15,
    "storytelling_quality": 0.10,
    "opening_and_ending_quality": 0.10,
    "duration_suitability": 0.10,
}

assert abs(sum(RUBRIC_WEIGHTS.values()) - 1.0) < 1e-9, "RUBRIC_WEIGHTS must sum strictly to 1.0"

ClipSourceLiteral = Literal["analysis_moment", "topic_segment", "transcript_fallback"]


class ClipCandidateSeed(BaseModel):
    """Raw candidate interval discovered before sentence-safe boundary refinement."""

    model_config = ConfigDict(extra="forbid")

    candidate_index: int = Field(ge=0)
    source_type: ClipSourceLiteral
    raw_start_ms: int = Field(ge=0)
    raw_end_ms: int = Field(gt=0)
    title_hint: str = Field(default="", max_length=200)
    seed_reason: str = Field(default="", max_length=400)
    segment_ids: list[str] = Field(default_factory=list)
    overlaps_unnecessary: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> ClipCandidateSeed:
        if self.raw_end_ms <= self.raw_start_ms:
            raise ValueError("raw_end_ms must be strictly greater than raw_start_ms")
        return self


class StructureMarkers(BaseModel):
    """Internal narrative structure timestamp breakdown inside a clip candidate."""

    model_config = ConfigDict(extra="forbid")

    opening_start_ms: int = Field(ge=0)
    opening_end_ms: int = Field(gt=0)
    context_start_ms: int = Field(ge=0)
    context_end_ms: int = Field(gt=0)
    main_point_start_ms: int = Field(ge=0)
    main_point_end_ms: int = Field(gt=0)
    ending_start_ms: int = Field(ge=0)
    ending_end_ms: int = Field(gt=0)


class ClipBoundaryProposal(BaseModel):
    """Sentence-safe refined clip boundary proposal prior to rubric scoring."""

    model_config = ConfigDict(extra="forbid")

    candidate_index: int = Field(ge=0)
    source_type: ClipSourceLiteral
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    original_start_ms: int = Field(ge=0)
    original_end_ms: int = Field(gt=0)
    duration_ms: int = Field(gt=0)
    title_hint: str = Field(default="", max_length=200)
    opening_hook_excerpt: str = Field(default="")
    transcript_excerpt: str = Field(default="")
    segment_ids: list[str] = Field(default_factory=list)
    structure_markers: StructureMarkers
    boundary_warnings: list[str] = Field(default_factory=list)
    overlaps_unnecessary: bool = False


class ClipRubricSignals(BaseModel):
    """7-dimension explainable clip rubric (scores 0..100 + per-signal rationale)."""

    model_config = ConfigDict(extra="forbid")

    hook_strength: float = Field(ge=0.0, le=100.0)
    context_completeness: float = Field(ge=0.0, le=100.0)
    standalone_value: float = Field(ge=0.0, le=100.0)
    information_density: float = Field(ge=0.0, le=100.0)
    storytelling_quality: float = Field(ge=0.0, le=100.0)
    opening_and_ending_quality: float = Field(ge=0.0, le=100.0)
    duration_suitability: float = Field(ge=0.0, le=100.0)
    score_reasoning: dict[str, str] = Field(default_factory=dict)

    def as_signal_dict(self) -> dict[str, float]:
        return {key: float(getattr(self, key)) for key in CLIP_SIGNAL_KEYS}


class LLMClipEvaluationItem(BaseModel):
    """Strict schema returned by an LLM provider when evaluating a clip candidate."""

    model_config = ConfigDict(extra="forbid")

    candidate_index: int = Field(ge=0)
    title_hint: str = Field(min_length=3, max_length=160)
    hook_strength: float = Field(ge=0.0, le=100.0)
    context_completeness: float = Field(ge=0.0, le=100.0)
    standalone_value: float = Field(ge=0.0, le=100.0)
    information_density: float = Field(ge=0.0, le=100.0)
    storytelling_quality: float = Field(ge=0.0, le=100.0)
    opening_and_ending_quality: float = Field(ge=0.0, le=100.0)
    score_reasoning: dict[str, str] = Field(default_factory=dict)
    strengths: list[str] = Field(default_factory=list, max_length=6)
    weaknesses: list[str] = Field(default_factory=list, max_length=6)


class LLMClipBatchEvaluation(BaseModel):
    """Batch response envelope for Phase 7 clip rubric evaluation."""

    model_config = ConfigDict(extra="forbid")

    evaluations: list[LLMClipEvaluationItem] = Field(default_factory=list)


class ScoredClipCandidate(BaseModel):
    """Final explainably scored and deduplicated/ranked clip recommendation."""

    model_config = ConfigDict(extra="forbid")

    rank_order: int = Field(ge=1, default=1)
    candidate_index: int = Field(ge=0)
    source_type: ClipSourceLiteral
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    original_start_ms: int = Field(ge=0)
    original_end_ms: int = Field(gt=0)
    duration_ms: int = Field(gt=0)
    title_hint: str = Field(min_length=1, max_length=200)
    opening_hook_excerpt: str = Field(default="")
    transcript_excerpt: str = Field(default="")
    segment_ids: list[str] = Field(default_factory=list)
    structure_markers: StructureMarkers
    signals: ClipRubricSignals
    overall_score: float = Field(ge=0.0, le=100.0)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    boundary_warnings: list[str] = Field(default_factory=list)
    overlap_warnings: list[str] = Field(default_factory=list)
    is_suppressed: bool = False
    suppressed_by_candidate_index: int | None = None
    suppression_reason: str | None = None


def get_clip_evaluation_json_schema() -> dict[str, object]:
    """Return canonical JSON Schema for strict structured LLM clip evaluation output."""
    return LLMClipBatchEvaluation.model_json_schema()
