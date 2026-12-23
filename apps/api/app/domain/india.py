from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Literal

CreatorMode = Literal["general", "education", "podcast", "local_business"]
LanguageMode = Literal[
    "auto",
    "english",
    "hindi",
    "hinglish",
    "tamil",
    "telugu",
    "bengali",
    "marathi",
    "kannada",
    "malayalam",
    "gujarati",
]
ScriptStyle = Literal["native", "romanized", "bilingual"]
DisplayCurrency = Literal["USD", "INR"]

CREATOR_MODES: frozenset[str] = frozenset({"general", "education", "podcast", "local_business"})
LANGUAGE_MODES: frozenset[str] = frozenset(
    {
        "auto",
        "english",
        "hindi",
        "hinglish",
        "tamil",
        "telugu",
        "bengali",
        "marathi",
        "kannada",
        "malayalam",
        "gujarati",
    }
)
SCRIPT_STYLES: frozenset[str] = frozenset({"native", "romanized", "bilingual"})
DISPLAY_CURRENCIES: frozenset[str] = frozenset({"USD", "INR"})

_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)
_ASS_BRACE_RE = re.compile(r"\{[^}]*\}")


def convert_usd_to_inr(
    amount_usd: Decimal,
    fx_rate_inr_per_usd: Decimal = Decimal("84.0000"),
) -> Decimal:
    """Convert estimated USD cost to INR using a configurable workspace display rate."""
    if fx_rate_inr_per_usd <= Decimal("0"):
        raise ValueError("fx_rate_inr_per_usd must be strictly positive.")
    return (Decimal(amount_usd) * Decimal(fx_rate_inr_per_usd)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def parse_upload_offset_header(
    *,
    x_upload_offset: str | None = None,
    content_range: str | None = None,
) -> int | None:
    """Parse optional resumable byte offset from X-Upload-Offset or Content-Range headers."""
    if x_upload_offset is not None and x_upload_offset.strip():
        raw = x_upload_offset.strip()
        if not raw.isdigit():
            raise ValueError("X-Upload-Offset must be a non-negative integer byte offset.")
        return int(raw)
    if content_range is not None and content_range.strip():
        match = _CONTENT_RANGE_RE.match(content_range.strip())
        if not match:
            raise ValueError("Content-Range must match 'bytes <start>-<end>/<total|*>'.")
        start, end = int(match.group(1)), int(match.group(2))
        if end < start:
            raise ValueError("Content-Range end byte must be >= start byte.")
        return start
    return None


def _fmt_srt_ts(ms: int) -> str:
    safe = max(0, int(ms))
    hours, rem = divmod(safe, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_subtitle_cues_to_srt(cues: Sequence[dict[str, object]]) -> str:
    """API-side UTF-8 SRT serializer (zero imports from apps/worker)."""
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        start_ms = int(cue.get("start_ms") or 0)
        end_ms = max(start_ms + 1, int(cue.get("end_ms") or start_ms + 1))
        text = _ASS_BRACE_RE.sub(" ", str(cue.get("text") or ""))
        text = text.replace("{", "(").replace("}", ")").strip()
        if not text:
            continue
        blocks.append(f"{idx}\n{_fmt_srt_ts(start_ms)} --> {_fmt_srt_ts(end_ms)}\n{text}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""
