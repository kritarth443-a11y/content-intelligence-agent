from __future__ import annotations

from app.editing.schemas import (
    ALLOWED_FONT_FAMILIES,
    AspectRatio,
    CaptionStyleConfig,
    validate_hex_color,
)
from app.style_coach.schemas import NarrativeBlueprintResult, QuantitativeStyleProfile


def build_export_template_payload_from_blueprint(
    *,
    blueprint_name: str,
    quantitative_profile: QuantitativeStyleProfile,
    narrative_profile: NarrativeBlueprintResult,
) -> dict[str, object]:
    """Build a strictly allowlisted Phase 9 ExportTemplate creation payload."""
    hints = narrative_profile.caption_style_hints
    aspect_ratio: AspectRatio = quantitative_profile.dominant_aspect_ratio

    font_family = (
        hints.suggested_font_family
        if hints.suggested_font_family in ALLOWED_FONT_FAMILIES
        else "DejaVu Sans"
    )
    try:
        primary_color = validate_hex_color(hints.suggested_primary_color, field_name="primary_color")
    except ValueError:
        primary_color = "#FFFFFF"
    try:
        outline_color = validate_hex_color(hints.suggested_outline_color, field_name="outline_color")
    except ValueError:
        outline_color = "#000000"

    caption_style = CaptionStyleConfig(
        font_family=font_family,
        font_size=56 if hints.density == "punchy" else 48,
        bold=hints.density != "compact",
        uppercase=hints.uppercase,
        primary_color=primary_color,
        outline_color=outline_color,
        back_color="#09090B",
        outline_width=3,
        shadow=1,
        alignment=hints.preferred_alignment,
        margin_v=140 if aspect_ratio == "9:16" else 90,
        max_chars_per_line=hints.max_chars_per_line,
        max_lines=2,
    )

    clean_name = " ".join(blueprint_name.strip().split())[:96] or "Style Blueprint"
    has_loudness = quantitative_profile.integrated_lufs is not None
    return {
        "name": f"{clean_name} Preset"[:120],
        "description": (
            f"Auto-generated from Phase 11.5 blueprint ({aspect_ratio}, "
            f"{quantitative_profile.cuts_per_min.median} cuts/min median)."
        )[:500],
        "aspect_ratio": aspect_ratio,
        "background_style": "crop_fill",
        "background_color": "#09090B",
        "caption_style": caption_style.model_dump(),
        "logo_placement": "none",
        "logo_opacity": 0.85,
        "logo_scale_pct": 14,
        "logo_margin_px": 24,
        "audio_normalize": has_loudness,
        "audio_fade_ms": 150,
    }


def build_phase_handoff_presets(
    *,
    blueprint_name: str,
    quantitative_profile: QuantitativeStyleProfile,
    narrative_profile: NarrativeBlueprintResult,
) -> dict[str, object]:
    """Generate structured handoff presets for Phase 7 Clips, Phase 8 Publishing, and Phase 9 Exports."""
    median_ms = int(round(quantitative_profile.median_duration_sec * 1000))
    if median_ms <= 0:
        min_clip_ms, max_clip_ms = 20_000, 60_000
    else:
        min_clip_ms = max(10_000, min(120_000, int(round(median_ms * 0.75))))
        max_clip_ms = max(min_clip_ms + 5_000, min(180_000, int(round(median_ms * 1.25))))

    template_preview = build_export_template_payload_from_blueprint(
        blueprint_name=blueprint_name,
        quantitative_profile=quantitative_profile,
        narrative_profile=narrative_profile,
    )

    return {
        "phase7_clip_targets": {
            "target_min_duration_ms": min_clip_ms,
            "target_max_duration_ms": max_clip_ms,
            "target_cuts_per_min_median": quantitative_profile.cuts_per_min.median,
            "dominant_aspect_ratio": quantitative_profile.dominant_aspect_ratio,
        },
        "phase8_tone_and_cta_hints": {
            "tone": narrative_profile.tone_profile,
            "cta_placement": narrative_profile.cta_placement,
            "cta_style": narrative_profile.cta_style,
            "hook_archetypes": list(narrative_profile.hook_archetypes),
        },
        "phase9_template_preview": template_preview,
    }
