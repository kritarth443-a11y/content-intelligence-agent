from __future__ import annotations

from dataclasses import dataclass
import uuid

from app.editing.schemas import CaptionStyleConfig, EffectiveTemplateConfig


@dataclass(frozen=True, slots=True)
class SystemTemplatePreset:
    id: uuid.UUID
    name: str
    description: str
    config: EffectiveTemplateConfig


SYSTEM_TEMPLATE_PRESETS: tuple[SystemTemplatePreset, ...] = (
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000001"),
        name="Clean Vertical Minimal (9:16)",
        description="Centered 9:16 crop with clean readable captions and normalized audio.",
        config=EffectiveTemplateConfig(
            name="Clean Vertical Minimal (9:16)",
            aspect_ratio="9:16",
            background_style="crop_fill",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="DejaVu Sans",
                font_size=52,
                bold=True,
                uppercase=False,
                primary_color="#FFFFFF",
                outline_color="#000000",
                back_color="#09090B",
                outline_width=3,
                shadow=1,
                alignment="bottom",
                margin_v=160,
                max_chars_per_line=26,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=150,
        ),
    ),
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000002"),
        name="High-Contrast Shorts (9:16)",
        description="Blurred vertical background preserving full horizontal frame plus bold uppercase subtitles.",
        config=EffectiveTemplateConfig(
            name="High-Contrast Shorts (9:16)",
            aspect_ratio="9:16",
            background_style="fit_blur",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="Liberation Sans",
                font_size=58,
                bold=True,
                uppercase=True,
                primary_color="#FACC15",
                outline_color="#000000",
                back_color="#09090B",
                outline_width=4,
                shadow=2,
                alignment="bottom",
                margin_v=180,
                max_chars_per_line=22,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=150,
        ),
    ),
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000003"),
        name="Landscape Explainer (16:9)",
        description="Crisp 16:9 widescreen format with subtle bottom subtitles for YouTube.",
        config=EffectiveTemplateConfig(
            name="Landscape Explainer (16:9)",
            aspect_ratio="16:9",
            background_style="fit_solid",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="Noto Sans",
                font_size=44,
                bold=True,
                uppercase=False,
                primary_color="#FFFFFF",
                outline_color="#111827",
                back_color="#09090B",
                outline_width=3,
                shadow=1,
                alignment="bottom",
                margin_v=72,
                max_chars_per_line=44,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=120,
        ),
    ),
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000004"),
        name="Square Social Card (1:1)",
        description="1:1 feed-optimized framing with soft blurred pillars and readable captions.",
        config=EffectiveTemplateConfig(
            name="Square Social Card (1:1)",
            aspect_ratio="1:1",
            background_style="fit_blur",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="Inter",
                font_size=48,
                bold=True,
                uppercase=False,
                primary_color="#FFFFFF",
                outline_color="#000000",
                back_color="#09090B",
                outline_width=3,
                shadow=1,
                alignment="bottom",
                margin_v=96,
                max_chars_per_line=32,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=150,
        ),
    ),
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000005"),
        name="Hinglish Bold Reels (9:16)",
        description="High-contrast 9:16 Shorts/Reels preset with Indic-safe Noto Sans Devanagari fallback and safe bottom margins.",
        config=EffectiveTemplateConfig(
            name="Hinglish Bold Reels (9:16)",
            aspect_ratio="9:16",
            background_style="crop_fill",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="Noto Sans Devanagari",
                font_size=56,
                bold=True,
                uppercase=False,
                primary_color="#FDE047",
                outline_color="#000000",
                back_color="#09090B",
                outline_width=4,
                shadow=2,
                alignment="bottom",
                margin_v=190,
                max_chars_per_line=24,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=150,
        ),
    ),
    SystemTemplatePreset(
        id=uuid.UUID("00000000-0000-4000-9000-000000000006"),
        name="EdTech Clean Explainer (16:9)",
        description="Clean 16:9 teaching layout keeping top whiteboard/formula area unobstructed with readable bottom subtitles.",
        config=EffectiveTemplateConfig(
            name="EdTech Clean Explainer (16:9)",
            aspect_ratio="16:9",
            background_style="fit_solid",
            background_color="#09090B",
            caption_style=CaptionStyleConfig(
                font_family="Noto Sans Devanagari",
                font_size=42,
                bold=True,
                uppercase=False,
                primary_color="#FFFFFF",
                outline_color="#0F172A",
                back_color="#09090B",
                outline_width=3,
                shadow=1,
                alignment="bottom",
                margin_v=56,
                max_chars_per_line=46,
                max_lines=2,
            ),
            logo_placement="none",
            audio_normalize=True,
            audio_fade_ms=120,
        ),
    ),
)

_SYSTEM_BY_ID = {preset.id: preset for preset in SYSTEM_TEMPLATE_PRESETS}


def get_system_template(template_id: uuid.UUID) -> SystemTemplatePreset | None:
    return _SYSTEM_BY_ID.get(template_id)
