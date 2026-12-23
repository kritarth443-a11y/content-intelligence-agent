from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import re
import unicodedata

from app.editing.schemas import (
    AspectRatio,
    CaptionStyleConfig,
    SubtitleAlignment,
    SubtitleCueItem,
    TrimSegmentSpec,
)

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_ASS_OVERRIDE_BLOCK_RE = re.compile(r"\{[^}]*\}")


@dataclass(frozen=True, slots=True)
class SourceTranscriptCueInput:
    segment_id: str
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None


_INDIC_FONT_RANGES: tuple[tuple[int, int, str], ...] = (
    (0x0900, 0x097F, "Noto Sans Devanagari"),
    (0x0980, 0x09FF, "Noto Sans Bengali"),
    (0x0A80, 0x0AFF, "Noto Sans Gujarati"),
    (0x0B80, 0x0BFF, "Noto Sans Tamil"),
    (0x0C00, 0x0C7F, "Noto Sans Telugu"),
    (0x0C80, 0x0CFF, "Noto Sans Kannada"),
    (0x0D00, 0x0D7F, "Noto Sans Malayalam"),
)
_INDIC_FONT_NAMES: frozenset[str] = frozenset(font for _, _, font in _INDIC_FONT_RANGES)


def detect_indic_font_family(texts: Sequence[str], *, preferred_font: str) -> str:
    """Select an allowlisted Noto Indic font automatically when Indic Unicode codepoints appear."""
    if preferred_font in _INDIC_FONT_NAMES:
        return preferred_font
    for text in texts:
        for ch in text:
            cp = ord(ch)
            for low, high, font in _INDIC_FONT_RANGES:
                if low <= cp <= high:
                    return font
    return preferred_font


def sanitize_subtitle_cue_text(text: str) -> str:
    """Normalize Indic Unicode (NFC) and strip control chars/ASS override braces from cue text."""
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = _CONTROL_CHAR_RE.sub(" ", cleaned)
    cleaned = _ASS_OVERRIDE_BLOCK_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("{", "(").replace("}", ")").replace("\\", " ")
    return " ".join(cleaned.strip().split())


def wrap_caption_lines(
    text: str,
    *,
    max_chars_per_line: int = 28,
    max_lines: int = 2,
    uppercase: bool = False,
) -> list[str]:
    """Word-wrap caption text cleanly into balanced lines within character/line limits."""
    safe = sanitize_subtitle_cue_text(text)
    if uppercase:
        safe = safe.upper()
    if not safe:
        return []

    words = safe.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars_per_line or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
    elif current and len(lines) == max_lines:
        lines[-1] = f"{lines[-1][: max(1, max_chars_per_line - 1)]}…"
    return lines[:max_lines]


def rebase_segments_to_cues(
    segments: Sequence[SourceTranscriptCueInput],
    *,
    clip_start_ms: int,
    clip_end_ms: int,
    concat_segments: Sequence[TrimSegmentSpec] | None = None,
    aspect_ratio: AspectRatio = "9:16",
    max_chars_per_line: int | None = None,
    max_lines: int = 2,
) -> list[SubtitleCueItem]:
    """Rebase Phase 5 transcript segments into clip-relative monotonic non-overlapping cues."""
    windows = (
        list(concat_segments)
        if concat_segments
        else [TrimSegmentSpec(start_ms=clip_start_ms, end_ms=clip_end_ms)]
    )
    default_line_width = 26 if aspect_ratio == "9:16" else (32 if aspect_ratio == "1:1" else 44)
    wrap_width = max_chars_per_line or default_line_width

    cues: list[SubtitleCueItem] = []
    offset_ms = 0
    cue_idx = 0

    for window in windows:
        for seg in segments:
            overlap_start = max(window.start_ms, seg.start_ms)
            overlap_end = min(window.end_ms, seg.end_ms)
            if overlap_end <= overlap_start:
                continue

            rel_start = offset_ms + (overlap_start - window.start_ms)
            rel_end = offset_ms + (overlap_end - window.start_ms)
            if cues and rel_start < cues[-1].end_ms:
                rel_start = cues[-1].end_ms
            if rel_end <= rel_start:
                continue

            wrapped = wrap_caption_lines(
                seg.text,
                max_chars_per_line=wrap_width,
                max_lines=max_lines,
            )
            if not wrapped:
                continue
            cue_idx += 1
            cues.append(
                SubtitleCueItem(
                    id=f"cue-{cue_idx}",
                    start_ms=rel_start,
                    end_ms=rel_end,
                    text="\n".join(wrapped),
                    speaker=seg.speaker,
                )
            )
        offset_ms += window.duration_ms

    return cues


