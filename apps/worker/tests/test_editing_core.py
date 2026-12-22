from __future__ import annotations

from pathlib import Path
import sys
import unittest

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from pydantic import ValidationError  # noqa: E402

from app.editing.ffmpeg_builder import (  # noqa: E402
    RenderPlan,
    build_ffmpeg_export_command,
    escape_ffmpeg_filter_value,
    validate_workspace_filename,
)
from app.editing.progress import FFmpegProgressParser  # noqa: E402
from app.editing.schemas import (  # noqa: E402
    CaptionStyleConfig,
    EffectiveTemplateConfig,
    ENCODING_PROFILES,
    RESOLUTION_DIMENSIONS,
    SubtitleCueItem,
    TrimSegmentSpec,
    resolve_output_dimensions,
)
from app.editing.subtitles import (  # noqa: E402
    SourceTranscriptCueInput,
    hex_to_ass_color,
    rebase_segments_to_cues,
    serialize_cues_to_ass,
    serialize_cues_to_srt,
    validate_subtitle_cues,
)
from app.editing.templates import SYSTEM_TEMPLATE_PRESETS  # noqa: E402
from app.editing.verify import ExportProbeDetails, verify_rendered_export  # noqa: E402
from app.media.ffprobe import ExtractedVideoMetadata  # noqa: E402


