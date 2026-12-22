from __future__ import annotations

from collections.abc import Sequence

from app.style_coach.schemas import (
    CaptionStyleHints,
    GapAnalysisResult,
    NarrativeBlueprintResult,
    QuantitativeStyleProfile,
    StyleCoachingLLMOutput,
    TimestampedCoachingAction,
    TranscriptSegmentInput,
    VideoStyleMetrics,
)


def _find_segments_overlapping(
    segments: Sequence[TranscriptSegmentInput],
    start_ms: int,
    end_ms: int,
    *,
    limit: int = 3,
) -> list[str]:
    matched = [
        seg.id
        for seg in segments
        if seg.end_ms > start_ms and seg.start_ms < end_ms
    ]
    return matched[:limit]


def build_heuristic_narrative_profile(
    *,
    quantitative_profile: QuantitativeStyleProfile,
) -> NarrativeBlueprintResult:
    """Zero-LLM deterministic narrative profile grounded in measured quantitative targets."""
    cpm = quantitative_profile.cuts_per_min.median
    wpm = quantitative_profile.wpm.median
    ttfw = (
        quantitative_profile.time_to_first_word_ms.median
        if quantitative_profile.time_to_first_word_ms is not None
        else 500.0
    )

    hook_archetypes = ["direct_claim_hook"]
    if ttfw <= 600:
        hook_archetypes.append("immediate_cold_open")
    if cpm >= 14.0:
        hook_archetypes.append("fast_visual_reset")

    density = "punchy" if wpm >= 145.0 or cpm >= 14.0 else ("balanced" if wpm >= 110.0 else "compact")
    aspect = quantitative_profile.dominant_aspect_ratio
    max_chars = 24 if aspect == "9:16" else (30 if aspect == "1:1" else 40)

    return NarrativeBlueprintResult(
        hook_archetypes=hook_archetypes,
        hook_window_sec_range=(0.0, 5.0 if ttfw <= 1000 else 7.0),
        open_loop_cadence="fast re-hooks" if cpm >= 12.0 else "steady section transitions",
        topic_shift_cadence_sec=35.0 if quantitative_profile.median_duration_sec <= 90 else 60.0,
        cta_placement="ending",
        cta_style="concise single-action prompt at wrap-up",
        tone_profile="direct" if wpm >= 135.0 else "informative",
        caption_style_hints=CaptionStyleHints(
            density=density,  # type: ignore[arg-type]
            max_chars_per_line=max_chars,
            uppercase=density == "punchy",
            preferred_alignment="bottom",
            suggested_font_family="DejaVu Sans",
            suggested_primary_color="#FFFFFF",
            suggested_outline_color="#000000",
        ),
        editing_signature_summary=(
            f"Target pacing centers around {quantitative_profile.cuts_per_min.median} cuts/min "
            f"(avg shot {quantitative_profile.avg_shot_length_sec.median}s), "
            f"{quantitative_profile.dead_air_pct.median}% dead air, and "
            f"{quantitative_profile.wpm.median} WPM spoken cadence across {quantitative_profile.sample_count} reference(s)."
        ),
    )


