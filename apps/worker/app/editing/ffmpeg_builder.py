from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import re

from app.editing.schemas import (
    ENCODING_PROFILES,
    EffectiveTemplateConfig,
    LogoPlacement,
    OutputFormat,
    QualityPreset,
    ResolutionPreset,
    TrimSegmentSpec,
    resolve_output_dimensions,
)

_SAFE_LOCAL_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FILTER_ESCAPE_CHARS = ("\\", ":", "'", ",", ";", "[", "]")


def validate_workspace_filename(filename: str) -> str:
    """Enforce strictly confined single-segment filename (blocks traversal, slashes, URLs, null bytes)."""
    if (
        not filename
        or "\x00" in filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
        or "://" in filename
        or not _SAFE_LOCAL_FILENAME_RE.match(filename)
    ):
        raise ValueError(f"Unsafe local media workspace filename rejected: {filename!r}")
    return filename


def escape_ffmpeg_filter_value(value: str) -> str:
    """Escape FFmpeg filtergraph special characters cleanly."""
    escaped = value
    for ch in _FILTER_ESCAPE_CHARS:
        escaped = escaped.replace(ch, f"\\{ch}")
    return escaped


@dataclass(frozen=True, slots=True)
class RenderPlan:
    """Pure, deterministic input contract for FFmpeg command synthesis."""

    source_filename: str
    output_filename: str
    segments: tuple[TrimSegmentSpec, ...]
    source_has_audio: bool
    resolution: ResolutionPreset
    output_format: OutputFormat
    quality_preset: QualityPreset
    template: EffectiveTemplateConfig
    burn_subtitles: bool = False
    subtitles_filename: str | None = None
    logo_filename: str | None = None
    intro_filename: str | None = None
    intro_duration_ms: int = 0
    intro_has_audio: bool = False
    outro_filename: str | None = None
    outro_duration_ms: int = 0
    outro_has_audio: bool = False
    target_fps: int = 30


def _format_sec(ms: int) -> str:
    return f"{max(0, ms) / 1000.0:.3f}"


def _logo_overlay_coords(placement: LogoPlacement, margin: int) -> str:
    if placement == "top_left":
        return f"x={margin}:y={margin}"
    if placement == "top_right":
        return f"x=main_w-overlay_w-{margin}:y={margin}"
    if placement == "bottom_left":
        return f"x={margin}:y=main_h-overlay_h-{margin}"
    if placement == "bottom_right":
        return f"x=main_w-overlay_w-{margin}:y=main_h-overlay_h-{margin}"
    return f"x={margin}:y={margin}"


def build_framing_filter(
    in_label: str,
    out_label: str,
    *,
    width: int,
    height: int,
    template: EffectiveTemplateConfig,
) -> list[str]:
    """Build aspect-ratio framing chain (crop_fill, fit_solid, fit_blur) with even dimensions & yuv420p."""
    if template.background_style == "crop_fill":
        return [
            f"[{in_label}]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,format=yuv420p[{out_label}]"
        ]
    if template.background_style == "fit_solid":
        bg = template.background_color
        return [
            f"[{in_label}]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={bg},setsar=1,format=yuv420p[{out_label}]"
        ]
    # fit_blur
    return [
        f"[{in_label}]split=2[_bg_raw][_fg_raw]",
        f"[_bg_raw]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},boxblur=20:1,setsar=1[_bg_blur]",
        f"[_fg_raw]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"setsar=1[_fg_fit]",
        f"[_bg_blur][_fg_fit]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[{out_label}]",
    ]


