"""Phase 11.5 Creator Style Blueprints & Editing Coach domain package."""

from app.style_coach.engine import (
    BlueprintSynthesisResult,
    CoachingSynthesisResult,
    StyleCoachEngine,
    StyleCoachEngineConfig,
)
from app.style_coach.gap_analysis import (
    ALIGNMENT_DIMENSION_WEIGHTS,
    analyze_style_gaps,
)
from app.style_coach.heuristic import (
    build_heuristic_coaching_output,
    build_heuristic_narrative_profile,
)
from app.style_coach.metrics import (
    aggregate_reference_metrics,
    build_ebur128_command,
    build_scdet_command,
    build_silencedetect_command,
    compute_speech_cadence,
    extract_video_style_metrics,
    parse_ebur128_output,
    parse_scdet_output,
    parse_silencedetect_output,
)
from app.style_coach.presets import (
    build_export_template_payload_from_blueprint,
    build_phase_handoff_presets,
)
from app.style_coach.schemas import (
    STANDARD_LIMITATIONS_DISCLOSURE,
    ActionCategory,
    ActionPriority,
    ActionStatus,
    GapAnalysisResult,
    GapMetricItem,
    GapSeverity,
    NarrativeBlueprintResult,
    QuantitativeStyleProfile,
    RangeSummary,
    StyleCoachingLLMOutput,
    TimeRangeMs,
    TimestampedCoachingAction,
    TranscriptSegmentInput,
    VideoStyleMetrics,
)
from app.style_coach.validator import (
    contains_prohibited_virality_claim,
    find_six_gram_overlaps,
    validate_coaching_output,
    validate_narrative_profile,
)

__all__ = [
    "ALIGNMENT_DIMENSION_WEIGHTS",
    "ActionCategory",
    "ActionPriority",
    "ActionStatus",
    "BlueprintSynthesisResult",
    "CoachingSynthesisResult",
    "GapAnalysisResult",
    "GapMetricItem",
    "GapSeverity",
    "NarrativeBlueprintResult",
    "QuantitativeStyleProfile",
    "RangeSummary",
    "STANDARD_LIMITATIONS_DISCLOSURE",
    "StyleCoachEngine",
    "StyleCoachEngineConfig",
    "StyleCoachingLLMOutput",
    "TimeRangeMs",
    "TimestampedCoachingAction",
    "TranscriptSegmentInput",
    "VideoStyleMetrics",
    "aggregate_reference_metrics",
    "analyze_style_gaps",
    "build_ebur128_command",
    "build_export_template_payload_from_blueprint",
    "build_heuristic_coaching_output",
    "build_heuristic_narrative_profile",
    "build_phase_handoff_presets",
    "build_scdet_command",
    "build_silencedetect_command",
    "compute_speech_cadence",
    "contains_prohibited_virality_claim",
    "extract_video_style_metrics",
    "find_six_gram_overlaps",
    "parse_ebur128_output",
    "parse_scdet_output",
    "parse_silencedetect_output",
    "validate_coaching_output",
    "validate_narrative_profile",
]
