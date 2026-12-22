from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
import uuid

from app.domain.ingestion import BrandAssetType, ExportAspectRatio, ExportResolution
from app.domain.validation import UploadValidationError, validate_video_magic_bytes

ALLOWED_FONT_FAMILIES: tuple[str, ...] = (
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
    "Arial",
    "Inter",
)

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_ASS_OVERRIDE_BLOCK_RE = re.compile(r"\{[^}]*\}")
_RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

MAX_LOGO_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB
MAX_BUMPER_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB

ALLOWED_LOGO_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
ALLOWED_BUMPER_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".webm"})

LOGO_MIME_BY_EXT: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

BUMPER_MIME_BY_EXT: dict[str, str] = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}

RESOLUTION_DIMENSIONS: dict[tuple[str, str], tuple[int, int]] = {
    (ExportAspectRatio.VERTICAL_9_16.value, ExportResolution.R720P.value): (720, 1280),
    (ExportAspectRatio.VERTICAL_9_16.value, ExportResolution.R1080P.value): (1080, 1920),
    (ExportAspectRatio.VERTICAL_9_16.value, ExportResolution.R2160P.value): (2160, 3840),
    (ExportAspectRatio.LANDSCAPE_16_9.value, ExportResolution.R720P.value): (1280, 720),
    (ExportAspectRatio.LANDSCAPE_16_9.value, ExportResolution.R1080P.value): (1920, 1080),
    (ExportAspectRatio.LANDSCAPE_16_9.value, ExportResolution.R2160P.value): (3840, 2160),
    (ExportAspectRatio.SQUARE_1_1.value, ExportResolution.R720P.value): (720, 720),
    (ExportAspectRatio.SQUARE_1_1.value, ExportResolution.R1080P.value): (1080, 1080),
    (ExportAspectRatio.SQUARE_1_1.value, ExportResolution.R2160P.value): (2160, 2160),
}

NON_RETRYABLE_EXPORT_ERROR_CODES: frozenset[str] = frozenset(
    {
        "clip_not_approved",
        "clip_candidate_not_found",
        "export_job_not_found",
        "missing_asset",
        "missing_source_file",
        "corrupt_media",
        "unsupported_codec",
        "invalid_storage_key",
        "subtitle_timing_error",
        "filtergraph_error",
    }
)


class RangeNotSatisfiableError(ValueError):
    """Raised when an HTTP Range header cannot be satisfied for a stored file."""

    def __init__(self, total_size: int, message: str = "Requested byte range is not satisfiable.") -> None:
        super().__init__(message)
        self.total_size = total_size
        self.message = message


@dataclass(frozen=True, slots=True)
class SystemTemplatePresetSpec:
    id: uuid.UUID
    name: str
    description: str
    aspect_ratio: str
    background_style: str
    background_color: str
    caption_style: dict[str, object]
    logo_placement: str = "none"
    logo_opacity: float = 0.85
    logo_scale_pct: int = 14
    logo_margin_px: int = 24
    audio_normalize: bool = True
    audio_fade_ms: int = 150


