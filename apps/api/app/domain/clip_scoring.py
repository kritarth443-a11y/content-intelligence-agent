from __future__ import annotations

"""Standalone API-side deterministic clip rubric & overlap utilities (no worker imports)."""

CLIP_RUBRIC_WEIGHTS: dict[str, float] = {
    "hook_strength": 0.20,
    "context_completeness": 0.20,
    "standalone_value": 0.15,
    "information_density": 0.15,
    "storytelling_quality": 0.10,
    "opening_and_ending_quality": 0.10,
    "duration_suitability": 0.10,
}


def compute_duration_suitability(
    duration_ms: int,
    *,
    target_min_ms: int = 20_000,
    target_max_ms: int = 60_000,
) -> tuple[float, str]:
    """Deterministic trapezoid suitability score [0..100] matching worker rubric math."""
    if duration_ms <= 0:
        return 0.0, "Clip duration must be positive."
    eff_min = max(1_000, target_min_ms)
    eff_max = max(eff_min, target_max_ms)
    if eff_min <= duration_ms <= eff_max:
        return (
            100.0,
            f"Duration ({duration_ms / 1000:.1f}s) fits inside the target {eff_min // 1000}s–{eff_max // 1000}s window.",
        )
    if duration_ms < eff_min:
        low_floor = max(3_000, eff_min // 4)
        if duration_ms <= low_floor:
            score = 10.0
        else:
            ratio = (duration_ms - low_floor) / max(1, eff_min - low_floor)
            score = 10.0 + ratio * 90.0
        return (
            round(max(0.0, min(100.0, score)), 2),
            f"Duration ({duration_ms / 1000:.1f}s) is shorter than the target minimum ({eff_min // 1000}s).",
        )
    high_ceiling = max(eff_max + 15_000, eff_max * 2)
    if duration_ms >= high_ceiling:
        score = 15.0
    else:
        ratio = (high_ceiling - duration_ms) / max(1, high_ceiling - eff_max)
        score = 15.0 + ratio * 85.0
    return (
        round(max(0.0, min(100.0, score)), 2),
        f"Duration ({duration_ms / 1000:.1f}s) exceeds the target maximum ({eff_max // 1000}s) and may benefit from trimming.",
    )


def compute_weighted_overall_score(
    scores_dict: dict[str, object],
    *,
    weights: dict[str, float] | None = None,
) -> float:
    """Recompute weighted overall score (0..100) cleanly from persisted 7 signals."""
    active_weights = weights or CLIP_RUBRIC_WEIGHTS
    total = 0.0
    weight_sum = 0.0
    for key, w in active_weights.items():
        val = scores_dict.get(key)
        if isinstance(val, (int, float)):
            total += float(val) * float(w)
            weight_sum += float(w)
    if weight_sum <= 0.0:
        return 0.0
    normalized = total / weight_sum if abs(weight_sum - 1.0) > 1e-6 else total
    return round(max(0.0, min(100.0, normalized)), 2)


def compute_overlap_warnings(
    target_start_ms: int,
    target_end_ms: int,
    siblings: list[tuple[int, int, int]],
) -> list[str]:
    """Compute overlap warnings against sibling active clips: (rank_order, start_ms, end_ms)."""
    warnings: list[str] = []
    for rank_order, sib_start, sib_end in siblings:
        inter = max(0, min(target_end_ms, sib_end) - max(target_start_ms, sib_start))
        if inter <= 0:
            continue
        union = max(1, (target_end_ms - target_start_ms) + (sib_end - sib_start) - inter)
        shorter = max(1, min(target_end_ms - target_start_ms, sib_end - sib_start))
        iou = inter / union
        cont = inter / shorter
        if iou >= 0.45 or cont >= 0.65:
            warnings.append(
                f"Significant overlap with Clip #{rank_order} (IoU {iou:.2f}, containment {cont:.2f}) after boundary edit."
            )
        elif iou >= 0.15 or cont >= 0.25:
            warnings.append(
                f"Partial overlap with Clip #{rank_order} (IoU {iou:.2f}, containment {cont:.2f})."
            )
    return warnings
