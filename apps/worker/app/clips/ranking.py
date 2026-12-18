from __future__ import annotations

from collections.abc import Sequence

from app.clips.schemas import ScoredClipCandidate

DEFAULT_IOU_THRESHOLD = 0.45
DEFAULT_CONTAINMENT_THRESHOLD = 0.65
_MILD_IOU_WARNING_THRESHOLD = 0.15
_MILD_CONTAINMENT_WARNING_THRESHOLD = 0.25


def compute_interval_iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    """Intersection over Union between two millisecond intervals."""
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    union = max(1, (a_end - a_start) + (b_end - b_start) - inter)
    return inter / union


def compute_interval_containment(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    """Containment ratio: intersection divided by the shorter interval duration."""
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    if inter <= 0:
        return 0.0
    shorter = max(1, min(a_end - a_start, b_end - b_start))
    return inter / shorter


def _sort_key(candidate: ScoredClipCandidate) -> tuple[float, float, float, int, int]:
    return (
        -candidate.overall_score,
        -candidate.signals.standalone_value,
        -candidate.signals.duration_suitability,
        candidate.start_ms,
        candidate.candidate_index,
    )


def rank_and_deduplicate_clips(
    candidates: Sequence[ScoredClipCandidate],
    *,
    max_candidates: int = 12,
    iou_threshold: float = DEFAULT_IOU_THRESHOLD,
    containment_threshold: float = DEFAULT_CONTAINMENT_THRESHOLD,
) -> list[ScoredClipCandidate]:
    """Deterministically rank clips and suppress near-duplicate overlapping spans."""
    if not candidates:
        return []

    ordered = sorted(candidates, key=_sort_key)
    kept: list[ScoredClipCandidate] = []
    suppressed: list[ScoredClipCandidate] = []

    for item in ordered:
        winner: ScoredClipCandidate | None = None
        winner_iou = 0.0
        winner_cont = 0.0
        mild_warnings: list[str] = []

        for existing in kept:
            iou = compute_interval_iou(
                item.start_ms, item.end_ms, existing.start_ms, existing.end_ms
            )
            cont = compute_interval_containment(
                item.start_ms, item.end_ms, existing.start_ms, existing.end_ms
            )
            if iou >= iou_threshold or cont >= containment_threshold:
                winner = existing
                winner_iou = iou
                winner_cont = cont
                break
            if iou >= _MILD_IOU_WARNING_THRESHOLD or cont >= _MILD_CONTAINMENT_WARNING_THRESHOLD:
                mild_warnings.append(
                    f"Partial overlap with Clip #{existing.rank_order} (IoU {iou:.2f}, containment {cont:.2f})."
                )

        if winner is not None:
            suppressed.append(
                item.model_copy(
                    update={
                        "is_suppressed": True,
                        "suppressed_by_candidate_index": winner.candidate_index,
                        "suppression_reason": (
                            f"Overlaps higher-ranked Clip #{winner.rank_order} "
                            f"(IoU {winner_iou:.2f}, containment {winner_cont:.2f})."
                        ),
                        "overlap_warnings": mild_warnings,
                    }
                )
            )
        elif len(kept) >= max_candidates:
            suppressed.append(
                item.model_copy(
                    update={
                        "is_suppressed": True,
                        "suppressed_by_candidate_index": None,
                        "suppression_reason": f"Exceeds max_candidates limit ({max_candidates}).",
                        "overlap_warnings": mild_warnings,
                    }
                )
            )
        else:
            ranked_item = item.model_copy(
                update={
                    "rank_order": len(kept) + 1,
                    "is_suppressed": False,
                    "suppressed_by_candidate_index": None,
                    "suppression_reason": None,
                    "overlap_warnings": mild_warnings,
                }
            )
            kept.append(ranked_item)

    final_suppressed: list[ScoredClipCandidate] = []
    next_rank = len(kept) + 1
    for item in suppressed:
        final_suppressed.append(item.model_copy(update={"rank_order": next_rank}))
        next_rank += 1

    return [*kept, *final_suppressed]