SYSTEM_TEMPLATE_PRESETS: tuple[SystemTemplatePresetSpec, ...] = (
    SystemTemplatePresetSpec(
        id=uuid.UUID("00000000-0000-4000-9000-000000000001"),
        name="Clean Vertical Minimal (9:16)",
        description="Centered 9:16 crop with clean readable captions and normalized audio.",
        aspect_ratio="9:16",
        background_style="crop_fill",
        background_color="#09090B",
        caption_style={
            "font_family": "DejaVu Sans",
            "font_size": 52,
            "bold": True,
            "uppercase": False,
            "primary_color": "#FFFFFF",
            "outline_color": "#000000",
            "back_color": "#09090B",
            "outline_width": 3,
            "shadow": 1,
            "alignment": "bottom",
            "margin_v": 160,
            "max_chars_per_line": 26,
            "max_lines": 2,
        },
        audio_normalize=True,
        audio_fade_ms=150,
    ),
    SystemTemplatePresetSpec(
        id=uuid.UUID("00000000-0000-4000-9000-000000000002"),
        name="High-Contrast Shorts (9:16)",
        description="Blurred vertical background preserving full horizontal frame plus bold uppercase subtitles.",
        aspect_ratio="9:16",
        background_style="fit_blur",
        background_color="#09090B",
        caption_style={
            "font_family": "Liberation Sans",
            "font_size": 58,
            "bold": True,
            "uppercase": True,
            "primary_color": "#FACC15",
            "outline_color": "#000000",
            "back_color": "#09090B",
            "outline_width": 4,
            "shadow": 2,
            "alignment": "bottom",
            "margin_v": 180,
            "max_chars_per_line": 22,
            "max_lines": 2,
        },
        audio_normalize=True,
        audio_fade_ms=150,
    ),
    SystemTemplatePresetSpec(
        id=uuid.UUID("00000000-0000-4000-9000-000000000003"),
        name="Landscape Explainer (16:9)",
        description="Crisp 16:9 widescreen format with subtle bottom subtitles for YouTube.",
        aspect_ratio="16:9",
        background_style="fit_solid",
        background_color="#09090B",
        caption_style={
            "font_family": "Noto Sans",
            "font_size": 44,
            "bold": True,
            "uppercase": False,
            "primary_color": "#FFFFFF",
            "outline_color": "#111827",
            "back_color": "#09090B",
            "outline_width": 3,
            "shadow": 1,
            "alignment": "bottom",
            "margin_v": 72,
            "max_chars_per_line": 44,
            "max_lines": 2,
        },
        audio_normalize=True,
        audio_fade_ms=120,
    ),
    SystemTemplatePresetSpec(
        id=uuid.UUID("00000000-0000-4000-9000-000000000004"),
        name="Square Social Card (1:1)",
        description="1:1 feed-optimized framing with soft blurred pillars and readable captions.",
        aspect_ratio="1:1",
        background_style="fit_blur",
        background_color="#09090B",
        caption_style={
            "font_family": "Inter",
            "font_size": 48,
            "bold": True,
            "uppercase": False,
            "primary_color": "#FFFFFF",
            "outline_color": "#000000",
            "back_color": "#09090B",
            "outline_width": 3,
            "shadow": 1,
            "alignment": "bottom",
            "margin_v": 96,
            "max_chars_per_line": 32,
            "max_lines": 2,
        },
        audio_normalize=True,
        audio_fade_ms=150,
    ),
)

_SYSTEM_PRESET_BY_ID: dict[uuid.UUID, SystemTemplatePresetSpec] = {
    preset.id: preset for preset in SYSTEM_TEMPLATE_PRESETS
}


def get_system_template_preset(template_id: uuid.UUID) -> SystemTemplatePresetSpec | None:
    return _SYSTEM_PRESET_BY_ID.get(template_id)


def validate_hex_color(value: str, *, field_name: str = "color") -> str:
    cleaned = value.strip().upper()
    if not HEX_COLOR_RE.match(cleaned):
        raise ValueError(f"{field_name} must be a 6-digit hex color like #FFFFFF; got {value!r}")
    return cleaned


def validate_font_family(value: str) -> str:
    cleaned = value.strip()
    if cleaned not in ALLOWED_FONT_FAMILIES:
        raise ValueError(
            f"Font family {value!r} is not allowlisted. Allowed: {list(ALLOWED_FONT_FAMILIES)}"
        )
    return cleaned


def validate_brand_asset_upload(
    *,
    asset_type: BrandAssetType,
    filename: str,
    content_type: str | None,
    header_bytes: bytes,
    total_size_bytes: int,
) -> tuple[str, str]:
    """Validate extension, MIME type, size limit, and magic bytes for a creator brand asset."""
    clean_name = PurePosixPath(filename.replace("\\", "/")).name
    ext = PurePosixPath(clean_name).suffix.lower()
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()

    if asset_type == BrandAssetType.LOGO:
        if ext not in ALLOWED_LOGO_EXTENSIONS:
            raise UploadValidationError(
                code="unsupported_brand_asset_extension",
                message=f"Unsupported logo extension {ext or 'none'}. Allowed: {sorted(ALLOWED_LOGO_EXTENSIONS)}.",
                status_code=422,
            )
        if total_size_bytes <= 0:
            raise UploadValidationError(
                code="empty_upload",
                message="Uploaded brand asset cannot be empty.",
                status_code=422,
            )
        if total_size_bytes > MAX_LOGO_UPLOAD_BYTES:
            raise UploadValidationError(
                code="upload_too_large",
                message=f"Logo exceeds maximum size of {MAX_LOGO_UPLOAD_BYTES} bytes.",
                status_code=413,
            )
        if normalized_mime and normalized_mime != "application/octet-stream":
            if normalized_mime not in LOGO_MIME_BY_EXT.values():
                raise UploadValidationError(
                    code="unsupported_mime_type",
                    message=f"Unsupported image MIME type {normalized_mime!r}.",
                    status_code=422,
                )
        validate_image_magic_bytes(header_bytes, ext)
        resolved_mime = (
            normalized_mime if normalized_mime in LOGO_MIME_BY_EXT.values() else LOGO_MIME_BY_EXT[ext]
        )
        return ext, resolved_mime

    # Intro / Outro bumper videos
    if ext not in ALLOWED_BUMPER_EXTENSIONS:
        raise UploadValidationError(
            code="unsupported_brand_asset_extension",
            message=f"Unsupported {asset_type.value} extension {ext or 'none'}. Allowed: {sorted(ALLOWED_BUMPER_EXTENSIONS)}.",
            status_code=422,
        )
    if total_size_bytes <= 0:
        raise UploadValidationError(
            code="empty_upload",
            message="Uploaded bumper clip cannot be empty.",
            status_code=422,
        )
    if total_size_bytes > MAX_BUMPER_UPLOAD_BYTES:
        raise UploadValidationError(
            code="upload_too_large",
            message=f"Bumper video exceeds maximum size of {MAX_BUMPER_UPLOAD_BYTES} bytes.",
            status_code=413,
        )
    if normalized_mime and normalized_mime != "application/octet-stream":
        if normalized_mime not in BUMPER_MIME_BY_EXT.values():
            raise UploadValidationError(
                code="unsupported_mime_type",
                message=f"Unsupported bumper MIME type {normalized_mime!r}.",
                status_code=422,
            )
    validate_video_magic_bytes(header_bytes, ext)
    resolved_mime = (
        normalized_mime if normalized_mime in BUMPER_MIME_BY_EXT.values() else BUMPER_MIME_BY_EXT[ext]
    )
    return ext, resolved_mime


