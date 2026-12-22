from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
import math
from pathlib import Path
import re
from statistics import median, pstdev

from app.media.errors import MediaProcessingError
from app.media.ffprobe import ExtractedVideoMetadata
from app.media.runner import run_media_command, truncate_stderr
from app.media.visual_hooks import (
    NoOpVisualContextExtractor,
    VisualContextExtractor,
    VisualSegment,
)
from app.style_coach.schemas import (
    AspectRatioLiteral,
    QuantitativeStyleProfile,
    RangeSummary,
    TimeRangeMs,
    TranscriptSegmentInput,
    VideoStyleMetrics,
)

_SCDET_TIME_RE = re.compile(
    r"(?:lavfi\.scdet\.time|lavfi\.scd\.time|pts_time)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)"
)
_SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9]+(?:\.[0-9]+)?)")
_SILENCE_END_RE = re.compile(
    r"silence_end:\s*([0-9]+(?:\.[0-9]+)?)\s*\|\s*silence_duration:\s*([0-9]+(?:\.[0-9]+)?)"
)
_EBUR128_I_RE = re.compile(r"(?:^|\s)I:\s*(-?[0-9]+(?:\.[0-9]+)?)\s*LUFS")
_EBUR128_LRA_RE = re.compile(r"(?:^|\s)LRA:\s*(-?[0-9]+(?:\.[0-9]+)?)\s*LU\b")
_EBUR128_PEAK_RE = re.compile(r"(?:True\s+peak|Peak):\s*(-?[0-9]+(?:\.[0-9]+)?)\s*dBFS", re.I)

_WORD_RE = re.compile(r"[A-Za-z0-9']+")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")


def _ensure_safe_local_media_file(input_path: Path) -> Path:
    resolved = input_path.resolve()
    if not resolved.exists() or not resolved.is_file():
        raise MediaProcessingError(
            "style_media_missing",
            f"Media file not found at {resolved.name}",
            retryable=False,
            stage="style_metrics",
        )
    return resolved


def normalize_aspect_ratio_bucket(width: int | None, height: int | None) -> AspectRatioLiteral:
    if not width or not height or width <= 0 or height <= 0:
        return "9:16"
    ratio = width / height
    if ratio < 0.8:
        return "9:16"
    if ratio > 1.2:
        return "16:9"
    return "1:1"


def build_scdet_command(input_path: Path, *, threshold: float = 10.0) -> list[str]:
    """Build hardened FFmpeg scene-cut detection argv (`shell=False` safe)."""
    bounded_threshold = max(1.0, min(100.0, float(threshold)))
    return [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(input_path),
        "-vf",
        f"scdet=threshold={bounded_threshold:.1f}",
        "-an",
        "-f",
        "null",
        "-",
    ]


def build_silencedetect_command(
    input_path: Path,
    *,
    noise_db: float = -35.0,
    min_duration_sec: float = 0.4,
) -> list[str]:
    """Build hardened FFmpeg silencedetect argv (`shell=False` safe)."""
    bounded_db = max(-80.0, min(-5.0, float(noise_db)))
    bounded_dur = max(0.1, min(10.0, float(min_duration_sec)))
    return [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(input_path),
        "-vn",
        "-af",
        f"silencedetect=noise={bounded_db:.1f}dB:d={bounded_dur:.2f}",
        "-f",
        "null",
        "-",
    ]


def build_ebur128_command(input_path: Path) -> list[str]:
    """Build hardened FFmpeg EBU R128 loudness & true-peak argv (`shell=False` safe)."""
    return [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(input_path),
        "-vn",
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        "-",
    ]


