from __future__ import annotations

import re

from app.clips.schemas import (
    RUBRIC_WEIGHTS,
    ClipBoundaryProposal,
    ClipRubricSignals,
    LLMClipEvaluationItem,
    ScoredClipCandidate,
)

_HOOK_STRONG_RE = re.compile(
    r"\b(?:how|why|never|stop|mistake|secret|three|3|truth|actually|instead|before|worst|best|question|problem)\b|\?",
    flags=re.IGNORECASE,
)
_STORY_ARC_RE = re.compile(
    r"\b(?:first|second|then|because|so|result|finally|example|when|until)\b",
    flags=re.IGNORECASE,
)


def compute_duration_suitability(
    duration_ms: int,
    *,
    target_min_ms: int = 20_000,
    target_max_ms: int = 60_000,
) -> tuple[float, str]:
    """Deterministic trapezoid suitability score [0..100] around creator target duration."""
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
        rounded = round(max(0.0, min(100.0, score)), 2)
        return (
            rounded,
            f"Duration ({duration_ms / 1000:.1f}s) is shorter than the target minimum ({eff_min // 1000}s).",
        )

    high_ceiling = max(eff_max + 15_000, eff_max * 2)
    if duration_ms >= high_ceiling:
        score = 15.0
    else:
        ratio = (high_ceiling - duration_ms) / max(1, high_ceiling - eff_max)
        score = 15.0 + ratio * 85.0
    rounded = round(max(0.0, min(100.0, score)), 2)
    return (
        rounded,
        f"Duration ({duration_ms / 1000:.1f}s) exceeds the target maximum ({eff_max // 1000}s) and may benefit from trimming.",
    )


def compute_weighted_overall_score(
    signals: dict[str, float],
    *,
    weights: dict[str, float] = RUBRIC_WEIGHTS,
) -> float:
    """Compute exact weighted overall rubric score (0..100, deterministic)."""
    total = sum(float(signals[key]) * float(weight) for key, weight in weights.items())
    return round(max(0.0, min(100.0, total)), 2)


def score_candidate_heuristically(
    proposal: ClipBoundaryProposal,
    *,
    target_min_ms: int = 20_000,
    target_max_ms: int = 60_000,
) -> ScoredClipCandidate:
    """Compute an explainable baseline 7-dimension score without external LLM calls."""
    hook_text = proposal.opening_hook_excerpt.strip()
    full_text = proposal.transcript_excerpt.strip()
    word_count = len(full_text.split())
    duration_sec = max(1.0, proposal.duration_ms / 1000.0)
    words_per_sec = word_count / duration_sec

    has_dangling_opener = any("Opening begins" in w or "Previous segment" in w for w in proposal.boundary_warnings)
    has_unclosed_ending = any("Ending does not close" in w for w in proposal.boundary_warnings)

    hook_hits = len(_HOOK_STRONG_RE.findall(hook_text))
    hook_strength = 62.0 + min(26.0, hook_hits * 9.0) - (18.0 if has_dangling_opener else 0.0)
    hook_strength = round(max(15.0, min(95.0, hook_strength)), 2)

    context_completeness = 78.0 - (18.0 if has_dangling_opener else 0.0) - (10.0 if proposal.overlaps_unnecessary else 0.0)
    if word_count >= 30:
        context_completeness += 6.0
    context_completeness = round(max(20.0, min(95.0, context_completeness)), 2)

    standalone_value = 74.0 - (14.0 if has_dangling_opener else 0.0) - (8.0 if has_unclosed_ending else 0.0)
    if proposal.source_type == "analysis_moment":
        standalone_value += 8.0
    standalone_value = round(max(20.0, min(95.0, standalone_value)), 2)

    # Optimal conversational density ~1.8 - 3.2 words/sec
    if 1.8 <= words_per_sec <= 3.2:
        information_density = 84.0
    elif words_per_sec < 1.8:
        information_density = max(35.0, 84.0 - (1.8 - words_per_sec) * 28.0)
    else:
        information_density = max(45.0, 84.0 - (words_per_sec - 3.2) * 14.0)
    if proposal.overlaps_unnecessary:
        information_density -= 10.0
    information_density = round(max(20.0, min(95.0, information_density)), 2)

    story_hits = len(_STORY_ARC_RE.findall(full_text))
    storytelling_quality = round(max(30.0, min(92.0, 62.0 + min(22.0, story_hits * 4.0) - (8.0 if has_unclosed_ending else 0.0))), 2)

    opening_and_ending_quality = round(
        max(20.0, min(95.0, 84.0 - (20.0 if has_dangling_opener else 0.0) - (16.0 if has_unclosed_ending else 0.0))),
        2,
    )

    duration_suitability, duration_reason = compute_duration_suitability(
        proposal.duration_ms,
        target_min_ms=target_min_ms,
        target_max_ms=target_max_ms,
    )

    reasoning = {
        "hook_strength": (
            f"Opening line shows explicit hook/question framing ({hook_hits} cue(s))."
            if hook_hits and not has_dangling_opener
            else "Opening lacks a strong standalone hook or begins mid-thread."
        ),
        "context_completeness": (
            "Span includes self-contained setup and payoff within snapped segments."
            if not has_dangling_opener
            else "Opening may assume prior spoken context."
        ),
        "standalone_value": (
            "Derived from a cohesive moment that can be understood on its own."
            if standalone_value >= 70.0
            else "Value depends noticeably on surrounding video context."
        ),
        "information_density": f"Estimated spoken pacing is {words_per_sec:.2f} words/sec across {word_count} words.",
        "storytelling_quality": (
            "Includes clear progression cues from setup to takeaway."
            if story_hits >= 2
            else "Minimal narrative progression markers; more observational than story-driven."
        ),
        "opening_and_ending_quality": (
            "Both entry and exit points align cleanly with sentence boundaries."
            if not has_dangling_opener and not has_unclosed_ending
            else "One or more boundaries warrant manual trim review before publishing."
        ),
        "duration_suitability": duration_reason,
    }

    signals = ClipRubricSignals(
        hook_strength=hook_strength,
        context_completeness=context_completeness,
        standalone_value=standalone_value,
        information_density=information_density,
        storytelling_quality=storytelling_quality,
        opening_and_ending_quality=opening_and_ending_quality,
        duration_suitability=duration_suitability,
        score_reasoning=reasoning,
    )
    overall = compute_weighted_overall_score(signals.as_signal_dict())

    strengths: list[str] = []
    if hook_strength >= 75.0:
        strengths.append("Clear opening line engages attention without wasted preamble.")
    if duration_suitability >= 85.0:
        strengths.append("Fits comfortably within the creator's target short-form duration.")
    if information_density >= 75.0:
        strengths.append("Steady informational pacing with limited filler.")
    if not has_dangling_opener and not has_unclosed_ending:
        strengths.append("Clean sentence-aligned start and end boundaries.")
    if not strengths:
        strengths.append("Focused topical span extracted directly from transcript evidence.")

    weaknesses: list[str] = list(proposal.boundary_warnings)
    if hook_strength < 65.0:
        weaknesses.append("Opening hook is modest; consider starting tighter on the core claim.")
    if duration_suitability < 75.0:
        weaknesses.append(duration_reason)
    if not weaknesses:
        weaknesses.append("Heuristic baseline score only; verify tonal emphasis and visual framing in review.")

    return ScoredClipCandidate(
        candidate_index=proposal.candidate_index,
        source_type=proposal.source_type,
        start_ms=proposal.start_ms,
        end_ms=proposal.end_ms,
        original_start_ms=proposal.original_start_ms,
        original_end_ms=proposal.original_end_ms,
        duration_ms=proposal.duration_ms,
        title_hint=proposal.title_hint,
        opening_hook_excerpt=proposal.opening_hook_excerpt,
        transcript_excerpt=proposal.transcript_excerpt,
        segment_ids=proposal.segment_ids,
        structure_markers=proposal.structure_markers,
        signals=signals,
        overall_score=overall,
        strengths=strengths[:5],
        weaknesses=weaknesses[:5],
        boundary_warnings=list(proposal.boundary_warnings),
    )


