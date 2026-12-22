from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

STANDARD_LIMITATIONS_DISCLOSURE = (
    "Scope disclosure (v1): Coaches structural pacing, cut rhythm, dead air, speaking cadence, "
    "hook timing, audio loudness, narrative structure, and subtitle styling based on reference "
    "target ranges. Does NOT reverse-engineer proprietary After Effects motion-graphics curves, "
    "proprietary SFX libraries, or clone any creator's voice or identity. Style Alignment Score "
    "(0-100) reflects structural fit against the blueprint—not guaranteed views, retention, or virality."
)

ActionCategory = Literal[
    "hook_delay",
    "cut_rhythm",
    "dead_air",
    "speaking_pace",
    "loudness",
    "narrative_structure",
    "caption_pacing",
    "cta_placement",
]
ActionPriority = Literal["high", "medium", "low"]
ActionStatus = Literal["open", "applied", "dismissed"]
GapSeverity = Literal["on_target", "minor_gap", "major_gap"]
AspectRatioLiteral = Literal["9:16", "16:9", "1:1"]


class TimeRangeMs(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_order(self) -> TimeRangeMs:
        if self.end_ms < self.start_ms:
            raise ValueError("end_ms must be >= start_ms")
        return self


class TranscriptSegmentInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    text: str = Field(default="")
    speaker_label: str | None = Field(default=None, max_length=64)


class VideoStyleMetrics(BaseModel):
    duration_ms: int = Field(ge=0)
    aspect_ratio: AspectRatioLiteral = "9:16"
    has_audio: bool = True

    cut_count: int = Field(default=0, ge=0)
    cuts_per_min: float = Field(default=0.0, ge=0.0)
    avg_shot_length_sec: float = Field(default=0.0, ge=0.0)
    first_10s_cuts: int = Field(default=0, ge=0)
    static_stretches: list[TimeRangeMs] = Field(default_factory=list)

    dead_air_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    silence_gap_count: int = Field(default=0, ge=0)
    silence_gaps_per_min: float = Field(default=0.0, ge=0.0)
    recoverable_dead_air_sec: float = Field(default=0.0, ge=0.0)
    silence_gaps: list[TimeRangeMs] = Field(default_factory=list)

    integrated_lufs: float | None = None
    loudness_range_lu: float | None = None
    true_peak_db: float | None = None

    wpm: float = Field(default=0.0, ge=0.0)
    spoken_wpm: float = Field(default=0.0, ge=0.0)
    time_to_first_word_ms: int | None = Field(default=None, ge=0)
    first_5s_words: int = Field(default=0, ge=0)
    avg_sentence_words: float = Field(default=0.0, ge=0.0)
    speaking_pace_variance: float = Field(default=0.0, ge=0.0)

    warnings: list[str] = Field(default_factory=list)


class RangeSummary(BaseModel):
    min: float
    median: float
    max: float


class QuantitativeStyleProfile(BaseModel):
    avg_shot_length_sec: RangeSummary
    cuts_per_min: RangeSummary
    first_10s_cuts: RangeSummary
    dead_air_pct: RangeSummary
    silence_gaps_per_min: RangeSummary
    integrated_lufs: RangeSummary | None = None
    true_peak_db: RangeSummary | None = None
    wpm: RangeSummary
    time_to_first_word_ms: RangeSummary | None = None
    first_5s_words: RangeSummary
    avg_sentence_words: RangeSummary
    dominant_aspect_ratio: AspectRatioLiteral = "9:16"
    median_duration_sec: float = Field(default=0.0, ge=0.0)
    sample_count: int = Field(default=1, ge=1)
    warnings: list[str] = Field(default_factory=list)


class CaptionStyleHints(BaseModel):
    density: Literal["compact", "balanced", "punchy"] = "punchy"
    max_chars_per_line: int = Field(default=26, ge=14, le=60)
    uppercase: bool = False
    preferred_alignment: Literal["bottom", "middle", "top"] = "bottom"
    suggested_font_family: str = "DejaVu Sans"
    suggested_primary_color: str = "#FFFFFF"
    suggested_outline_color: str = "#000000"


class NarrativeBlueprintResult(BaseModel):
    hook_archetypes: list[str] = Field(default_factory=list, max_length=8)
    hook_window_sec_range: tuple[float, float] = (0.0, 5.0)
    open_loop_cadence: str = Field(default="moderate", max_length=240)
    topic_shift_cadence_sec: float = Field(default=45.0, ge=5.0, le=600.0)
    cta_placement: Literal["opening", "mid_roll", "ending", "opening_and_ending", "none"] = "ending"
    cta_style: str = Field(default="direct single-step invitation", max_length=240)
    tone_profile: Literal["neutral", "informative", "conversational", "direct"] = "direct"
    caption_style_hints: CaptionStyleHints = Field(default_factory=CaptionStyleHints)
    editing_signature_summary: str = Field(default="", max_length=1000)


class TimestampedCoachingAction(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    category: ActionCategory
    priority: ActionPriority = "medium"
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    segment_ids: list[str] = Field(default_factory=list)
    observation: str = Field(min_length=4, max_length=600)
    recommended_edit: str = Field(min_length=4, max_length=600)
    expected_structural_effect: str = Field(min_length=4, max_length=400)
    reference_target_summary: str = Field(min_length=2, max_length=300)
    status: ActionStatus = "open"

    @model_validator(mode="after")
    def _validate_span(self) -> TimestampedCoachingAction:
        if self.end_ms < self.start_ms:
            raise ValueError("Action end_ms must be >= start_ms")
        return self


class StyleCoachingLLMOutput(BaseModel):
    summary: str = Field(min_length=8, max_length=1200)
    timestamped_actions: list[TimestampedCoachingAction] = Field(default_factory=list, max_length=24)
    narrative_gap_notes: list[str] = Field(default_factory=list, max_length=10)


class GapMetricItem(BaseModel):
    metric: str
    label: str
    actual: float | None
    target_min: float | None
    target_max: float | None
    delta: float | None
    severity: GapSeverity
    unit: str
    note: str


class GapAnalysisResult(BaseModel):
    alignment_score: Decimal = Field(ge=Decimal("0"), le=Decimal("100"))
    dimension_scores: dict[str, Decimal]
    recoverable_dead_air_sec: float = Field(ge=0.0)
    items: list[GapMetricItem]
