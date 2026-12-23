from __future__ import annotations

import re
from collections.abc import Sequence

from app.clips.schemas import ClipBoundaryProposal, ClipCandidateSeed, StructureMarkers
from app.intelligence.prep import RawTranscriptSegmentInput

_WEAK_OPENER_RE = re.compile(
    r"^(?:and|but|so|because|however|therefore|anyway|also|well|meanwhile|instead|which|that|this|it|they|he|she|these|those)\b",
    flags=re.IGNORECASE,
)
_TERMINAL_PUNCT_RE = re.compile(r"[.!?…][\"')\]]*$")
_EDU_CONTINUATION_RE = re.compile(
    r"\b(?:step\s*\d+|therefore|hence\s+proved|formula|for\s+example|matlab|toh\s+basically|isliye|solve\s+karte\s+hain)\b",
    flags=re.IGNORECASE,
)


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _build_structure_markers(
    covered_segments: Sequence[RawTranscriptSegmentInput],
    *,
    start_ms: int,
    end_ms: int,
) -> StructureMarkers:
    total = max(1, end_ms - start_ms)
    if len(covered_segments) >= 4:
        first = covered_segments[0]
        second = covered_segments[1]
        last = covered_segments[-1]
        opening_start = start_ms
        opening_end = max(opening_start + 1, min(end_ms, first.end_ms))
        context_start = opening_end if opening_end < second.end_ms else opening_start
        context_end = max(context_start + 1, min(end_ms, second.end_ms))
        ending_start = max(context_end, min(end_ms - 1, last.start_ms))
        main_start = context_end if context_end < ending_start else context_start
        main_end = max(main_start + 1, ending_start)
        return StructureMarkers(
            opening_start_ms=opening_start,
            opening_end_ms=opening_end,
            context_start_ms=context_start,
            context_end_ms=context_end,
            main_point_start_ms=main_start,
            main_point_end_ms=main_end,
            ending_start_ms=ending_start,
            ending_end_ms=end_ms,
        )

    opening_end = start_ms + max(1, int(total * 0.18))
    context_end = start_ms + max(2, int(total * 0.35))
    main_end = start_ms + max(3, int(total * 0.82))
    opening_end = min(end_ms, opening_end)
    context_end = min(end_ms, max(opening_end + 1, context_end))
    main_end = min(end_ms, max(context_end + 1, main_end))
    ending_start = min(main_end, max(start_ms, end_ms - max(1, int(total * 0.18))))
    return StructureMarkers(
        opening_start_ms=start_ms,
        opening_end_ms=opening_end,
        context_start_ms=opening_end if opening_end < context_end else start_ms,
        context_end_ms=context_end,
        main_point_start_ms=context_end if context_end < main_end else start_ms,
        main_point_end_ms=main_end,
        ending_start_ms=ending_start,
        ending_end_ms=end_ms,
    )


