from __future__ import annotations

from collections.abc import Sequence

from app.clips.schemas import ClipCandidateSeed, ClipSourceLiteral
from app.intelligence.prep import (
    NormalizedThoughtUnit,
    RawTranscriptSegmentInput,
    group_into_thought_units,
)


def _interval_overlap_ratio(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    inter = max(0, min(a_end, b_end) - max(a_start, b_start))
    span = max(1, a_end - a_start)
    return inter / span


def _coerce_span(
    raw_item: object,
    *,
    duration_ms: int,
    fallback_title_key: str,
    fallback_reason_key: str,
) -> tuple[int, int, str, str, list[str]] | None:
    if not isinstance(raw_item, dict):
        return None
    start = raw_item.get("start_ms")
    end = raw_item.get("end_ms")
    if not isinstance(start, int) or not isinstance(end, int):
        return None
    clamped_start = max(0, min(start, max(0, duration_ms - 1)))
    clamped_end = max(clamped_start + 1, min(end, duration_ms))
    title = str(raw_item.get(fallback_title_key) or "").strip()[:200]
    reason = str(raw_item.get(fallback_reason_key) or "").strip()[:400]
    raw_seg_ids = raw_item.get("segment_ids")
    seg_ids = [str(s) for s in raw_seg_ids if isinstance(s, str)] if isinstance(raw_seg_ids, list) else []
    return clamped_start, clamped_end, title, reason, seg_ids


def _subdivide_window(
    start_ms: int,
    end_ms: int,
    *,
    thought_units: Sequence[NormalizedThoughtUnit],
    target_min_ms: int,
    target_max_ms: int,
) -> list[tuple[int, int, list[str]]]:
    """Split oversized topics/windows along thought units into target-friendly spans."""
    span_ms = end_ms - start_ms
    if span_ms <= int(target_max_ms * 1.35):
        seg_ids = [
            seg_id
            for unit in thought_units
            if unit.end_ms > start_ms and unit.start_ms < end_ms
            for seg_id in unit.segment_ids
        ]
        return [(start_ms, end_ms, seg_ids)]

    overlapping = [u for u in thought_units if u.end_ms > start_ms and u.start_ms < end_ms]
    if not overlapping:
        target_len = max(target_min_ms, (target_min_ms + target_max_ms) // 2)
        windows: list[tuple[int, int, list[str]]] = []
        cursor = start_ms
        while cursor < end_ms:
            win_end = min(end_ms, cursor + target_len)
            if win_end - cursor < max(4000, target_min_ms // 2) and windows:
                prev_s, _, prev_ids = windows[-1]
                windows[-1] = (prev_s, win_end, prev_ids)
                break
            windows.append((cursor, win_end, []))
            if win_end >= end_ms:
                break
            cursor = win_end
        return windows

    windows = []
    cur_units: list[NormalizedThoughtUnit] = []
    for unit in overlapping:
        cur_units.append(unit)
        cur_dur = cur_units[-1].end_ms - cur_units[0].start_ms
        if cur_dur >= target_min_ms and (cur_dur >= target_max_ms * 0.85 or unit is overlapping[-1]):
            w_start = max(start_ms, cur_units[0].start_ms)
            w_end = min(end_ms, cur_units[-1].end_ms)
            seg_ids = [sid for u in cur_units for sid in u.segment_ids]
            if w_end > w_start:
                windows.append((w_start, w_end, seg_ids))
            cur_units = []

    if cur_units:
        w_start = max(start_ms, cur_units[0].start_ms)
        w_end = min(end_ms, cur_units[-1].end_ms)
        seg_ids = [sid for u in cur_units for sid in u.segment_ids]
        if w_end - w_start < max(4000, target_min_ms // 2) and windows:
            prev_s, _, prev_ids = windows[-1]
            merged_ids = list(dict.fromkeys([*prev_ids, *seg_ids]))
            windows[-1] = (prev_s, w_end, merged_ids)
        elif w_end > w_start:
            windows.append((w_start, w_end, seg_ids))

    return windows


def _build_transcript_sliding_seeds(
    thought_units: Sequence[NormalizedThoughtUnit],
    ordered_segments: Sequence[RawTranscriptSegmentInput],
    *,
    duration_ms: int,
    target_min_ms: int,
    target_max_ms: int,
    limit: int,
) -> list[tuple[int, int, str, str, list[str]]]:
    if not ordered_segments or duration_ms <= 0:
        return []

    # Prefer thought units when granular enough; fall back to segment granularity for tight monologues.
    use_segments = len(thought_units) < 2 and len(ordered_segments) >= 2
    items: Sequence[NormalizedThoughtUnit | RawTranscriptSegmentInput] = (
        ordered_segments if use_segments else thought_units
    )

    target_mid_ms = max(target_min_ms, (target_min_ms + target_max_ms) // 2)
    results: list[tuple[int, int, str, str, list[str]]] = []
    n = len(items)
    start_idx = 0

    while start_idx < n and len(results) < limit:
        acc: list[NormalizedThoughtUnit | RawTranscriptSegmentInput] = []
        end_idx = start_idx
        while end_idx < n:
            acc.append(items[end_idx])
            span_ms = acc[-1].end_ms - acc[0].start_ms
            if span_ms >= target_mid_ms:
                break
            end_idx += 1

        w_start = max(0, acc[0].start_ms)
        w_end = min(duration_ms, acc[-1].end_ms)
        if w_end > w_start:
            raw_snippet = acc[0].clean_text if isinstance(acc[0], NormalizedThoughtUnit) else acc[0].text
            snippet = raw_snippet.strip()
            title = snippet[:72].rstrip(" ,.;:") or f"Segment {len(results) + 1}"
            seg_ids = [
                sid
                for entry in acc
                for sid in (
                    entry.segment_ids
                    if isinstance(entry, NormalizedThoughtUnit)
                    else (entry.segment_id,)
                )
            ]
            results.append(
                (
                    w_start,
                    w_end,
                    title,
                    "Transcript thought-unit cluster generated without prior Phase 6 analysis.",
                    seg_ids,
                )
            )
        if end_idx >= n - 1:
            break
        advance = max(1, (end_idx - start_idx + 1) // 2)
        start_idx += advance

    return results


def generate_candidate_seeds(
    segments: Sequence[RawTranscriptSegmentInput],
    *,
    duration_ms: int,
    analysis_payload: dict[str, object] | None = None,
    target_min_ms: int = 20_000,
    target_max_ms: int = 60_000,
    max_pool_size: int = 24,
) -> tuple[list[ClipCandidateSeed], str, list[str]]:
    """Generate candidate clip intervals from Phase 6 insights or transcript fallback."""
    ordered = sorted(segments, key=lambda item: (item.segment_index, item.start_ms))
    if not ordered or duration_ms <= 0:
        return [], "transcript_fallback", ["No transcript segments available for clip candidate generation."]

    thought_units = group_into_thought_units(ordered)
    warnings: list[str] = []

    raw_unnecessary = (
        analysis_payload.get("unnecessary_sections")
        if isinstance(analysis_payload, dict)
        else None
    )
    unnecessary_spans: list[tuple[int, int]] = []
    if isinstance(raw_unnecessary, list):
        for item in raw_unnecessary:
            if isinstance(item, dict) and isinstance(item.get("start_ms"), int) and isinstance(item.get("end_ms"), int):
                u_s = max(0, item["start_ms"])
                u_e = min(duration_ms, item["end_ms"])
                if u_e > u_s:
                    unnecessary_spans.append((u_s, u_e))

    def _max_unnecessary_overlap(s_ms: int, e_ms: int) -> float:
        if not unnecessary_spans:
            return 0.0
        return max(_interval_overlap_ratio(s_ms, e_ms, u_s, u_e) for u_s, u_e in unnecessary_spans)

    raw_seeds: list[tuple[ClipSourceLiteral, int, int, str, str, list[str], bool]] = []
    has_usable_analysis = isinstance(analysis_payload, dict) and bool(
        analysis_payload.get("key_moments")
        or analysis_payload.get("important_timestamps")
        or analysis_payload.get("topics")
    )

    if has_usable_analysis and isinstance(analysis_payload, dict):
        for field_name, title_key, reason_key in (
            ("key_moments", "title", "reason"),
            ("important_timestamps", "label", "reason"),
        ):
            raw_list = analysis_payload.get(field_name)
            if isinstance(raw_list, list):
                for item in raw_list:
                    parsed = _coerce_span(
                        item,
                        duration_ms=duration_ms,
                        fallback_title_key=title_key,
                        fallback_reason_key=reason_key,
                    )
                    if parsed is None:
                        continue
                    s_ms, e_ms, title, reason, seg_ids = parsed
                    for sub_s, sub_e, sub_ids in _subdivide_window(
                        s_ms,
                        e_ms,
                        thought_units=thought_units,
                        target_min_ms=target_min_ms,
                        target_max_ms=target_max_ms,
                    ):
                        unnec_ratio = _max_unnecessary_overlap(sub_s, sub_e)
                        if unnec_ratio > 0.60:
                            continue
                        raw_seeds.append(
                            (
                                "analysis_moment",
                                sub_s,
                                sub_e,
                                title or f"Key Moment ({sub_s // 1000}s)",
                                reason or "Highlighted in Phase 6 content intelligence.",
                                sub_ids or seg_ids,
                                unnec_ratio >= 0.20,
                            )
                        )

        raw_topics = analysis_payload.get("topics")
        if isinstance(raw_topics, list):
            for item in raw_topics:
                parsed = _coerce_span(
                    item,
                    duration_ms=duration_ms,
                    fallback_title_key="title",
                    fallback_reason_key="summary",
                )
                if parsed is None:
                    continue
                s_ms, e_ms, title, reason, seg_ids = parsed
                for idx, (sub_s, sub_e, sub_ids) in enumerate(
                    _subdivide_window(
                        s_ms,
                        e_ms,
                        thought_units=thought_units,
                        target_min_ms=target_min_ms,
                        target_max_ms=target_max_ms,
                    )
                ):
                    unnec_ratio = _max_unnecessary_overlap(sub_s, sub_e)
                    if unnec_ratio > 0.60:
                        continue
                    topic_label = title or f"Topic Segment ({sub_s // 1000}s)"
                    if idx > 0 and title:
                        topic_label = f"{title} (Part {idx + 1})"
                    raw_seeds.append(
                        (
                            "topic_segment",
                            sub_s,
                            sub_e,
                            topic_label[:200],
                            reason or "Derived from Phase 6 topic segmentation.",
                            sub_ids or seg_ids,
                            unnec_ratio >= 0.20,
                        )
                    )

        source_mode = "analysis_plus_transcript"
        if not raw_seeds:
            warnings.append(
                "Phase 6 analysis yielded no non-redundant candidate windows; supplemented from transcript thought units."
            )
    else:
        source_mode = "transcript_fallback"
        warnings.append(
            "No completed Phase 6 content analysis found; generated clip candidates using transcript thought-unit fallback."
        )

    if len(raw_seeds) < 2:
        needed = max(2, min(max_pool_size - len(raw_seeds), 8))
        fallback_items = _build_transcript_sliding_seeds(
            thought_units,
            ordered,
            duration_ms=duration_ms,
            target_min_ms=target_min_ms,
            target_max_ms=target_max_ms,
            limit=needed,
        )
        for s_ms, e_ms, title, reason, seg_ids in fallback_items:
            raw_seeds.append(("transcript_fallback", s_ms, e_ms, title, reason, seg_ids, False))

    deduped_raw: list[tuple[ClipSourceLiteral, int, int, str, str, list[str], bool]] = []
    seen_intervals: set[tuple[int, int]] = set()
    for entry in raw_seeds:
        interval = (entry[1], entry[2])
        if interval in seen_intervals:
            continue
        seen_intervals.add(interval)
        deduped_raw.append(entry)
        if len(deduped_raw) >= max_pool_size:
            break

    seeds = [
        ClipCandidateSeed(
            candidate_index=idx,
            source_type=src_type,
            raw_start_ms=s_ms,
            raw_end_ms=e_ms,
            title_hint=title,
            seed_reason=reason,
            segment_ids=seg_ids,
            overlaps_unnecessary=overlaps_unnec,
        )
        for idx, (src_type, s_ms, e_ms, title, reason, seg_ids, overlaps_unnec) in enumerate(
            deduped_raw
        )
    ]
    return seeds, source_mode, warnings