def merge_llm_evaluation(
    proposal: ClipBoundaryProposal,
    llm_item: LLMClipEvaluationItem,
    *,
    target_min_ms: int = 20_000,
    target_max_ms: int = 60_000,
) -> ScoredClipCandidate:
    """Merge LLM semantic rubric signals with deterministic duration suitability & overall math."""
    duration_suitability, duration_reason = compute_duration_suitability(
        proposal.duration_ms,
        target_min_ms=target_min_ms,
        target_max_ms=target_max_ms,
    )
    reasoning = dict(llm_item.score_reasoning)
    reasoning["duration_suitability"] = duration_reason

    signals = ClipRubricSignals(
        hook_strength=round(float(llm_item.hook_strength), 2),
        context_completeness=round(float(llm_item.context_completeness), 2),
        standalone_value=round(float(llm_item.standalone_value), 2),
        information_density=round(float(llm_item.information_density), 2),
        storytelling_quality=round(float(llm_item.storytelling_quality), 2),
        opening_and_ending_quality=round(float(llm_item.opening_and_ending_quality), 2),
        duration_suitability=duration_suitability,
        score_reasoning=reasoning,
    )
    overall = compute_weighted_overall_score(signals.as_signal_dict())

    strengths = [s.strip() for s in llm_item.strengths if s.strip()]
    if not strengths:
        strengths = ["Self-contained topical excerpt grounded in the source transcript."]

    weaknesses = [w.strip() for w in llm_item.weaknesses if w.strip()]
    for bw in proposal.boundary_warnings:
        if bw not in weaknesses:
            weaknesses.append(bw)
    if duration_suitability < 75.0 and duration_reason not in weaknesses:
        weaknesses.append(duration_reason)
    if not weaknesses and overall < 95.0:
        weaknesses.append("Manual review recommended to verify visual continuity and pacing.")

    return ScoredClipCandidate(
        candidate_index=proposal.candidate_index,
        source_type=proposal.source_type,
        start_ms=proposal.start_ms,
        end_ms=proposal.end_ms,
        original_start_ms=proposal.original_start_ms,
        original_end_ms=proposal.original_end_ms,
        duration_ms=proposal.duration_ms,
        title_hint=llm_item.title_hint.strip() or proposal.title_hint,
        opening_hook_excerpt=proposal.opening_hook_excerpt,
        transcript_excerpt=proposal.transcript_excerpt,
        segment_ids=proposal.segment_ids,
        structure_markers=proposal.structure_markers,
        signals=signals,
        overall_score=overall,
        strengths=strengths[:5],
        weaknesses=weaknesses[:5],
        boundary_warnings=list(proposal.boundary_warnings),
    )