def build_ffmpeg_export_command(
    plan: RenderPlan,
    *,
    ffmpeg_bin: str = "ffmpeg",
    threads: int | None = None,
) -> list[str]:
    """Build a hardened, non-shell FFmpeg CLI argument list for trimming, framing, branding, and encoding."""
    if not plan.segments:
        raise ValueError("RenderPlan requires at least one trim segment.")

    source_file = validate_workspace_filename(plan.source_filename)
    output_file = validate_workspace_filename(plan.output_filename)
    logo_file = validate_workspace_filename(plan.logo_filename) if plan.logo_filename else None
    intro_file = validate_workspace_filename(plan.intro_filename) if plan.intro_filename else None
    outro_file = validate_workspace_filename(plan.outro_filename) if plan.outro_filename else None
    subs_file = (
        validate_workspace_filename(plan.subtitles_filename)
        if plan.burn_subtitles and plan.subtitles_filename
        else None
    )

    width, height = resolve_output_dimensions(plan.template.aspect_ratio, plan.resolution)
    profile = ENCODING_PROFILES[(plan.output_format, plan.quality_preset)]

    argv: list[str] = [
        ffmpeg_bin,
        "-nostdin",
        "-hide_banner",
        "-y",
        *(["-threads", str(max(1, min(32, int(threads))))] if threads is not None else []),
        "-protocol_whitelist",
        "file,pipe",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        source_file,
    ]

    input_idx = 1
    logo_idx: int | None = None
    intro_idx: int | None = None
    outro_idx: int | None = None

    if logo_file and plan.template.logo_placement != "none":
        argv.extend(["-i", logo_file])
        logo_idx = input_idx
        input_idx += 1
    if intro_file and plan.intro_duration_ms > 0:
        argv.extend(["-i", intro_file])
        intro_idx = input_idx
        input_idx += 1
    if outro_file and plan.outro_duration_ms > 0:
        argv.extend(["-i", outro_file])
        outro_idx = input_idx
        input_idx += 1

    filters: list[str] = []
    trim_pairs: list[str] = []

    for idx, seg in enumerate(plan.segments):
        s_sec = _format_sec(seg.start_ms)
        e_sec = _format_sec(seg.end_ms)
        filters.append(
            f"[0:v]trim=start={s_sec}:end={e_sec},setpts=PTS-STARTPTS,"
            f"fps={plan.target_fps}[sv_{idx}]"
        )
        if plan.source_has_audio:
            filters.append(
                f"[0:a]atrim=start={s_sec}:end={e_sec},asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sa_{idx}]"
            )
        else:
            filters.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                f"atrim=duration={_format_sec(seg.duration_ms)},asetpts=PTS-STARTPTS[sa_{idx}]"
            )
        trim_pairs.extend([f"[sv_{idx}]", f"[sa_{idx}]"])

    if len(plan.segments) == 1:
        clip_v_label = "sv_0"
        clip_a_label = "sa_0"
    else:
        joined = "".join(trim_pairs)
        filters.append(
            f"{joined}concat=n={len(plan.segments)}:v=1:a=1[clip_v_raw][clip_a_raw]"
        )
        clip_v_label = "clip_v_raw"
        clip_a_label = "clip_a_raw"

    filters.extend(
        build_framing_filter(
            clip_v_label,
            "clip_v_framed",
            width=width,
            height=height,
            template=plan.template,
        )
    )
    main_v_label = "clip_v_framed"

    if logo_idx is not None:
        logo_w = max(16, int(round(width * (plan.template.logo_scale_pct / 100.0))))
        if logo_w % 2 != 0:
            logo_w += 1
        alpha = round(float(plan.template.logo_opacity), 2)
        coords = _logo_overlay_coords(plan.template.logo_placement, plan.template.logo_margin_px)
        filters.append(
            f"[{logo_idx}:v]format=rgba,scale={logo_w}:-1,"
            f"colorchannelmixer=aa={alpha}[logo_pre]"
        )
        filters.append(f"[{main_v_label}][logo_pre]overlay={coords}:format=auto,format=yuv420p[clip_v_logo]")
        main_v_label = "clip_v_logo"

    concat_streams: list[str] = []
    concat_count = 0

    if intro_idx is not None:
        filters.append(
            f"[{intro_idx}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={plan.template.background_color},"
            f"setsar=1,fps={plan.target_fps},format=yuv420p,setpts=PTS-STARTPTS[intro_v]"
        )
        if plan.intro_has_audio:
            filters.append(
                f"[{intro_idx}:a]asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[intro_a]"
            )
        else:
            filters.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                f"atrim=duration={_format_sec(plan.intro_duration_ms)},asetpts=PTS-STARTPTS[intro_a]"
            )
        concat_streams.extend(["[intro_v]", "[intro_a]"])
        concat_count += 1

    concat_streams.extend([f"[{main_v_label}]", f"[{clip_a_label}]"])
    concat_count += 1

    if outro_idx is not None:
        filters.append(
            f"[{outro_idx}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={plan.template.background_color},"
            f"setsar=1,fps={plan.target_fps},format=yuv420p,setpts=PTS-STARTPTS[outro_v]"
        )
        if plan.outro_has_audio:
            filters.append(
                f"[{outro_idx}:a]asetpts=PTS-STARTPTS,"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[outro_a]"
            )
        else:
            filters.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                f"atrim=duration={_format_sec(plan.outro_duration_ms)},asetpts=PTS-STARTPTS[outro_a]"
            )
        concat_streams.extend(["[outro_v]", "[outro_a]"])
        concat_count += 1

    if concat_count == 1:
        assembled_v = main_v_label
        assembled_a = clip_a_label
    else:
        filters.append(f"{''.join(concat_streams)}concat=n={concat_count}:v=1:a=1[full_v][full_a]")
        assembled_v = "full_v"
        assembled_a = "full_a"

    # Burn subtitles AFTER intro/outro concat (using intro-offset cues) so subtitles remain crisp at target resolution.
    if subs_file is not None:
        esc_subs = escape_ffmpeg_filter_value(subs_file)
        filters.append(f"[{assembled_v}]ass={esc_subs},format=yuv420p[vout]")
    else:
        filters.append(f"[{assembled_v}]format=yuv420p[vout]")

    total_clip_ms = sum(seg.duration_ms for seg in plan.segments)
    total_ms = total_clip_ms + max(0, plan.intro_duration_ms) + max(0, plan.outro_duration_ms)
    fade_ms = min(plan.template.audio_fade_ms, max(0, total_ms // 4))

    audio_chain: list[str] = []
    if plan.template.audio_normalize and (plan.source_has_audio or plan.intro_has_audio or plan.outro_has_audio):
        audio_chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    if fade_ms > 0:
        fade_sec = _format_sec(fade_ms)
        fade_out_start = _format_sec(max(0, total_ms - fade_ms))
        audio_chain.append(f"afade=t=in:st=0:d={fade_sec}")
        audio_chain.append(f"afade=t=out:st={fade_out_start}:d={fade_sec}")

    if audio_chain:
        filters.append(f"[{assembled_a}]{','.join(audio_chain)}[aout]")
    else:
        filters.append(f"[{assembled_a}]anull[aout]")

    argv.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            str(profile["vcodec"]),
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(profile["crf"]),
        ]
    )

    if plan.output_format in {"mp4", "mov"}:
        argv.extend(["-preset", str(profile["preset"])])
        if plan.output_format == "mp4":
            argv.extend(["-movflags", "+faststart"])
    else:
        argv.extend(
            [
                "-b:v",
                "0",
                "-deadline",
                str(profile["deadline"]),
                "-cpu-used",
                str(profile["cpu_used"]),
            ]
        )

    argv.extend(
        [
            "-c:a",
            str(profile["acodec"]),
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            str(profile["abitrate"]),
            output_file,
        ]
    )
    return argv
