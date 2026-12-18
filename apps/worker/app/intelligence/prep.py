from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import re
from typing import Literal

_FILLER_PATTERN = re.compile(r"\b(?:um+|uh+|er+|ah+)\b[,.\s]*", flags=re.IGNORECASE)
_MULTI_SPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class RawTranscriptSegmentInput:
    """Immutable snapshot of a Phase 5 TranscriptSegment row entering Phase 6."""

    segment_id: str
    segment_index: int
    start_ms: int
    end_ms: int
    text: str
    speaker_label: str | None = None
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class NormalizedThoughtUnit:
    """Coherent utterance group preserving both untouched raw_text and normalized clean_text."""

    unit_index: int
    segment_ids: tuple[str, ...]
    start_ms: int
    end_ms: int
    raw_text: str
    clean_text: str
    speaker_label: str | None = None


@dataclass(frozen=True, slots=True)
class TranscriptChunkSpec:
    """Timestamp-retaining context window passed cleanly to single-pass or map LLM calls."""

    chunk_index: int
    total_chunks: int
    thought_units: tuple[NormalizedThoughtUnit, ...]
    segment_ids: tuple[str, ...]
    start_ms: int
    end_ms: int
    char_count: int
    estimated_tokens: int


@dataclass(frozen=True, slots=True)
class PreparedTranscriptPlan:
    """Complete transcript preparation plan separating single-pass vs map-reduce workflows."""

    mode: Literal["single_pass", "map_reduce"]
    units: tuple[NormalizedThoughtUnit, ...]
    chunks: tuple[TranscriptChunkSpec, ...]
    total_segments: int
    duration_ms: int
    input_transcript_hash: str


def normalize_utterance_text(raw_text: str, *, strip_fillers: bool = False) -> str:
    """Produce cleaned context text while keeping caller's original raw_text untouched."""
    cleaned = _MULTI_SPACE.sub(" ", raw_text).strip()
    if strip_fillers and cleaned:
        candidate = _MULTI_SPACE.sub(" ", _FILLER_PATTERN.sub(" ", cleaned)).strip(" ,")
        if candidate:
            cleaned = candidate
    return cleaned