def parse_scdet_output(
    stderr_text: str,
    *,
    duration_ms: int,
    static_stretch_threshold_sec: float = 8.0,
) -> dict[str, object]:
    """Parse FFmpeg `scdet` output into cut rhythm metrics and long static stretches."""
    duration_sec = max(0.0, duration_ms / 1000.0)
    raw_times: list[float] = []
    for line in stderr_text.splitlines():
        if "scdet" not in line and "lavfi.scdet.time" not in line:
            continue
        match = _SCDET_TIME_RE.search(line)
        if match:
            t_sec = float(match.group(1))
            if 0.0 < t_sec <= duration_sec + 0.05:
                clamped = min(t_sec, duration_sec)
                if not raw_times or abs(clamped - raw_times[-1]) >= 0.05:
                    raw_times.append(clamped)

    cut_times = sorted(raw_times)
    cut_count = len(cut_times)
    duration_min = duration_sec / 60.0 if duration_sec > 0 else 0.0
    cuts_per_min = round(cut_count / duration_min, 2) if duration_min > 0 else 0.0
    avg_shot_length_sec = (
        round(duration_sec / (cut_count + 1), 2) if duration_sec > 0 else 0.0
    )
    first_10s_cuts = sum(1 for t in cut_times if t <= 10.0)

    boundaries = [0.0, *cut_times, duration_sec] if duration_sec > 0 else [0.0]
    static_stretches: list[TimeRangeMs] = []
    for idx in range(len(boundaries) - 1):
        start_s = boundaries[idx]
        end_s = boundaries[idx + 1]
        if (end_s - start_s) > static_stretch_threshold_sec:
            start_ms = max(0, min(duration_ms, int(round(start_s * 1000))))
            end_ms = max(start_ms, min(duration_ms, int(round(end_s * 1000))))
            if end_ms > start_ms:
                static_stretches.append(TimeRangeMs(start_ms=start_ms, end_ms=end_ms))

    return {
        "cut_count": cut_count,
        "cuts_per_min": cuts_per_min,
        "avg_shot_length_sec": avg_shot_length_sec,
        "first_10s_cuts": first_10s_cuts,
        "static_stretches": static_stretches,
    }


def parse_silencedetect_output(
    stderr_text: str,
    *,
    duration_ms: int,
    breath_buffer_sec: float = 0.25,
) -> dict[str, object]:
    """Parse FFmpeg `silencedetect` logs into dead-air percentages and recoverable gaps."""
    duration_sec = max(0.0, duration_ms / 1000.0)
    gaps: list[TimeRangeMs] = []
    pending_start: float | None = None
    total_silence_sec = 0.0
    recoverable_sec = 0.0

    for line in stderr_text.splitlines():
        end_match = _SILENCE_END_RE.search(line)
        if end_match:
            end_s = min(duration_sec, float(end_match.group(1)))
            dur_s = float(end_match.group(2))
            start_s = pending_start if pending_start is not None else max(0.0, end_s - dur_s)
            pending_start = None
            span = max(0.0, end_s - start_s)
            if span > 0:
                total_silence_sec += span
                recoverable_sec += max(0.0, span - breath_buffer_sec)
                gaps.append(
                    TimeRangeMs(
                        start_ms=max(0, int(round(start_s * 1000))),
                        end_ms=min(duration_ms, max(0, int(round(end_s * 1000)))),
                    )
                )
            continue

        start_match = _SILENCE_START_RE.search(line)
        if start_match:
            pending_start = max(0.0, float(start_match.group(1)))

    if pending_start is not None and duration_sec > pending_start:
        span = duration_sec - pending_start
        total_silence_sec += span
        recoverable_sec += max(0.0, span - breath_buffer_sec)
        gaps.append(
            TimeRangeMs(
                start_ms=max(0, int(round(pending_start * 1000))),
                end_ms=duration_ms,
            )
        )

    dead_air_pct = (
        round(min(100.0, (total_silence_sec / duration_sec) * 100.0), 2)
        if duration_sec > 0
        else 0.0
    )
    duration_min = duration_sec / 60.0 if duration_sec > 0 else 0.0
    gaps_per_min = round(len(gaps) / duration_min, 2) if duration_min > 0 else 0.0

    top_gaps = sorted(gaps, key=lambda g: g.end_ms - g.start_ms, reverse=True)[:12]
    top_gaps.sort(key=lambda g: g.start_ms)

    return {
        "dead_air_pct": dead_air_pct,
        "silence_gap_count": len(gaps),
        "silence_gaps_per_min": gaps_per_min,
        "recoverable_dead_air_sec": round(recoverable_sec, 2),
        "silence_gaps": top_gaps,
    }


