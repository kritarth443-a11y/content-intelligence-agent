from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.style_coach.schemas import (
    GapAnalysisResult,
    GapMetricItem,
    GapSeverity,
    QuantitativeStyleProfile,
    RangeSummary,
    VideoStyleMetrics,
)

ALIGNMENT_DIMENSION_WEIGHTS: dict[str, Decimal] = {
    "hook_speed": Decimal("0.20"),
    "cut_rhythm": Decimal("0.20"),
    "dead_air_tightness": Decimal("0.20"),
    "speaking_pace": Decimal("0.15"),
    "audio_loudness": Decimal("0.15"),
    "pacing_consistency": Decimal("0.10"),
}

assert sum(ALIGNMENT_DIMENSION_WEIGHTS.values()) == Decimal("1.00")


def _score_range_fit(
    actual: float | None,
    target: RangeSummary | None,
    *,
    tolerance_floor: float,
    lower_is_better: bool = False,
    higher_is_better: bool = False,
) -> tuple[float, float | None, GapSeverity]:
    """Return (0..100 score, signed delta vs nearest target bound, severity)."""
    if actual is None or target is None:
        return 80.0, None, "on_target"

    if target.min <= actual <= target.max:
        return 100.0, 0.0, "on_target"

    if higher_is_better and actual > target.max:
        return 100.0, round(actual - target.max, 2), "on_target"
    if lower_is_better and actual < target.min:
        return 100.0, round(actual - target.min, 2), "on_target"

    if actual < target.min:
        delta = actual - target.min
        dist = target.min - actual
    else:
        delta = actual - target.max
        dist = actual - target.max

    band = max(tolerance_floor, (target.max - target.min), abs(target.median) * 0.25)
    rel = dist / band
    score = max(0.0, min(100.0, 100.0 * (1.0 - min(1.0, rel * 0.8))))
    severity: GapSeverity = "minor_gap" if rel <= 0.55 else "major_gap"
    return round(score, 2), round(delta, 2), severity


