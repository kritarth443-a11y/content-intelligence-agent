"""Phase 9 video editing, subtitle styling, FFmpeg builders, progress parsing, and verification."""

from app.editing.ffmpeg_builder import (
    RenderPlan,
    build_ffmpeg_export_command,
    escape_ffmpeg_filter_value,
    validate_workspace_filename,
)
from app.editing.pipeline import (
    ExportRenderConfig,
    ExportRenderResult,
    QualityVerificationError,
    execute_export_pipeline,
    run_ffmpeg_with_progress,
)
from app.editing.progress import FFmpegProgressParser, RenderProgressSnapshot
from app.editing.schemas import (
    ALLOWED_FONT_FAMILIES,
    ENCODING_PROFILES,
    RESOLUTION_DIMENSIONS,
    CaptionStyleConfig,
    EffectiveTemplateConfig,
    ExportQualityReport,
    QualityCheckItem,
    SubtitleCueItem,
    TrimSegmentSpec,
    resolve_output_dimensions,
    validate_hex_color,
)
from app.editing.subtitles import (
    SourceTranscriptCueInput,
    hex_to_ass_color,
    rebase_segments_to_cues,
    sanitize_subtitle_cue_text,
    serialize_cues_to_ass,
    serialize_cues_to_srt,
    validate_subtitle_cues,
    wrap_caption_lines,
)
from app.editing.templates import SYSTEM_TEMPLATE_PRESETS, get_system_template
from app.editing.verify import (
    ExportProbeDetails,
    parse_export_probe_details,
    probe_and_verify_export,
    verify_rendered_export,
)

__all__ = [
    "ALLOWED_FONT_FAMILIES",
    "CaptionStyleConfig",
    "ENCODING_PROFILES",
    "EffectiveTemplateConfig",
    "ExportProbeDetails",
    "ExportQualityReport",
    "ExportRenderConfig",
    "ExportRenderResult",
    "FFmpegProgressParser",
    "QualityCheckItem",
    "QualityVerificationError",
    "RESOLUTION_DIMENSIONS",
    "RenderPlan",
    "RenderProgressSnapshot",
    "SYSTEM_TEMPLATE_PRESETS",
    "SourceTranscriptCueInput",
    "SubtitleCueItem",
    "TrimSegmentSpec",
    "build_ffmpeg_export_command",
    "escape_ffmpeg_filter_value",
    "execute_export_pipeline",
    "get_system_template",
    "hex_to_ass_color",
    "parse_export_probe_details",
    "probe_and_verify_export",
    "rebase_segments_to_cues",
    "resolve_output_dimensions",
    "run_ffmpeg_with_progress",
    "sanitize_subtitle_cue_text",
    "serialize_cues_to_ass",
    "serialize_cues_to_srt",
    "validate_hex_color",
    "validate_subtitle_cues",
    "validate_workspace_filename",
    "verify_rendered_export",
    "wrap_caption_lines",
]