def parse_ebur128_output(stderr_text: str) -> tuple[float | None, float | None, float | None]:
    """Parse integrated LUFS, loudness range (LU), and true peak (dBFS) from `ebur128`."""
    integrated_lufs: float | None = None
    loudness_range_lu: float | None = None
    true_peak_db: float | None = None

    summary_lines = stderr_text.splitlines()
    in_summary = False
    for line in summary_lines:
        if "Summary:" in line:
            in_summary = True
        search_target = line
        if in_summary or "LUFS" in line or "Peak:" in line or "True peak:" in line:
            m_i = _EBUR128_I_RE.search(search_target)
            if m_i:
                integrated_lufs = float(m_i.group(1))
            m_lra = _EBUR128_LRA_RE.search(search_target)
            if m_lra:
                loudness_range_lu = float(m_lra.group(1))
            m_pk = _EBUR128_PEAK_RE.search(search_target)
            if m_pk:
                true_peak_db = float(m_pk.group(1))

    return integrated_lufs, loudness_range_lu, true_peak_db


def compute_speech_cadence(
    segments: Sequence[TranscriptSegmentInput],
    *,
    duration_ms: int,
) -> dict[str, object]:
    """Compute zero-division-safe speaking rate, hook delay, and sentence length metrics."""
    ordered = sorted(segments, key=lambda s: (s.start_ms, s.end_ms))
    total_words = 0
    spoken_ms = 0
    first_word_ms: int | None = None
    first_5s_words = 0
    full_texts: list[str] = []
    segment_wpms: list[float] = []

    for seg in ordered:
        words = _WORD_RE.findall(seg.text)
        if not words:
            continue
        word_count = len(words)
        total_words += word_count
        full_texts.append(seg.text.strip())

        if first_word_ms is None:
            first_word_ms = max(0, seg.start_ms)

        seg_dur_ms = max(0, seg.end_ms - seg.start_ms)
        spoken_ms += seg_dur_ms
        if seg_dur_ms >= 500:
            segment_wpms.append(word_count / (seg_dur_ms / 60000.0))

        if seg.start_ms < 5000:
            if seg.end_ms <= 5000 or seg_dur_ms == 0:
                first_5s_words += word_count
            else:
                overlap_ratio = (5000 - max(0, seg.start_ms)) / seg_dur_ms
                first_5s_words += max(1, int(round(word_count * overlap_ratio)))

    duration_min = duration_ms / 60000.0 if duration_ms > 0 else 0.0
    spoken_min = spoken_ms / 60000.0 if spoken_ms > 0 else 0.0
    wpm = round(total_words / duration_min, 2) if duration_min > 0 else 0.0
    spoken_wpm = round(total_words / spoken_min, 2) if spoken_min > 0 else 0.0

    combined_text = " ".join(full_texts)
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(combined_text) if _WORD_RE.search(s)]
    if sentences:
        sentence_lengths = [len(_WORD_RE.findall(s)) for s in sentences]
        avg_sentence_words = round(sum(sentence_lengths) / len(sentence_lengths), 2)
    else:
        avg_sentence_words = float(total_words)

    pace_variance = (
        round(pstdev(segment_wpms), 2) if len(segment_wpms) >= 2 else 0.0
    )

    return {
        "wpm": wpm,
        "spoken_wpm": spoken_wpm,
        "time_to_first_word_ms": first_word_ms,
        "first_5s_words": first_5s_words,
        "avg_sentence_words": avg_sentence_words,
        "speaking_pace_variance": pace_variance,
    }