def validate_image_magic_bytes(header: bytes, extension: str) -> None:
    ext = extension.lower()
    if ext == ".png":
        if not header.startswith(b"\x89PNG\r\n\x1a\n"):
            raise UploadValidationError(
                code="invalid_magic_bytes",
                message="File header does not match a valid PNG signature.",
                status_code=422,
            )
        return
    if ext in {".jpg", ".jpeg"}:
        if len(header) < 3 or not header.startswith(b"\xff\xd8\xff"):
            raise UploadValidationError(
                code="invalid_magic_bytes",
                message="File header does not match a valid JPEG signature.",
                status_code=422,
            )
        return
    if ext == ".webp":
        if len(header) < 12 or header[0:4] != b"RIFF" or header[8:12] != b"WEBP":
            raise UploadValidationError(
                code="invalid_magic_bytes",
                message="File header does not match a valid WebP signature.",
                status_code=422,
            )
        return
    raise UploadValidationError(
        code="unsupported_brand_asset_extension",
        message=f"Unsupported image extension {extension!r}.",
        status_code=422,
    )


def sanitize_subtitle_cue_text(text: str) -> str:
    cleaned = _CONTROL_CHAR_RE.sub(" ", text)
    cleaned = _ASS_OVERRIDE_BLOCK_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("{", "(").replace("}", ")").replace("\\", " ")
    return " ".join(cleaned.strip().split())


def wrap_caption_lines(
    text: str,
    *,
    max_chars_per_line: int = 28,
    max_lines: int = 2,
) -> list[str]:
    safe = sanitize_subtitle_cue_text(text)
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


def rebase_transcript_segments_to_cues(
    segments: Sequence[dict[str, object]],
    *,
    clip_start_ms: int,
    clip_end_ms: int,
    concat_segments: Sequence[dict[str, int]] | None = None,
    max_chars_per_line: int = 28,
    max_lines: int = 2,
) -> list[dict[str, object]]:
    """Rebase absolute transcript segments into clip-relative monotonic non-overlapping cues."""
    windows = (
        [{"start_ms": int(s["start_ms"]), "end_ms": int(s["end_ms"])} for s in concat_segments]
        if concat_segments
        else [{"start_ms": clip_start_ms, "end_ms": clip_end_ms}]
    )
    cues: list[dict[str, object]] = []
    offset_ms = 0
    cue_idx = 0

    for win in windows:
        w_start = win["start_ms"]
        w_end = win["end_ms"]
        for seg in segments:
            s_start = int(seg["start_ms"])
            s_end = int(seg["end_ms"])
            overlap_start = max(w_start, s_start)
            overlap_end = min(w_end, s_end)
            if overlap_end <= overlap_start:
                continue

            rel_start = offset_ms + (overlap_start - w_start)
            rel_end = offset_ms + (overlap_end - w_start)
            if cues and rel_start < int(cues[-1]["end_ms"]):
                rel_start = int(cues[-1]["end_ms"])
            if rel_end <= rel_start:
                continue

            wrapped = wrap_caption_lines(
                str(seg.get("text", "")),
                max_chars_per_line=max_chars_per_line,
                max_lines=max_lines,
            )
            if not wrapped:
                continue
            cue_idx += 1
            cues.append(
                {
                    "id": f"cue-{cue_idx}",
                    "start_ms": rel_start,
                    "end_ms": rel_end,
                    "text": "\n".join(wrapped),
                    "speaker": seg.get("speaker"),
                }
            )
        offset_ms += max(0, w_end - w_start)
    return cues


