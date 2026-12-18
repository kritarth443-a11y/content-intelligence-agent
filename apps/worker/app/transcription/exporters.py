from __future__ import annotations

from collections.abc import Sequence
import json

from app.transcription.base import TranscriptionResult, TranscriptSegmentData


def format_srt_timestamp(ms: int) -> str:
    """Format millisecond offset as SRT timestamp HH:MM:SS,mmm (supports multi-hour audio)."""
    clamped = max(0, int(ms))
    total_seconds, millis = divmod(clamped, 1000)
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def export_transcript_srt(segments: Sequence[TranscriptSegmentData]) -> str:
    """Serialize ordered transcript segments into standard UTF-8 SubRip (.srt) text."""
    blocks: list[str] = []
    cue_number = 0
    for seg in segments:
        cleaned = " ".join(seg.text.split())
        if not cleaned:
            continue
        cue_number += 1
        start_ts = format_srt_timestamp(seg.start_ms)
        end_ts = format_srt_timestamp(max(seg.start_ms, seg.end_ms))
        blocks.append(f"{cue_number}\n{start_ts} --> {end_ts}\n{cleaned}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def export_transcript_txt(
    segments: Sequence[TranscriptSegmentData],
    *,
    include_timestamps: bool = True,
) -> str:
    """Serialize ordered transcript segments into readable plain text."""
    lines: list[str] = []
    for seg in segments:
        cleaned = " ".join(seg.text.split())
        if not cleaned:
            continue
        prefix_parts: list[str] = []
        if include_timestamps:
            prefix_parts.append(f"[{format_srt_timestamp(seg.start_ms)}]")
        if seg.speaker_label:
            prefix_parts.append(f"{seg.speaker_label}:")
        prefix = " ".join(prefix_parts)
        lines.append(f"{prefix} {cleaned}" if prefix else cleaned)
    return ("\n".join(lines) + "\n") if lines else ""


def export_transcript_json(result: TranscriptionResult) -> str:
    """Serialize TranscriptionResult into structured UTF-8 JSON."""
    payload = {
        "provider": result.provider,
        "model_name": result.model_name,
        "language": result.language,
        "language_probability": result.language_probability,
        "duration_ms": result.duration_ms,
        "segment_count": len(result.segments),
        "warnings": list(result.warnings),
        "limitation_notes": result.limitation_notes,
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
            for seg in result.segments
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
