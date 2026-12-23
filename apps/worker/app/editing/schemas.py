from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

AspectRatio = Literal["9:16", "16:9", "1:1"]
BackgroundStyle = Literal["crop_fill", "fit_solid", "fit_blur"]
LogoPlacement = Literal["none", "top_left", "top_right", "bottom_left", "bottom_right"]
ResolutionPreset = Literal["720p", "1080p", "2160p"]
OutputFormat = Literal["mp4", "webm", "mov"]
QualityPreset = Literal["draft", "standard", "high"]
SubtitleAlignment = Literal["bottom", "middle", "top"]
BrandAssetKind = Literal["logo", "intro", "outro"]

ALLOWED_FONT_FAMILIES: tuple[str, ...] = (
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
    "Noto Sans Devanagari",
    "Noto Sans Tamil",
    "Noto Sans Telugu",
    "Noto Sans Bengali",
    "Noto Sans Gujarati",
    "Noto Sans Kannada",
    "Noto Sans Malayalam",
    "Arial",
    "Inter",
)

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

RESOLUTION_DIMENSIONS: dict[tuple[AspectRatio, ResolutionPreset], tuple[int, int]] = {
    ("9:16", "720p"): (720, 1280),
    ("9:16", "1080p"): (1080, 1920),
    ("9:16", "2160p"): (2160, 3840),
    ("16:9", "720p"): (1280, 720),
    ("16:9", "1080p"): (1920, 1080),
    ("16:9", "2160p"): (3840, 2160),
    ("1:1", "720p"): (720, 720),
    ("1:1", "1080p"): (1080, 1080),
    ("1:1", "2160p"): (2160, 2160),
}

# Codec & rate-control guide per container format and quality tier.
ENCODING_PROFILES: dict[tuple[OutputFormat, QualityPreset], dict[str, str | int]] = {
    ("mp4", "draft"): {"vcodec": "libx264", "acodec": "aac", "crf": 28, "preset": "veryfast", "abitrate": "128k"},
    ("mp4", "standard"): {"vcodec": "libx264", "acodec": "aac", "crf": 22, "preset": "medium", "abitrate": "192k"},
    ("mp4", "high"): {"vcodec": "libx264", "acodec": "aac", "crf": 18, "preset": "slow", "abitrate": "256k"},
    ("mov", "draft"): {"vcodec": "libx264", "acodec": "aac", "crf": 28, "preset": "veryfast", "abitrate": "128k"},
    ("mov", "standard"): {"vcodec": "libx264", "acodec": "aac", "crf": 22, "preset": "medium", "abitrate": "192k"},
    ("mov", "high"): {"vcodec": "libx264", "acodec": "aac", "crf": 18, "preset": "slow", "abitrate": "256k"},
    ("webm", "draft"): {"vcodec": "libvpx-vp9", "acodec": "libopus", "crf": 36, "deadline": "realtime", "cpu_used": 4, "abitrate": "96k"},
    ("webm", "standard"): {"vcodec": "libvpx-vp9", "acodec": "libopus", "crf": 30, "deadline": "good", "cpu_used": 2, "abitrate": "128k"},
    ("webm", "high"): {"vcodec": "libvpx-vp9", "acodec": "libopus", "crf": 24, "deadline": "good", "cpu_used": 1, "abitrate": "192k"},
}


def resolve_output_dimensions(
    aspect_ratio: AspectRatio, resolution: ResolutionPreset
) -> tuple[int, int]:
    dims = RESOLUTION_DIMENSIONS[(aspect_ratio, resolution)]
    if dims[0] <= 0 or dims[1] <= 0 or dims[0] % 2 != 0 or dims[1] % 2 != 0:
        raise ValueError(f"Output dimensions must be positive even integers: {dims}")
    return dims


def validate_hex_color(value: str, *, field_name: str = "color") -> str:
    cleaned = value.strip().upper()
    if not HEX_COLOR_RE.match(cleaned):
        raise ValueError(f"{field_name} must be a 6-digit hex color like #FFFFFF; got {value!r}")
    return cleaned


class CaptionStyleConfig(BaseModel):
    font_family: str = Field(default="DejaVu Sans")
    font_size: int = Field(default=54, ge=16, le=120)
    bold: bool = True
    uppercase: bool = False
    primary_color: str = Field(default="#FFFFFF")
    outline_color: str = Field(default="#000000")
    back_color: str = Field(default="#09090B")
    outline_width: int = Field(default=3, ge=0, le=10)
    shadow: int = Field(default=1, ge=0, le=6)
    alignment: SubtitleAlignment = "bottom"
    margin_v: int = Field(default=140, ge=10, le=600)
    max_chars_per_line: int = Field(default=28, ge=12, le=80)
    max_lines: int = Field(default=2, ge=1, le=4)

    @field_validator("font_family")
    @classmethod
    def _validate_font(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned not in ALLOWED_FONT_FAMILIES:
            raise ValueError(
                f"Font family {value!r} is not allowlisted. Allowed: {list(ALLOWED_FONT_FAMILIES)}"
            )
        return cleaned

    @field_validator("primary_color", "outline_color", "back_color")
    @classmethod
    def _validate_colors(cls, value: str, info) -> str:  # type: ignore[no-untyped-def]
        return validate_hex_color(value, field_name=info.field_name)


class EffectiveTemplateConfig(BaseModel):
    name: str = Field(default="Custom Export", min_length=1, max_length=120)
    aspect_ratio: AspectRatio = "9:16"
    background_style: BackgroundStyle = "crop_fill"
    background_color: str = Field(default="#09090B")
    caption_style: CaptionStyleConfig = Field(default_factory=CaptionStyleConfig)
    logo_placement: LogoPlacement = "none"
    logo_opacity: float = Field(default=0.85, ge=0.1, le=1.0)
    logo_scale_pct: int = Field(default=14, ge=5, le=35)
    logo_margin_px: int = Field(default=24, ge=0, le=200)
    audio_normalize: bool = True
    audio_fade_ms: int = Field(default=150, ge=0, le=5000)

    @field_validator("background_color")
    @classmethod
    def _validate_bg(cls, value: str) -> str:
        return validate_hex_color(value, field_name="background_color")


class TrimSegmentSpec(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_bounds(self) -> TrimSegmentSpec:
        if self.end_ms <= self.start_ms:
            raise ValueError("Segment end_ms must be strictly greater than start_ms.")
        return self

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


class SubtitleCueItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=500)
    speaker: str | None = Field(default=None, max_length=80)

    @field_validator("text")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Subtitle cue text must not be empty.")
        return cleaned

    @model_validator(mode="after")
    def _check_bounds(self) -> SubtitleCueItem:
        if self.end_ms <= self.start_ms:
            raise ValueError("Subtitle cue end_ms must be greater than start_ms.")
        return self


class QualityCheckItem(BaseModel):
    name: Literal[
        "file_integrity",
        "timestamps_and_duration",
        "av_sync",
        "subtitle_timing",
        "aspect_ratio_and_dimensions",
        "encoding_quality",
    ]
    status: Literal["pass", "warn", "fail"]
    expected: str
    actual: str
    message: str


class ExportQualityReport(BaseModel):
    passed: bool
    checks: list[QualityCheckItem]
    warnings: list[str] = Field(default_factory=list)
    failed_reasons: list[str] = Field(default_factory=list)