def validate_subtitle_cues(
    cues: Sequence[dict[str, object]],
    *,
    clip_duration_ms: int,
) -> list[dict[str, object]]:
    """Enforce monotonic non-overlapping cue bounds within [0, clip_duration_ms] and sanitize text."""
    validated: list[dict[str, object]] = []
    prev_end = 0
    for idx, cue in enumerate(cues):
        cue_id = str(cue.get("id") or f"cue-{idx + 1}").strip()
        start_ms = int(cue["start_ms"])
        end_ms = int(cue["end_ms"])
        raw_lines = str(cue.get("text", "")).splitlines() or [str(cue.get("text", ""))]
        cleaned_lines = [sanitize_subtitle_cue_text(line) for line in raw_lines]
        cleaned_lines = [line for line in cleaned_lines if line]
        if not cleaned_lines:
            raise ValueError(f"Subtitle cue {cue_id!r} has empty text.")
        if start_ms < 0:
            raise ValueError(f"Subtitle cue {cue_id!r} has negative start_ms.")
        if end_ms <= start_ms:
            raise ValueError(f"Subtitle cue {cue_id!r} must have end_ms > start_ms.")
        if start_ms < prev_end:
            raise ValueError(
                f"Subtitle cue {cue_id!r} ({start_ms}ms) overlaps previous cue ending at {prev_end}ms."
            )
        if end_ms > clip_duration_ms:
            raise ValueError(
                f"Subtitle cue {cue_id!r} end_ms ({end_ms}ms) exceeds clip duration ({clip_duration_ms}ms)."
            )
        prev_end = end_ms
        validated.append(
            {
                "id": cue_id,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "text": "\n".join(cleaned_lines),
                "speaker": str(cue["speaker"]).strip() if cue.get("speaker") else None,
            }
        )
    return validated


def format_srt_timestamp(ms: int) -> str:
    safe_ms = max(0, int(ms))
    hours, rem = divmod(safe_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def render_srt_document(cues: Sequence[dict[str, object]]) -> str:
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        start_ts = format_srt_timestamp(int(cue["start_ms"]))
        end_ts = format_srt_timestamp(int(cue["end_ms"]))
        lines = [sanitize_subtitle_cue_text(line) for line in str(cue["text"]).splitlines()]
        body = "\n".join(line for line in lines if line)
        if not body:
            continue
        blocks.append(f"{idx}\n{start_ts} --> {end_ts}\n{body}")
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def parse_http_range_header(range_header: str, total_size: int) -> tuple[int, int]:
    """Parse a single HTTP byte range (RFC 9110) or raise RangeNotSatisfiableError (416)."""
    if total_size <= 0:
        raise RangeNotSatisfiableError(total_size, "Cannot serve byte range for an empty file.")

    cleaned = range_header.strip()
    if "," in cleaned:
        raise RangeNotSatisfiableError(total_size, "Multi-part byte ranges are not supported.")
    match = _RANGE_HEADER_RE.match(cleaned)
    if match is None:
        raise RangeNotSatisfiableError(total_size, "Malformed Range header.")

    raw_start, raw_end = match.group(1), match.group(2)
    if not raw_start and not raw_end:
        raise RangeNotSatisfiableError(total_size, "Empty byte range specifier.")

    if not raw_start:
        # Suffix range: bytes=-N
        suffix_len = int(raw_end)
        if suffix_len <= 0:
            raise RangeNotSatisfiableError(total_size, "Suffix range length must be positive.")
        start = max(0, total_size - suffix_len)
        end = total_size - 1
        return start, end

    start = int(raw_start)
    if start >= total_size:
        raise RangeNotSatisfiableError(total_size, "Requested range start exceeds file length.")
    end = int(raw_end) if raw_end else (total_size - 1)
    if end < start:
        raise RangeNotSatisfiableError(total_size, "Requested range end is before start.")
    end = min(end, total_size - 1)
    return start, end


def sanitize_download_filename(raw_title: str | None, *, fallback_id: uuid.UUID, extension: str) -> str:
    ext = extension if extension.startswith(".") else f".{extension}"
    ext = re.sub(r"[^a-zA-Z0-9.]", "", ext.lower()) or ".mp4"
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", (raw_title or "").strip()).strip("-._")
    if not base:
        base = f"clip-{str(fallback_id)[:8]}"
    base = base[:64]
    return f"{base}{ext}"