async def extract_video_style_metrics(
    *,
    input_path: Path,
    metadata: ExtractedVideoMetadata,
    transcript_segments: Sequence[TranscriptSegmentInput],
    ffmpeg_timeout_seconds: float = 120.0,
    scdet_threshold: float = 10.0,
    visual_extractor: VisualContextExtractor | None = None,
) -> tuple[VideoStyleMetrics, list[VisualSegment]]:
    """Run hardened FFmpeg style metrics + pure speech cadence extraction."""
    safe_path = _ensure_safe_local_media_file(input_path)
    warnings: list[str] = []

    scdet_res = await run_media_command(
        build_scdet_command(safe_path, threshold=scdet_threshold),
        timeout_seconds=ffmpeg_timeout_seconds,
        exec_error_code="style_scdet_exec_error",
        timeout_error_code="style_scdet_timeout",
        stage="style_metrics",
    )
    if scdet_res.returncode != 0:
        raise MediaProcessingError(
            "style_scdet_failed",
            f"FFmpeg scdet failed: {truncate_stderr(scdet_res.stderr)}",
            retryable=True,
            stage="style_metrics",
        )
    scdet_stats = parse_scdet_output(
        scdet_res.stderr.decode("utf-8", errors="replace"),
        duration_ms=metadata.duration_ms,
    )

    if metadata.has_audio:
        sil_res = await run_media_command(
            build_silencedetect_command(safe_path),
            timeout_seconds=ffmpeg_timeout_seconds,
            exec_error_code="style_silence_exec_error",
            timeout_error_code="style_silence_timeout",
            stage="style_metrics",
        )
        if sil_res.returncode != 0:
            raise MediaProcessingError(
                "style_silencedetect_failed",
                f"FFmpeg silencedetect failed: {truncate_stderr(sil_res.stderr)}",
                retryable=True,
                stage="style_metrics",
            )
        silence_stats = parse_silencedetect_output(
            sil_res.stderr.decode("utf-8", errors="replace"),
            duration_ms=metadata.duration_ms,
        )

        ebu_res = await run_media_command(
            build_ebur128_command(safe_path),
            timeout_seconds=ffmpeg_timeout_seconds,
            exec_error_code="style_ebur128_exec_error",
            timeout_error_code="style_ebur128_timeout",
            stage="style_metrics",
        )
        if ebu_res.returncode != 0:
            raise MediaProcessingError(
                "style_ebur128_failed",
                f"FFmpeg ebur128 failed: {truncate_stderr(ebu_res.stderr)}",
                retryable=True,
                stage="style_metrics",
            )
        lufs, lra, true_peak = parse_ebur128_output(
            ebu_res.stderr.decode("utf-8", errors="replace")
        )
        if lufs is None:
            warnings.append("FFmpeg ebur128 did not emit integrated LUFS summary.")
    else:
        silence_stats = {
            "dead_air_pct": 0.0,
            "silence_gap_count": 0,
            "silence_gaps_per_min": 0.0,
            "recoverable_dead_air_sec": 0.0,
            "silence_gaps": [],
        }
        lufs, lra, true_peak = None, None, None
        warnings.append("Source media contains no audio stream; loudness and dead-air metrics omitted.")

    cadence = compute_speech_cadence(transcript_segments, duration_ms=metadata.duration_ms)
    if not transcript_segments:
        warnings.append("No spoken transcript segments detected; speaking cadence metrics are 0.")

    # Future visual intelligence hook (disabled by default via NoOpVisualContextExtractor).
    extractor = visual_extractor or NoOpVisualContextExtractor()
    visual_segments = await extractor.extract(safe_path, metadata)

    metrics = VideoStyleMetrics(
        duration_ms=metadata.duration_ms,
        aspect_ratio=normalize_aspect_ratio_bucket(metadata.width, metadata.height),
        has_audio=metadata.has_audio,
        cut_count=int(scdet_stats["cut_count"]),  # type: ignore[arg-type]
        cuts_per_min=float(scdet_stats["cuts_per_min"]),  # type: ignore[arg-type]
        avg_shot_length_sec=float(scdet_stats["avg_shot_length_sec"]),  # type: ignore[arg-type]
        first_10s_cuts=int(scdet_stats["first_10s_cuts"]),  # type: ignore[arg-type]
        static_stretches=scdet_stats["static_stretches"],  # type: ignore[arg-type]
        dead_air_pct=float(silence_stats["dead_air_pct"]),  # type: ignore[arg-type]
        silence_gap_count=int(silence_stats["silence_gap_count"]),  # type: ignore[arg-type]
        silence_gaps_per_min=float(silence_stats["silence_gaps_per_min"]),  # type: ignore[arg-type]
        recoverable_dead_air_sec=float(silence_stats["recoverable_dead_air_sec"]),  # type: ignore[arg-type]
        silence_gaps=silence_stats["silence_gaps"],  # type: ignore[arg-type]
        integrated_lufs=lufs,
        loudness_range_lu=lra,
        true_peak_db=true_peak,
        wpm=float(cadence["wpm"]),  # type: ignore[arg-type]
        spoken_wpm=float(cadence["spoken_wpm"]),  # type: ignore[arg-type]
        time_to_first_word_ms=cadence["time_to_first_word_ms"],  # type: ignore[arg-type]
        first_5s_words=int(cadence["first_5s_words"]),  # type: ignore[arg-type]
        avg_sentence_words=float(cadence["avg_sentence_words"]),  # type: ignore[arg-type]
        speaking_pace_variance=float(cadence["speaking_pace_variance"]),  # type: ignore[arg-type]
        warnings=warnings,
    )
    return metrics, visual_segments