class Phase9EditingCoreTests(unittest.TestCase):
    def test_resolutions_even_dimensions_formats_and_template_allowlists(self) -> None:
        for (aspect, res), expected in RESOLUTION_DIMENSIONS.items():
            w, h = resolve_output_dimensions(aspect, res)
            self.assertEqual((w, h), expected)
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            self.assertEqual(w % 2, 0)
            self.assertEqual(h % 2, 0)

        for fmt in ("mp4", "mov", "webm"):
            for tier in ("draft", "standard", "high"):
                self.assertIn((fmt, tier), ENCODING_PROFILES)

        self.assertGreaterEqual(len(SYSTEM_TEMPLATE_PRESETS), 4)

        with self.assertRaises(ValidationError):
            CaptionStyleConfig(font_family="/usr/share/fonts/evil.ttf")
        with self.assertRaises(ValidationError):
            CaptionStyleConfig(primary_color="red")
        with self.assertRaises(ValidationError):
            EffectiveTemplateConfig(logo_opacity=1.5)
        with self.assertRaises(ValidationError):
            EffectiveTemplateConfig(background_color="rgb(0,0,0)")

    def test_subtitles_rebase_wrap_srt_ass_colors_and_override_injection_escape(self) -> None:
        segments = [
            SourceTranscriptCueInput("s1", 10_000, 14_500, "First {\\pos(0,0)}point about audio prep."),
            SourceTranscriptCueInput("s2", 14_500, 20_000, "Second takeaway spans cleanly across frames."),
            SourceTranscriptCueInput("s3", 25_000, 29_000, "Final closing check on loudness."),
        ]
        cues = rebase_segments_to_cues(
            segments,
            clip_start_ms=10_000,
            clip_end_ms=29_000,
            concat_segments=[
                TrimSegmentSpec(start_ms=10_000, end_ms=18_000),
                TrimSegmentSpec(start_ms=25_000, end_ms=29_000),
            ],
            aspect_ratio="9:16",
            max_chars_per_line=24,
        )
        self.assertEqual(len(cues), 3)
        self.assertEqual(cues[0].start_ms, 0)
        self.assertEqual(cues[2].start_ms, 8_000)
        self.assertEqual(cues[2].end_ms, 12_000)
        self.assertNotIn("{", cues[0].text)
        self.assertNotIn("\\pos", cues[0].text)

        # Monotonic validation rejects overlap & out of bounds
        with self.assertRaises(ValueError):
            validate_subtitle_cues(
                [
                    SubtitleCueItem(id="1", start_ms=0, end_ms=2000, text="A"),
                    SubtitleCueItem(id="2", start_ms=1500, end_ms=3000, text="B"),
                ],
                clip_duration_ms=5000,
            )
        with self.assertRaises(ValueError):
            validate_subtitle_cues(
                [SubtitleCueItem(id="1", start_ms=0, end_ms=6000, text="A")],
                clip_duration_ms=5000,
            )

        # SRT multi-hour + intro offset
        srt = serialize_cues_to_srt(
            [SubtitleCueItem(id="1", start_ms=3_661_250, end_ms=3_663_500, text="Café\nCheck")],
            offset_ms=2000,
        )
        self.assertIn("01:01:03,250 --> 01:01:05,500", srt)
        self.assertIn("Café", srt)

        # ASS hex -> &HAABBGGRR & intro offset
        self.assertEqual(hex_to_ass_color("#112233", alpha=0), "&H00332211")
        style = CaptionStyleConfig(primary_color="#FFCC00", outline_color="#000000")
        ass = serialize_cues_to_ass(cues, style, width=1080, height=1920, offset_ms=3000)
        self.assertIn("PlayResX: 1080", ass)
        self.assertIn("PlayResY: 1920", ass)
        self.assertIn("&H0000CCFF", ass)
        self.assertIn("Dialogue: 0,0:00:03.00", ass)
        self.assertNotIn("pos(0,0)", ass)

    def test_ffmpeg_command_builder_hardening_and_all_layout_modes(self) -> None:
        with self.assertRaises(ValueError):
            validate_workspace_filename("../etc/passwd")
        with self.assertRaises(ValueError):
            validate_workspace_filename("http://evil.com/a.mp4")

        self.assertEqual(escape_ffmpeg_filter_value("a:b'c,d;e[f]"), r"a\:b\'c\,d\;e\[f\]")

        for bg_style in ("crop_fill", "fit_solid", "fit_blur"):
            plan = RenderPlan(
                source_filename="source.mp4",
                output_filename="output.mp4",
                segments=(
                    TrimSegmentSpec(start_ms=1000, end_ms=5000),
                    TrimSegmentSpec(start_ms=8000, end_ms=12000),
                ),
                source_has_audio=False,
                resolution="1080p",
                output_format="mp4",
                quality_preset="standard",
                template=EffectiveTemplateConfig(
                    aspect_ratio="9:16",
                    background_style=bg_style,  # type: ignore[arg-type]
                    background_color="#111827",
                    logo_placement="top_right",
                    logo_opacity=0.75,
                    logo_scale_pct=15,
                    logo_margin_px=30,
                    audio_normalize=True,
                    audio_fade_ms=200,
                ),
                burn_subtitles=True,
                subtitles_filename="subs.ass",
                logo_filename="logo.png",
                intro_filename="intro.mp4",
                intro_duration_ms=2000,
                intro_has_audio=False,
                outro_filename="outro.mp4",
                outro_duration_ms=1500,
                outro_has_audio=True,
            )
            argv = build_ffmpeg_export_command(plan)
            self.assertIsInstance(argv, list)
            self.assertEqual(argv[0], "ffmpeg")
            self.assertIn("-nostdin", argv)
            self.assertIn("-protocol_whitelist", argv)
            idx_pw = argv.index("-protocol_whitelist")
            self.assertEqual(argv[idx_pw + 1], "file,pipe")
            joined_filters = argv[argv.index("-filter_complex") + 1]
            self.assertIn("anullsrc", joined_filters)
            self.assertIn("ass=subs.ass", joined_filters)
            self.assertIn("colorchannelmixer=aa=0.75", joined_filters)
            self.assertIn("concat=n=3:v=1:a=1", joined_filters)
            self.assertIn("+faststart", argv)

        # WebM checks vp9 + libopus
        webm_argv = build_ffmpeg_export_command(
            RenderPlan(
                source_filename="source.mp4",
                output_filename="output.webm",
                segments=(TrimSegmentSpec(start_ms=0, end_ms=5000),),
                source_has_audio=True,
                resolution="720p",
                output_format="webm",
                quality_preset="high",
                template=EffectiveTemplateConfig(aspect_ratio="1:1", background_style="fit_solid"),
            )
        )
        self.assertIn("libvpx-vp9", webm_argv)
        self.assertIn("libopus", webm_argv)

    def test_progress_parser_and_six_check_quality_verifier(self) -> None:
        parser = FFmpegProgressParser(expected_duration_ms=10_000, started_monotonic=0.0)
        self.assertIsNone(parser.feed_line("fps=N/A"))
        parser.feed_line("fps=29.97")
        parser.feed_line("speed=2.0x")
        parser.feed_line("out_time_us=5000000")
        snap = parser.feed_line("progress=continue", now_monotonic=2.5)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertEqual(snap.progress_pct, 50)
        self.assertEqual(snap.fps, 29.97)
        self.assertEqual(snap.eta_seconds, 2)

        parser.feed_line("out_time_us=12000000")
        end_snap = parser.feed_line("progress=end", now_monotonic=5.0)
        self.assertIsNotNone(end_snap)
        assert end_snap is not None
        self.assertEqual(end_snap.progress_pct, 100)
        self.assertTrue(end_snap.is_end)

        good_probe = ExportProbeDetails(
            metadata=ExtractedVideoMetadata(
                duration_ms=10_100,
                width=1080,
                height=1920,
                fps=30.0,
                aspect_ratio="9:16",
                video_codec="h264",
                audio_codec="aac",
                file_size_bytes=250_000,
                bitrate_kbps=2000,
                has_audio=True,
                audio_channels=2,
                audio_sample_rate=48000,
            ),
            video_duration_ms=10_100,
            audio_duration_ms=10_050,
            video_start_ms=0,
            audio_start_ms=20,
            pix_fmt="yuv420p",
        )
        ok_report = verify_rendered_export(
            file_exists=True,
            file_size_bytes=250_000,
            probe=good_probe,
            expected_total_duration_ms=10_000,
            expected_clip_duration_ms=10_000,
            aspect_ratio="9:16",
            resolution="1080p",
            output_format="mp4",
            cues=[SubtitleCueItem(id="1", start_ms=0, end_ms=4000, text="Valid cue")],
            expect_audio=True,
        )
        self.assertTrue(ok_report.passed)
        self.assertEqual(len(ok_report.checks), 6)

        # Fail AV-sync drift, wrong dimensions, and wrong codec
        bad_probe = ExportProbeDetails(
            metadata=ExtractedVideoMetadata(
                duration_ms=12_000,
                width=1081,
                height=1920,
                fps=30.0,
                aspect_ratio="unknown",
                video_codec="vp9",
                audio_codec="mp3",
                file_size_bytes=250_000,
                bitrate_kbps=2000,
                has_audio=True,
                audio_channels=2,
                audio_sample_rate=44100,
            ),
            video_duration_ms=12_000,
            audio_duration_ms=10_000,
            video_start_ms=0,
            audio_start_ms=400,
            pix_fmt="yuv444p",
        )
        bad_report = verify_rendered_export(
            file_exists=True,
            file_size_bytes=250_000,
            probe=bad_probe,
            expected_total_duration_ms=10_000,
            expected_clip_duration_ms=10_000,
            aspect_ratio="9:16",
            resolution="1080p",
            output_format="mp4",
            expect_audio=True,
        )
        self.assertFalse(bad_report.passed)
        failed_names = {c.name for c in bad_report.checks if c.status == "fail"}
        self.assertEqual(
            failed_names,
            {"timestamps_and_duration", "av_sync", "aspect_ratio_and_dimensions", "encoding_quality"},
        )

        # Intentional missing-audio warning passes with warn
        silent_probe = ExportProbeDetails(
            metadata=ExtractedVideoMetadata(
                duration_ms=10_000,
                width=1080,
                height=1920,
                fps=30.0,
                aspect_ratio="9:16",
                video_codec="h264",
                audio_codec=None,
                file_size_bytes=200_000,
                bitrate_kbps=1500,
                has_audio=False,
                audio_channels=0,
                audio_sample_rate=None,
            ),
            video_duration_ms=10_000,
            audio_duration_ms=None,
            video_start_ms=0,
            audio_start_ms=None,
            pix_fmt="yuv420p",
        )
        silent_report = verify_rendered_export(
            file_exists=True,
            file_size_bytes=200_000,
            probe=silent_probe,
            expected_total_duration_ms=10_000,
            expected_clip_duration_ms=10_000,
            aspect_ratio="9:16",
            resolution="1080p",
            output_format="mp4",
            expect_audio=False,
        )
        self.assertTrue(silent_report.passed)
        self.assertTrue(silent_report.warnings)


if __name__ == "__main__":
    unittest.main()