def build_heuristic_coaching_output(
    *,
    user_metrics: VideoStyleMetrics,
    blueprint_profile: QuantitativeStyleProfile,
    gap_analysis: GapAnalysisResult,
    user_segments: Sequence[TranscriptSegmentInput],
) -> StyleCoachingLLMOutput:
    """Deterministic timestamped editing checklist derived from measured gaps and timelines."""
    actions: list[TimestampedCoachingAction] = []
    duration_ms = max(1, user_metrics.duration_ms)
    gap_by_metric = {item.metric: item for item in gap_analysis.items}

    # 1. Opening hook delay / density
    ttfw_gap = gap_by_metric.get("time_to_first_word_ms")
    f5_gap = gap_by_metric.get("first_5s_words")
    if (ttfw_gap and ttfw_gap.severity != "on_target") or (f5_gap and f5_gap.severity != "on_target"):
        end_ms = min(duration_ms, 5000)
        actions.append(
            TimestampedCoachingAction(
                id="act-hook-01",
                category="hook_delay",
                priority="high",
                start_ms=0,
                end_ms=end_ms,
                segment_ids=_find_segments_overlapping(user_segments, 0, end_ms),
                observation=(
                    f"Opening 5s starts at {user_metrics.time_to_first_word_ms or 0}ms with "
                    f"{user_metrics.first_5s_words} words."
                ),
                recommended_edit=(
                    "Trim lead-in silence before the first spoken clause and start directly on the core hook statement."
                ),
                expected_structural_effect="Brings opening hook latency and word density into blueprint range.",
                reference_target_summary=(
                    f"Target first 5s: {blueprint_profile.first_5s_words.min}-{blueprint_profile.first_5s_words.max} words"
                ),
            )
        )

    # 2. Recoverable dead air gaps
    for idx, gap in enumerate(user_metrics.silence_gaps[:3], start=1):
        actions.append(
            TimestampedCoachingAction(
                id=f"act-deadair-{idx:02d}",
                category="dead_air",
                priority="high" if (gap.end_ms - gap.start_ms) >= 1000 else "medium",
                start_ms=gap.start_ms,
                end_ms=gap.end_ms,
                segment_ids=_find_segments_overlapping(
                    user_segments, max(0, gap.start_ms - 500), min(duration_ms, gap.end_ms + 500)
                ),
                observation=(
                    f"Detected {(gap.end_ms - gap.start_ms) / 1000.0:.2f}s low-audio pause at "
                    f"{gap.start_ms}ms-{gap.end_ms}ms."
                ),
                recommended_edit="Tighten silence to a brief ~0.25s breath transition or bridge with a J-cut.",
                expected_structural_effect="Reduces dead-air share while keeping natural sentence cadence.",
                reference_target_summary=(
                    f"Target dead air: {blueprint_profile.dead_air_pct.min}-{blueprint_profile.dead_air_pct.max}%"
                ),
            )
        )

    # 3. Static un-cut stretches (>8s)
    for idx, stretch in enumerate(user_metrics.static_stretches[:3], start=1):
        actions.append(
            TimestampedCoachingAction(
                id=f"act-cut-{idx:02d}",
                category="cut_rhythm",
                priority="medium",
                start_ms=stretch.start_ms,
                end_ms=stretch.end_ms,
                segment_ids=_find_segments_overlapping(user_segments, stretch.start_ms, stretch.end_ms),
                observation=(
                    f"Static visual span of {(stretch.end_ms - stretch.start_ms) / 1000.0:.1f}s without a cut."
                ),
                recommended_edit="Insert a 110% punch-in crop, angle switch, or illustrative B-roll beat mid-span.",
                expected_structural_effect="Breaks up long static framing toward blueprint shot-length targets.",
                reference_target_summary=(
                    f"Target cuts/min: {blueprint_profile.cuts_per_min.min}-{blueprint_profile.cuts_per_min.max}"
                ),
            )
        )

    # 4. Loudness alignment if outside range
    lufs_gap = gap_by_metric.get("integrated_lufs")
    if lufs_gap and lufs_gap.severity != "on_target" and user_metrics.integrated_lufs is not None:
        actions.append(
            TimestampedCoachingAction(
                id="act-loudness-01",
                category="loudness",
                priority="medium",
                start_ms=0,
                end_ms=duration_ms,
                segment_ids=[],
                observation=f"Integrated loudness measured at {user_metrics.integrated_lufs:.1f} LUFS.",
                recommended_edit="Enable EBU R128 loudness normalization in the generated Phase 9 Export Template.",
                expected_structural_effect="Aligns perceived speech loudness with the blueprint target band.",
                reference_target_summary=(
                    f"Target loudness: {blueprint_profile.integrated_lufs.min} to {blueprint_profile.integrated_lufs.max} LUFS"
                    if blueprint_profile.integrated_lufs
                    else "Target loudness: normalized speech range"
                ),
            )
        )

    # 5. Speaking pace note if needed
    wpm_gap = gap_by_metric.get("wpm")
    if wpm_gap and wpm_gap.severity != "on_target" and user_segments:
        first_seg = user_segments[0]
        end_ms = min(duration_ms, max(first_seg.end_ms, first_seg.start_ms + 1000))
        actions.append(
            TimestampedCoachingAction(
                id="act-pace-01",
                category="speaking_pace",
                priority="low",
                start_ms=first_seg.start_ms,
                end_ms=end_ms,
                segment_ids=[first_seg.id],
                observation=f"Overall speaking rate is {user_metrics.wpm:.1f} WPM.",
                recommended_edit="Trim redundant setup phrases between clauses to tighten spoken cadence.",
                expected_structural_effect="Moves overall WPM closer to blueprint range without rushing articulation.",
                reference_target_summary=(
                    f"Target pace: {blueprint_profile.wpm.min}-{blueprint_profile.wpm.max} WPM"
                ),
            )
        )

    summary = (
        f"Style Alignment Score: {gap_analysis.alignment_score}/100 against blueprint targets "
        f"(structural pacing fit only). Identified {len(actions)} timestamped edit opportunities "
        f"and {gap_analysis.recoverable_dead_air_sec:.1f}s of recoverable dead air."
    )
    notes = [
        f"{item.label}: {item.actual} {item.unit} ({item.severity.replace('_', ' ')})"
        for item in gap_analysis.items
        if item.severity != "on_target" and item.actual is not None
    ][:6]

    return StyleCoachingLLMOutput(
        summary=summary,
        timestamped_actions=actions,
        narrative_gap_notes=notes,
    )