def _summarize_numbers(values: Sequence[float]) -> RangeSummary:
    clean = [float(v) for v in values if not math.isnan(float(v))]
    if not clean:
        return RangeSummary(min=0.0, median=0.0, max=0.0)
    return RangeSummary(
        min=round(min(clean), 2),
        median=round(float(median(clean)), 2),
        max=round(max(clean), 2),
    )


def aggregate_reference_metrics(
    metrics_list: Sequence[VideoStyleMetrics],
) -> QuantitativeStyleProfile:
    """Aggregate 1-5 reference video metrics into min/median/max target ranges."""
    if not metrics_list:
        raise ValueError("At least one reference VideoStyleMetrics record is required.")

    warnings: list[str] = []
    if len(metrics_list) < 2:
        warnings.append(
            "Low sample size (1 reference video): ranges are narrow; add 2-5 references for robust target bands."
        )

    lufs_vals = [m.integrated_lufs for m in metrics_list if m.integrated_lufs is not None]
    peak_vals = [m.true_peak_db for m in metrics_list if m.true_peak_db is not None]
    ttfw_vals = [float(m.time_to_first_word_ms) for m in metrics_list if m.time_to_first_word_ms is not None]
    aspect_counts = Counter(m.aspect_ratio for m in metrics_list)
    dominant_aspect = aspect_counts.most_common(1)[0][0]
    durations_sec = [m.duration_ms / 1000.0 for m in metrics_list]

    return QuantitativeStyleProfile(
        avg_shot_length_sec=_summarize_numbers([m.avg_shot_length_sec for m in metrics_list]),
        cuts_per_min=_summarize_numbers([m.cuts_per_min for m in metrics_list]),
        first_10s_cuts=_summarize_numbers([float(m.first_10s_cuts) for m in metrics_list]),
        dead_air_pct=_summarize_numbers([m.dead_air_pct for m in metrics_list]),
        silence_gaps_per_min=_summarize_numbers([m.silence_gaps_per_min for m in metrics_list]),
        integrated_lufs=_summarize_numbers(lufs_vals) if lufs_vals else None,
        true_peak_db=_summarize_numbers(peak_vals) if peak_vals else None,
        wpm=_summarize_numbers([m.wpm for m in metrics_list]),
        time_to_first_word_ms=_summarize_numbers(ttfw_vals) if ttfw_vals else None,
        first_5s_words=_summarize_numbers([float(m.first_5s_words) for m in metrics_list]),
        avg_sentence_words=_summarize_numbers([m.avg_sentence_words for m in metrics_list]),
        dominant_aspect_ratio=dominant_aspect,
        median_duration_sec=round(float(median(durations_sec)), 2),
        sample_count=len(metrics_list),
        warnings=warnings,
    )
