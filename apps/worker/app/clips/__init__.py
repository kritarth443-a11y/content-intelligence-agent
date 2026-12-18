"""Phase 7 short-form clip intelligence package."""

from app.clips.boundaries import refine_candidate_boundaries
from app.clips.candidates import generate_candidate_seeds
from app.clips.ranking import (
    DEFAULT_CONTAINMENT_THRESHOLD,
    DEFAULT_IOU_THRESHOLD,
    compute_interval_containment,
    compute_interval_iou,
    rank_and_deduplicate_clips,
)
from app.clips.schemas import (
    CLIP_SCHEMA_VERSION,
    CLIP_SIGNAL_KEYS,
    RUBRIC_WEIGHTS,
    ClipBoundaryProposal,
    ClipCandidateSeed,
    ClipRubricSignals,
    LLMClipBatchEvaluation,
    LLMClipEvaluationItem,
    ScoredClipCandidate,
    StructureMarkers,
    get_clip_evaluation_json_schema,
)
from app.clips.scoring import (
    compute_duration_suitability,
    compute_weighted_overall_score,
    merge_llm_evaluation,
    score_candidate_heuristically,
)
from app.clips.validator import validate_llm_clip_batch

__all__ = [
    "CLIP_SCHEMA_VERSION",
    "CLIP_SIGNAL_KEYS",
    "DEFAULT_CONTAINMENT_THRESHOLD",
    "DEFAULT_IOU_THRESHOLD",
    "RUBRIC_WEIGHTS",
    "ClipBoundaryProposal",
    "ClipCandidateSeed",
    "ClipRubricSignals",
    "LLMClipBatchEvaluation",
    "LLMClipEvaluationItem",
    "ScoredClipCandidate",
    "StructureMarkers",
    "compute_duration_suitability",
    "compute_interval_containment",
    "compute_interval_iou",
    "compute_weighted_overall_score",
    "generate_candidate_seeds",
    "get_clip_evaluation_json_schema",
    "merge_llm_evaluation",
    "rank_and_deduplicate_clips",
    "refine_candidate_boundaries",
    "score_candidate_heuristically",
    "validate_llm_clip_batch",
]