def analyze_style_gaps(
    *,
    user_metrics: VideoStyleMetrics,
    blueprint_profile: QuantitativeStyleProfile,
) -> GapAnalysisResult:
    """Compare user metrics deterministically against blueprint target ranges."""
    items: list[GapMetricItem] = []

    ttfw_score, ttfw_delta, ttfw_sev = _score_range_fit(
        float(user_metrics.time_to_first_word_ms)
        if user_metrics.time_to_first_word_ms is not None
        else None,
        blueprint_profile.time_to_first_word_ms,
        tolerance_floor=800.0,
        lower_is_better=True,
    )
    items.append(
        GapMetricItem(
            metric="time_to_first_word_ms",
            label="Time to First Word",
            actual=float(user_metrics.time_to_first_word_ms)
            if user_metrics.time_to_first_word_ms is not None
            else None,
            target_min=blueprint_profile.time_to_first_word_ms.min
            if blueprint_profile.time_to_first_word_ms
            else None,
            target_max=blueprint_profile.time_to_first_word_ms.max
            if blueprint_profile.time_to_first_word_ms
            else None,
            delta=ttfw_delta,
            severity=ttfw_sev,
            unit="ms",
            note="Measures opening delay before first spoken hook word.",
        )
    )

    f5_score, f5_delta, f5_sev = _score_range_fit(
        float(user_metrics.first_5s_words),
        blueprint_profile.first_5s_words,
        tolerance_floor=5.0,
        higher_is_better=True,
    )
    items.append(
        GapMetricItem(
            metric="first_5s_words",
            label="First 5s Words",
            actual=float(user_metrics.first_5s_words),
            target_min=blueprint_profile.first_5s_words.min,
            target_max=blueprint_profile.first_5s_words.max,
            delta=f5_delta,
            severity=f5_sev,
            unit="words",
            note="Spoken density inside opening 5-second hook window.",
        )
    )

    f10_score, f10_delta, f10_sev = _score_range_fit(
        float(user_metrics.first_10s_cuts),
        blueprint_profile.first_10s_cuts,
        tolerance_floor=2.0,
        higher_is_better=False,
    )
    items.append(
        GapMetricItem(
            metric="first_10s_cuts",
            label="First 10s Visual Cuts",
            actual=float(user_metrics.first_10s_cuts),
            target_min=blueprint_profile.first_10s_cuts.min,
            target_max=blueprint_profile.first_10s_cuts.max,
            delta=f10_delta,
            severity=f10_sev,
            unit="cuts",
            note="Visual pacing changes during opening 10 seconds.",
        )
    )

    cpm_score, cpm_delta, cpm_sev = _score_range_fit(
        user_metrics.cuts_per_min,
        blueprint_profile.cuts_per_min,
        tolerance_floor=4.0,
    )
    items.append(
        GapMetricItem(
            metric="cuts_per_min",
            label="Cuts per Minute",
            actual=user_metrics.cuts_per_min,
            target_min=blueprint_profile.cuts_per_min.min,
            target_max=blueprint_profile.cuts_per_min.max,
            delta=cpm_delta,
            severity=cpm_sev,
            unit="cuts/min",
            note="Average visual cut cadence across the video.",
        )
    )

    asl_score, asl_delta, asl_sev = _score_range_fit(
        user_metrics.avg_shot_length_sec,
        blueprint_profile.avg_shot_length_sec,
        tolerance_floor=2.0,
    )
    items.append(
        GapMetricItem(
            metric="avg_shot_length_sec",
            label="Average Shot Length",
            actual=user_metrics.avg_shot_length_sec,
            target_min=blueprint_profile.avg_shot_length_sec.min,
            target_max=blueprint_profile.avg_shot_length_sec.max,
            delta=asl_delta,
            severity=asl_sev,
            unit="sec",
            note="Mean duration between visual scene changes.",
        )
    )

    da_score, da_delta, da_sev = _score_range_fit(
        user_metrics.dead_air_pct,
        blueprint_profile.dead_air_pct,
        tolerance_floor=3.0,
        lower_is_better=True,
    )
    items.append(
        GapMetricItem(
            metric="dead_air_pct",
            label="Dead Air Share",
            actual=user_metrics.dead_air_pct,
            target_min=blueprint_profile.dead_air_pct.min,
            target_max=blueprint_profile.dead_air_pct.max,
            delta=da_delta,
            severity=da_sev,
            unit="%",
            note="Percentage of runtime spent in >=0.4s pauses below -35 dB.",
        )
    )

    sg_score, sg_delta, sg_sev = _score_range_fit(
        user_metrics.silence_gaps_per_min,
        blueprint_profile.silence_gaps_per_min,
        tolerance_floor=2.5,
        lower_is_better=True,
    )
    items.append(
        GapMetricItem(
            metric="silence_gaps_per_min",
            label="Silence Gaps / Min",
            actual=user_metrics.silence_gaps_per_min,
            target_min=blueprint_profile.silence_gaps_per_min.min,
            target_max=blueprint_profile.silence_gaps_per_min.max,
            delta=sg_delta,
            severity=sg_sev,
            unit="gaps/min",
            note="Frequency of noticeable silent pauses per minute.",
        )
    )

    wpm_score, wpm_delta, wpm_sev = _score_range_fit(
        user_metrics.wpm,
        blueprint_profile.wpm,
        tolerance_floor=25.0,
    )
    items.append(
        GapMetricItem(
            metric="wpm",
            label="Speaking Pace (WPM)",
            actual=user_metrics.wpm,
            target_min=blueprint_profile.wpm.min,
            target_max=blueprint_profile.wpm.max,
            delta=wpm_delta,
            severity=wpm_sev,
            unit="wpm",
            note="Overall words per minute across full video duration.",
        )
    )

    asw_score, asw_delta, asw_sev = _score_range_fit(
        user_metrics.avg_sentence_words,
        blueprint_profile.avg_sentence_words,
        tolerance_floor=4.0,
    )
    items.append(
        GapMetricItem(
            metric="avg_sentence_words",
            label="Words per Sentence",
            actual=user_metrics.avg_sentence_words,
            target_min=blueprint_profile.avg_sentence_words.min,
            target_max=blueprint_profile.avg_sentence_words.max,
            delta=asw_delta,
            severity=asw_sev,
            unit="words",
            note="Average clause length affecting caption readability and pacing.",
        )
    )

    lufs_score, lufs_delta, lufs_sev = _score_range_fit(
        user_metrics.integrated_lufs,
        blueprint_profile.integrated_lufs,
        tolerance_floor=2.5,
    )
    items.append(
        GapMetricItem(
            metric="integrated_lufs",
            label="Integrated Loudness",
            actual=user_metrics.integrated_lufs,
            target_min=blueprint_profile.integrated_lufs.min
            if blueprint_profile.integrated_lufs
            else None,
            target_max=blueprint_profile.integrated_lufs.max
            if blueprint_profile.integrated_lufs
            else None,
            delta=lufs_delta,
            severity=lufs_sev,
            unit="LUFS",
            note="EBU R128 integrated loudness compared to reference audio range.",
        )
    )

    # Pacing consistency combines absence of >8s un-cut stretches + balanced speaking cadence
    stretch_penalty = min(65.0, float(len(user_metrics.static_stretches)) * 18.0)
    consistency_raw = max(0.0, min(100.0, 100.0 - stretch_penalty))

    dim_raw: dict[str, float] = {
        "hook_speed": (ttfw_score * 0.45) + (f5_score * 0.35) + (f10_score * 0.20),
        "cut_rhythm": (cpm_score + asl_score) / 2.0,
        "dead_air_tightness": (da_score + sg_score) / 2.0,
        "speaking_pace": (wpm_score * 0.70) + (asw_score * 0.30),
        "audio_loudness": lufs_score,
        "pacing_consistency": consistency_raw,
    }

    dimension_scores: dict[str, Decimal] = {}
    weighted_total = Decimal("0.00")
    for dim_key, weight in ALIGNMENT_DIMENSION_WEIGHTS.items():
        dim_dec = Decimal(str(round(dim_raw[dim_key], 2))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        dimension_scores[dim_key] = dim_dec
        weighted_total += dim_dec * weight

    alignment_score = max(
        Decimal("0.00"),
        min(Decimal("100.00"), weighted_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
    )

    return GapAnalysisResult(
        alignment_score=alignment_score,
        dimension_scores=dimension_scores,
        recoverable_dead_air_sec=user_metrics.recoverable_dead_air_sec,
        items=items,
    )