def refine_candidate_boundaries(
    seed: ClipCandidateSeed,
    segments: Sequence[RawTranscriptSegmentInput],
    *,
    duration_ms: int,
    target_max_ms: int = 60_000,
    creator_mode: str = "general",
) -> ClipBoundaryProposal:
    """Snap a raw seed to sentence-safe transcript bounds and flag dangling edges."""
    ordered = sorted(segments, key=lambda item: (item.segment_index, item.start_ms))
    if not ordered:
        clamped_start = max(0, min(seed.raw_start_ms, max(0, duration_ms - 1)))
        clamped_end = max(clamped_start + 1, min(seed.raw_end_ms, duration_ms))
        return ClipBoundaryProposal(
            candidate_index=seed.candidate_index,
            source_type=seed.source_type,
            start_ms=clamped_start,
            end_ms=clamped_end,
            original_start_ms=clamped_start,
            original_end_ms=clamped_end,
            duration_ms=clamped_end - clamped_start,
            title_hint=seed.title_hint or f"Clip {seed.candidate_index + 1}",
            opening_hook_excerpt="",
            transcript_excerpt="",
            segment_ids=list(seed.segment_ids),
            structure_markers=_build_structure_markers([], start_ms=clamped_start, end_ms=clamped_end),
            boundary_warnings=["Transcript segments missing during boundary refinement."],
            overlaps_unnecessary=seed.overlaps_unnecessary,
        )

    overlapping_indices = [
        idx
        for idx, seg in enumerate(ordered)
        if seg.end_ms > seed.raw_start_ms and seg.start_ms < seed.raw_end_ms
    ]
    if not overlapping_indices:
        closest_idx = min(
            range(len(ordered)),
            key=lambda idx: abs(ordered[idx].start_ms - seed.raw_start_ms),
        )
        overlapping_indices = [closest_idx]

    start_idx = overlapping_indices[0]
    end_idx = overlapping_indices[-1]
    warnings: list[str] = []

    max_allowed_span = max(target_max_ms + 15_000, int(target_max_ms * 1.25))

    # Snap start backward up to 2 segments if current opener looks weak/dangling and previous sentence wasn't closed
    for _ in range(2):
        if start_idx == 0:
            break
        first_text = _clean_text(ordered[start_idx].text)
        prev_seg = ordered[start_idx - 1]
        prev_text = _clean_text(prev_seg.text)
        gap_ms = max(0, ordered[start_idx].start_ms - prev_seg.end_ms)
        expanded_span = ordered[end_idx].end_ms - prev_seg.start_ms
        prev_unclosed = bool(prev_text) and not _TERMINAL_PUNCT_RE.search(prev_text)
        weak_opener = bool(_WEAK_OPENER_RE.match(first_text))
        if (weak_opener or (prev_unclosed and gap_ms <= 2_000)) and expanded_span <= max_allowed_span:
            start_idx -= 1
        else:
            break

    # Snap end forward 1 segment if ending cuts mid-sentence and continuation follows closely
    if end_idx + 1 < len(ordered):
        last_text = _clean_text(ordered[end_idx].text)
        next_seg = ordered[end_idx + 1]
        gap_ms = max(0, next_seg.start_ms - ordered[end_idx].end_ms)
        expanded_span = next_seg.end_ms - ordered[start_idx].start_ms
        if last_text and not _TERMINAL_PUNCT_RE.search(last_text) and gap_ms <= 2_000 and expanded_span <= max_allowed_span:
            end_idx += 1

    # Education Mode: keep derivation / formula / Hinglish concept setup-to-payoff spans intact.
    if creator_mode == "education":
        edu_active = any(_EDU_CONTINUATION_RE.search(_clean_text(s.text)) for s in ordered[start_idx : end_idx + 1])
        if edu_active:
            for _ in range(3):
                if end_idx + 1 >= len(ordered):
                    break
                cur_text = _clean_text(ordered[end_idx].text)
                next_seg = ordered[end_idx + 1]
                next_text = _clean_text(next_seg.text)
                expanded_span = next_seg.end_ms - ordered[start_idx].start_ms
                needs_follow = bool(_EDU_CONTINUATION_RE.search(next_text)) or (
                    bool(cur_text) and not _TERMINAL_PUNCT_RE.search(cur_text)
                )
                if needs_follow and expanded_span <= max_allowed_span:
                    end_idx += 1
                elif needs_follow:
                    warnings.append(
                        "Education boundary warning: derivation/explanation may continue past target max duration; review clip end."
                    )
                    break
                else:
                    break

    # Re-check residual boundary risks after snapping
    first_seg = ordered[start_idx]
    last_seg = ordered[end_idx]
    first_text = _clean_text(first_seg.text)
    last_text = _clean_text(last_seg.text)
    if _WEAK_OPENER_RE.match(first_text):
        warnings.append(
            "Opening begins with a continuation/pronoun; verify viewer context in the first 3 seconds."
        )
    if start_idx > 0:
        prev_text = _clean_text(ordered[start_idx - 1].text)
        if prev_text and not _TERMINAL_PUNCT_RE.search(prev_text):
            warnings.append("Previous segment ended without terminal punctuation; check clip start transition.")
    if last_text and not _TERMINAL_PUNCT_RE.search(last_text):
        warnings.append("Ending does not close on terminal punctuation; trim or extend to finish the thought.")
    if seed.overlaps_unnecessary:
        warnings.append("Window partially touches a section flagged as potentially redundant in Phase 6 analysis.")

    start_ms = max(0, min(first_seg.start_ms, max(0, duration_ms - 1)))
    end_ms = max(start_ms + 1, min(last_seg.end_ms, duration_ms))
    covered = ordered[start_idx : end_idx + 1]
    joined_text = _clean_text(" ".join(_clean_text(seg.text) for seg in covered if _clean_text(seg.text)))
    hook_excerpt = _clean_text(first_seg.text)[:180]
    transcript_excerpt = joined_text[:700]
    title_hint = seed.title_hint.strip() or (hook_excerpt[:72].rstrip(" ,.;:") or f"Clip {seed.candidate_index + 1}")

    return ClipBoundaryProposal(
        candidate_index=seed.candidate_index,
        source_type=seed.source_type,
        start_ms=start_ms,
        end_ms=end_ms,
        original_start_ms=start_ms,
        original_end_ms=end_ms,
        duration_ms=end_ms - start_ms,
        title_hint=title_hint[:200],
        opening_hook_excerpt=hook_excerpt,
        transcript_excerpt=transcript_excerpt,
        segment_ids=[seg.segment_id for seg in covered],
        structure_markers=_build_structure_markers(covered, start_ms=start_ms, end_ms=end_ms),
        boundary_warnings=warnings,
        overlaps_unnecessary=seed.overlaps_unnecessary,
    )
