from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import json
import re
import uuid


@dataclass(frozen=True, slots=True)
class ExportableSegment:
    """Transport-safe transcript segment snapshot for API export formatting."""

    segment_index: int
    start_ms: int
    end_ms: int
    text: str
    language: str | None = None
    avg_logprob: float | None = None
    confidence: float | None = None
    no_speech_prob: float | None = None
    speaker_label: str | None = None


def escape_like_pattern(query: str, escape_char: str = "\\") -> str:
    """Escape SQL LIKE/ILIKE wildcards (\\, %, _) cleanly for parameterized filters."""
    return (
        query.replace(escape_char, escape_char + escape_char)
        .replace("%", escape_char + "%")
        .replace("_", escape_char + "_")
    )


def sanitize_download_filename(raw_title: str, video_id: uuid.UUID, extension: str) -> str:
    """Produce a safe ASCII Content-Disposition attachment filename without header injection."""
    ext = extension.lstrip(".").lower()
    if ext not in {"srt", "txt", "json"}:
        ext = "txt"
    without_ext = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", raw_title.strip())
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", without_ext).strip(".-_")
    if not slug:
        slug = "transcript"
    slug = slug[:48]
    short_id = str(video_id).split("-", 1)[0]
    return f"{slug}-{short_id}.{ext}"


def format_srt_timestamp(ms: int) -> str:
    """Format millisecond offset as SRT timestamp HH:MM:SS,mmm (supports >= 1h durations)."""
    clamped = max(0, int(ms))
    total_seconds, millis = divmod(clamped, 1000)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def serialize_transcript_srt(segments: Sequence[ExportableSegment]) -> str:
    """Render transcript segments as standard UTF-8 SubRip (.srt)."""
    blocks: list[str] = []
    cue = 0
    for seg in segments:
        cleaned = " ".join(seg.text.split())
        if not cleaned:
            continue
        cue += 1
        start_ts = format_srt_timestamp(seg.start_ms)
        end_ts = format_srt_timestamp(max(seg.start_ms, seg.end_ms))
        blocks.append(f"{cue}\n{start_ts} --> {end_ts}\n{cleaned}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def serialize_transcript_txt(
    segments: Sequence[ExportableSegment],
    *,
    include_timestamps: bool = True,
) -> str:
    """Render transcript segments as timestamped readable UTF-8 plain text."""
    lines: list[str] = []
    for seg in segments:
        cleaned = " ".join(seg.text.split())
        if not cleaned:
            continue
        parts: list[str] = []
        if include_timestamps:
            parts.append(f"[{format_srt_timestamp(seg.start_ms)}]")
        if seg.speaker_label:
            parts.append(f"{seg.speaker_label}:")
        prefix = " ".join(parts)
        lines.append(f"{prefix} {cleaned}" if prefix else cleaned)
    return ("\n".join(lines) + "\n") if lines else ""


def serialize_transcript_json(
    *,
    transcript_id: uuid.UUID,
    video_id: uuid.UUID,
    project_id: uuid.UUID,
    provider: str,
    model_name: str,
    language: str | None,
    language_probability: float | None,
    status: str,
    duration_ms: int | None,
    segment_count: int,
    word_count: int,
    warnings: Sequence[str],
    limitation_note: str | None,
    segments: Sequence[ExportableSegment],
) -> str:
    """Render full structured transcript metadata and segments as UTF-8 JSON."""
    payload = {
        "transcript_id": str(transcript_id),
        "video_id": str(video_id),
        "project_id": str(project_id),
        "provider": provider,
        "model_name": model_name,
        "language": language,
        "language_probability": language_probability,
        "status": status,
        "duration_ms": duration_ms,
        "segment_count": segment_count,
        "word_count": word_count,
        "warnings": list(warnings),
        "limitation_note": limitation_note,
        "segments": [
            {
                "segment_index": seg.segment_index,
                "start_ms": seg.start_ms,
                "end_ms": seg.end_ms,
                "text": seg.text,
                "language": seg.language,
                "avg_logprob": seg.avg_logprob,
                "confidence": seg.confidence,
                "no_speech_prob": seg.no_speech_prob,
                "speaker_label": seg.speaker_label,
            }
            for seg in segments
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