def estimate_tokens(char_count: int) -> int:
    """Conservative ~4 chars/token estimator for window sizing."""
    return max(1, (max(0, char_count) + 3) // 4)


def compute_transcript_hash(segments: Sequence[RawTranscriptSegmentInput]) -> str:
    """Deterministic SHA256 cache key computed over ordered raw segments."""
    digest = hashlib.sha256()
    ordered = sorted(segments, key=lambda s: (s.segment_index, s.start_ms))
    for seg in ordered:
        line = f"{seg.segment_id}|{seg.segment_index}|{seg.start_ms}|{seg.end_ms}|{seg.text}\n"
        digest.update(line.encode("utf-8"))
    return digest.hexdigest()


def group_into_thought_units(
    segments: Sequence[RawTranscriptSegmentInput],
    *,
    max_gap_ms: int = 1200,
    max_unit_chars: int = 600,
    strip_fillers: bool = False,
) -> tuple[NormalizedThoughtUnit, ...]:
    """Merge adjacent same-speaker utterances without losing segment IDs or boundaries."""
    ordered = sorted(segments, key=lambda s: (s.segment_index, s.start_ms))
    units: list[NormalizedThoughtUnit] = []

    buf_ids: list[str] = []
    buf_raw: list[str] = []
    buf_clean: list[str] = []
    buf_start = 0
    buf_end = 0
    buf_speaker: str | None = None
    buf_len = 0

    def _flush() -> None:
        nonlocal buf_ids, buf_raw, buf_clean, buf_len
        if not buf_ids:
            return
        units.append(
            NormalizedThoughtUnit(
                unit_index=len(units),
                segment_ids=tuple(buf_ids),
                start_ms=buf_start,
                end_ms=buf_end,
                raw_text=" ".join(buf_raw),
                clean_text=" ".join(part for part in buf_clean if part),
                speaker_label=buf_speaker,
            )
        )
        buf_ids = []
        buf_raw = []
        buf_clean = []
        buf_len = 0

    for seg in ordered:
        raw = seg.text
        clean = normalize_utterance_text(raw, strip_fillers=strip_fillers)
        if not raw.strip() and not clean:
            continue

        gap_ms = seg.start_ms - buf_end
        projected_len = buf_len + len(clean) + (1 if buf_clean else 0)
        can_merge = (
            bool(buf_ids)
            and seg.speaker_label == buf_speaker
            and gap_ms <= max_gap_ms
            and projected_len <= max_unit_chars
        )

        if not can_merge:
            _flush()
            buf_start = max(0, seg.start_ms)
            buf_speaker = seg.speaker_label

        buf_ids.append(seg.segment_id)
        buf_raw.append(raw.strip())
        buf_clean.append(clean or raw.strip())
        buf_end = max(buf_start, seg.end_ms)
        buf_len = sum(len(x) for x in buf_clean) + max(0, len(buf_clean) - 1)

    _flush()
    return tuple(units)


def build_transcript_plan(
    segments: Sequence[RawTranscriptSegmentInput],
    *,
    max_chunk_chars: int = 8000,
    overlap_units: int = 2,
    max_gap_ms: int = 1200,
    max_unit_chars: int = 600,
    strip_fillers: bool = False,
) -> PreparedTranscriptPlan:
    """Group segments into thought units and chunk deterministically for single-pass or map-reduce."""
    if max_chunk_chars < 100:
        raise ValueError("max_chunk_chars must be at least 100.")
    if overlap_units < 0:
        raise ValueError("overlap_units cannot be negative.")

    transcript_hash = compute_transcript_hash(segments)
    units = group_into_thought_units(
        segments,
        max_gap_ms=max_gap_ms,
        max_unit_chars=max_unit_chars,
        strip_fillers=strip_fillers,
    )
    duration_ms = max((max(0, s.end_ms) for s in segments), default=0)

    if not units:
        return PreparedTranscriptPlan(
            mode="single_pass",
            units=(),
            chunks=(),
            total_segments=len(segments),
            duration_ms=duration_ms,
            input_transcript_hash=transcript_hash,
        )

    raw_chunks: list[list[NormalizedThoughtUnit]] = []
    idx = 0
    total_units = len(units)
    while idx < total_units:
        current: list[NormalizedThoughtUnit] = []
        current_chars = 0
        cursor = idx

        while cursor < total_units:
            unit = units[cursor]
            unit_chars = len(unit.clean_text) + 32
            if current and current_chars + unit_chars > max_chunk_chars:
                break
            current.append(unit)
            current_chars += unit_chars
            cursor += 1

        raw_chunks.append(current)
        if cursor >= total_units:
            break

        # Advance by at least 1 unit so infinite loops are impossible even on tiny budgets.
        step_back = min(overlap_units, max(0, len(current) - 1))
        next_idx = cursor - step_back
        idx = next_idx if next_idx > idx else cursor

    total_chunks = len(raw_chunks)
    chunk_specs: list[TranscriptChunkSpec] = []
    for c_idx, chunk_units in enumerate(raw_chunks):
        seg_ids = tuple(sid for u in chunk_units for sid in u.segment_ids)
        c_chars = sum(len(u.clean_text) for u in chunk_units)
        chunk_specs.append(
            TranscriptChunkSpec(
                chunk_index=c_idx,
                total_chunks=total_chunks,
                thought_units=tuple(chunk_units),
                segment_ids=seg_ids,
                start_ms=chunk_units[0].start_ms,
                end_ms=max(u.end_ms for u in chunk_units),
                char_count=c_chars,
                estimated_tokens=estimate_tokens(c_chars),
            )
        )

    return PreparedTranscriptPlan(
        mode="single_pass" if total_chunks == 1 else "map_reduce",
        units=units,
        chunks=tuple(chunk_specs),
        total_segments=len(segments),
        duration_ms=duration_ms,
        input_transcript_hash=transcript_hash,
    )