def validate_subtitle_cues(
    cues: Sequence[SubtitleCueItem],
    *,
    clip_duration_ms: int,
) -> list[SubtitleCueItem]:
    """Enforce monotonic non-overlapping cue timestamps inside [0, clip_duration_ms]."""
    validated: list[SubtitleCueItem] = []
    prev_end = 0
    for idx, cue in enumerate(cues):
        clean_text = sanitize_subtitle_cue_text(cue.text)
        if not clean_text:
            raise ValueError(f"Subtitle cue {cue.id!r} at index {idx} has empty text.")
        if cue.start_ms < 0:
            raise ValueError(f"Subtitle cue {cue.id!r} has negative start_ms ({cue.start_ms}).")
        if cue.end_ms <= cue.start_ms:
            raise ValueError(f"Subtitle cue {cue.id!r} must have end_ms > start_ms.")
        if cue.start_ms < prev_end:
            raise ValueError(
                f"Subtitle cue {cue.id!r} ({cue.start_ms}ms) overlaps previous cue ending at {prev_end}ms."
            )
        if cue.end_ms > clip_duration_ms:
            raise ValueError(
                f"Subtitle cue {cue.id!r} end_ms ({cue.end_ms}ms) exceeds clip duration ({clip_duration_ms}ms)."
            )
        prev_end = cue.end_ms
        validated.append(cue.model_copy(update={"text": clean_text}))
    return validated


def format_srt_timestamp(ms: int) -> str:
    safe_ms = max(0, int(ms))
    hours, rem = divmod(safe_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_ass_timestamp(ms: int) -> str:
    safe_ms = max(0, int(ms))
    hours, rem = divmod(safe_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    centiseconds = millis // 10
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def hex_to_ass_color(hex_rgb: str, *, alpha: int = 0) -> str:
    cleaned = hex_rgb.strip().lstrip("#").upper()
    if len(cleaned) != 6:
        raise ValueError(f"Invalid #RRGGBB color: {hex_rgb!r}")
    rr, gg, bb = cleaned[0:2], cleaned[2:4], cleaned[4:6]
    aa = max(0, min(255, int(alpha)))
    return f"&H{aa:02X}{bb}{gg}{rr}"


def serialize_cues_to_srt(
    cues: Sequence[SubtitleCueItem],
    *,
    offset_ms: int = 0,
) -> str:
    """Serialize cues to UTF-8 SRT (`HH:MM:SS,mmm --> HH:MM:SS,mmm`), preserving line wraps cleanly."""
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        start = format_srt_timestamp(cue.start_ms + max(0, offset_ms))
        end = format_srt_timestamp(cue.end_ms + max(0, offset_ms))
        safe_lines = [sanitize_subtitle_cue_text(line) for line in cue.text.splitlines() if line.strip()]
        text_body = "\n".join(safe_lines) or sanitize_subtitle_cue_text(cue.text)
        blocks.append(f"{idx}\n{start} --> {end}\n{text_body}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def _map_ass_alignment(alignment: SubtitleAlignment) -> int:
    if alignment == "top":
        return 8
    if alignment == "middle":
        return 5
    return 2


def serialize_cues_to_ass(
    cues: Sequence[SubtitleCueItem],
    style: CaptionStyleConfig,
    *,
    width: int,
    height: int,
    offset_ms: int = 0,
) -> str:
    """Generate ASS subtitle script with PlayRes scaling, ASS colors, and tag neutralization."""
    primary = hex_to_ass_color(style.primary_color, alpha=0)
    outline = hex_to_ass_color(style.outline_color, alpha=0)
    back = hex_to_ass_color(style.back_color, alpha=128)
    bold_flag = -1 if style.bold else 0
    ass_align = _map_ass_alignment(style.alignment)
    effective_font = detect_indic_font_family(
        [c.text for c in cues],
        preferred_font=style.font_family,
    )

    header = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{effective_font},{style.font_size},{primary},{primary},{outline},{back},"
        f"{bold_flag},0,0,0,100,100,0,0,1,{style.outline_width},{style.shadow},{ass_align},48,48,{style.margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    events: list[str] = []
    shift = max(0, offset_ms)
    for cue in cues:
        wrapped = wrap_caption_lines(
            cue.text,
            max_chars_per_line=style.max_chars_per_line,
            max_lines=style.max_lines,
            uppercase=style.uppercase,
        )
        if not wrapped:
            continue
        ass_text = r"\N".join(wrapped)
        events.append(
            f"Dialogue: 0,{format_ass_timestamp(cue.start_ms + shift)},"
            f"{format_ass_timestamp(cue.end_ms + shift)},Default,,0,0,0,,{ass_text}"
        )

    return "\n".join([*header, *events]) + "\n"
