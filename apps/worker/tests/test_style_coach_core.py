from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.editing.schemas import ALLOWED_FONT_FAMILIES, CaptionStyleConfig
from app.media.ffprobe import ExtractedVideoMetadata
from app.media.runner import CommandResult
from app.style_coach.gap_analysis import ALIGNMENT_DIMENSION_WEIGHTS, analyze_style_gaps
from app.style_coach.heuristic import (
    build_heuristic_coaching_output,
    build_heuristic_narrative_profile,
)
from app.style_coach.metrics import (
    aggregate_reference_metrics,
    build_ebur128_command,
    build_scdet_command,
    build_silencedetect_command,
    compute_speech_cadence,
    extract_video_style_metrics,
    parse_ebur128_output,
    parse_scdet_output,
    parse_silencedetect_output,
)
from app.style_coach.presets import (
    build_export_template_payload_from_blueprint,
    build_phase_handoff_presets,
)
from app.style_coach.schemas import (
    STANDARD_LIMITATIONS_DISCLOSURE,
    CaptionStyleHints,
    NarrativeBlueprintResult,
    StyleCoachingLLMOutput,
    TimestampedCoachingAction,
    TranscriptSegmentInput,
)
from app.style_coach.validator import (
    find_six_gram_overlaps,
    validate_coaching_output,
    validate_narrative_profile,
)


class Phase115StyleCoachCoreTests(unittest.TestCase):
    def test_ffmpeg_command_builders_are_hardened(self) -> None:
        media_path = Path("sample_ref.mp4")
        for builder_args in (
            build_scdet_command(media_path, threshold=12.0),
            build_silencedetect_command(media_path, noise_db=-35.0, min_duration_sec=0.4),
            build_ebur128_command(media_path),
        ):
            self.assertEqual(builder_args[0], "ffmpeg")
            self.assertIn("-nostdin", builder_args)
            self.assertIn("-protocol_whitelist", builder_args)
            idx = builder_args.index("-protocol_whitelist")
            self.assertEqual(builder_args[idx + 1], "file,pipe")
            self.assertTrue(all(isinstance(arg, str) for arg in builder_args))

    def test_parsers_handle_cuts_static_stretches_silence_and_loudness(self) -> None:
        scdet_log = "\n".join(
            [
                "[Parsed_scdet_0] lavfi.scdet.score: 25.2, lavfi.scdet.time: 2.0",
                "[Parsed_scdet_0] lavfi.scdet.score: 18.0, lavfi.scdet.time: 4.5",
                "[Parsed_scdet_0] lavfi.scdet.score: 22.1, lavfi.scdet.time: 16.0",
            ]
        )
        parsed_cuts = parse_scdet_output(scdet_log, duration_ms=30_000, static_stretch_threshold_sec=8.0)
        self.assertEqual(parsed_cuts["cut_count"], 3)
        self.assertEqual(parsed_cuts["first_10s_cuts"], 2)
        self.assertEqual(parsed_cuts["cuts_per_min"], 6.0)
        stretches = parsed_cuts["static_stretches"]
        self.assertEqual(len(stretches), 2)  # 4.5->16.0 (11.5s) and 16.0->30.0 (14.0s)

        silence_log = "\n".join(
            [
                "[silencedetect @ 0x1] silence_start: 1.0",
                "[silencedetect @ 0x1] silence_end: 2.2 | silence_duration: 1.2",
                "[silencedetect @ 0x1] silence_start: 10.0",
                "[silencedetect @ 0x1] silence_end: 11.8 | silence_duration: 1.8",
            ]
        )
        parsed_silence = parse_silencedetect_output(silence_log, duration_ms=30_000)
        self.assertEqual(parsed_silence["silence_gap_count"], 2)
        self.assertAlmostEqual(parsed_silence["dead_air_pct"], 10.0, places=2)
        self.assertAlmostEqual(parsed_silence["recoverable_dead_air_sec"], 2.5, places=2)

        ebur_log = """
[Parsed_ebur128_0 @ 0x2] Summary:
  Integrated loudness:
    I:         -13.8 LUFS
    Threshold: -24.1 LUFS
  Loudness range:
    LRA:         4.6 LU
  True peak:
    Peak:       -1.1 dBFS
"""
        lufs, lra, peak = parse_ebur128_output(ebur_log)
        self.assertEqual(lufs, -13.8)
        self.assertEqual(lra, 4.6)
        self.assertEqual(peak, -1.1)

    def test_extract_video_style_metrics_handles_missing_audio_cleanly(self) -> None:
        with TemporaryDirectory() as tmp:
            video_file = Path(tmp) / "silent.mp4"
            video_file.write_bytes(b"ftypmp42")
            meta = ExtractedVideoMetadata(
                duration_ms=20_000,
                width=1080,
                height=1920,
                fps=30.0,
                aspect_ratio="9:16",
                video_codec="h264",
                audio_codec=None,
                file_size_bytes=1024,
                bitrate_kbps=500,
                has_audio=False,
                audio_channels=0,
                audio_sample_rate=None,
            )

            async def fake_run_media_command(argv, **_kwargs):
                return CommandResult(
                    returncode=0,
                    stdout=b"",
                    stderr=b"lavfi.scdet.time: 3.0\n",
                    elapsed_ms=10,
                )

            import asyncio

            with patch("app.style_coach.metrics.run_media_command", side_effect=fake_run_media_command):
                metrics, visual = asyncio.run(
                    extract_video_style_metrics(
                        input_path=video_file,
                        metadata=meta,
                        transcript_segments=[],
                    )
                )

            self.assertEqual(visual, [])
            self.assertIsNone(metrics.integrated_lufs)
            self.assertIsNone(metrics.true_peak_db)
            self.assertEqual(metrics.wpm, 0.0)
            self.assertTrue(any("no audio stream" in w.lower() for w in metrics.warnings))

    def test_speech_cadence_and_zero_division_safety(self) -> None:
        empty = compute_speech_cadence([], duration_ms=0)
        self.assertEqual(empty["wpm"], 0.0)
        self.assertIsNone(empty["time_to_first_word_ms"])

        segs = [
            TranscriptSegmentInput(
                id="s1",
                start_ms=400,
                end_ms=4000,
                text="Stop losing attention in the first five seconds.",
            ),
            TranscriptSegmentInput(
                id="s2",
                start_ms=4200,
                end_ms=12000,
                text="Cut dead air quickly. Keep one clear idea per sentence!",
            ),
        ]
        cadence = compute_speech_cadence(segs, duration_ms=30_000)
        self.assertEqual(cadence["time_to_first_word_ms"], 400)
        self.assertGreaterEqual(cadence["first_5s_words"], 8)
        self.assertGreater(cadence["wpm"], 30.0)

    def test_multi_reference_aggregator_ranges_and_low_sample_warning(self) -> None:
        from app.style_coach.schemas import VideoStyleMetrics

        m1 = VideoStyleMetrics(
            duration_ms=45_000,
            aspect_ratio="9:16",
            cuts_per_min=18.0,
            avg_shot_length_sec=3.3,
            first_10s_cuts=3,
            dead_air_pct=4.0,
            silence_gaps_per_min=2.0,
            integrated_lufs=-14.0,
            true_peak_db=-1.0,
            wpm=155.0,
            time_to_first_word_ms=250,
            first_5s_words=14,
            avg_sentence_words=10.0,
        )
        single = aggregate_reference_metrics([m1])
        self.assertEqual(single.sample_count, 1)
        self.assertTrue(any("Low sample size" in w for w in single.warnings))

        m2 = m1.model_copy(update={"cuts_per_min": 22.0, "wpm": 170.0, "dead_air_pct": 2.0})
        m3 = m1.model_copy(update={"cuts_per_min": 20.0, "wpm": 160.0, "dead_air_pct": 3.0})
        multi = aggregate_reference_metrics([m1, m2, m3])
        self.assertEqual(multi.sample_count, 3)
        self.assertEqual(multi.warnings, [])
        self.assertEqual(multi.cuts_per_min.min, 18.0)
        self.assertEqual(multi.cuts_per_min.median, 20.0)
        self.assertEqual(multi.cuts_per_min.max, 22.0)

    def test_gap_analyzer_weights_sum_to_one_and_classify_severities(self) -> None:
        self.assertEqual(sum(ALIGNMENT_DIMENSION_WEIGHTS.values()), Decimal("1.00"))
        from app.style_coach.schemas import TimeRangeMs, VideoStyleMetrics

        ref = VideoStyleMetrics(
            duration_ms=45_000,
            aspect_ratio="9:16",
            cuts_per_min=20.0,
            avg_shot_length_sec=3.0,
            first_10s_cuts=3,
            dead_air_pct=3.0,
            silence_gaps_per_min=2.0,
            integrated_lufs=-14.0,
            true_peak_db=-1.0,
            wpm=160.0,
            time_to_first_word_ms=200,
            first_5s_words=14,
            avg_sentence_words=9.0,
        )
        blueprint_profile = aggregate_reference_metrics([ref, ref.model_copy(update={"cuts_per_min": 22.0})])

        on_target_res = analyze_style_gaps(user_metrics=ref, blueprint_profile=blueprint_profile)
        self.assertGreaterEqual(on_target_res.alignment_score, Decimal("95.00"))
        self.assertTrue(all(item.severity == "on_target" for item in on_target_res.items))

        slow_user = ref.model_copy(
            update={
                "cuts_per_min": 4.0,
                "avg_shot_length_sec": 12.0,
                "dead_air_pct": 18.0,
                "recoverable_dead_air_sec": 6.4,
                "time_to_first_word_ms": 2800,
                "first_5s_words": 4,
                "static_stretches": [TimeRangeMs(start_ms=0, end_ms=14_000)],
            }
        )
        gap_res = analyze_style_gaps(user_metrics=slow_user, blueprint_profile=blueprint_profile)
        self.assertLess(gap_res.alignment_score, Decimal("70.00"))
        self.assertEqual(gap_res.recoverable_dead_air_sec, 6.4)
        severities = {item.metric: item.severity for item in gap_res.items}
        self.assertEqual(severities["cuts_per_min"], "major_gap")
        self.assertEqual(severities["dead_air_pct"], "major_gap")

    def test_validator_catches_six_gram_copy_unknown_segments_and_virality(self) -> None:
        ref_texts = [
            "Here is the three part secret nobody tells creators about hooks today."
        ]
        user_segments = [
            TranscriptSegmentInput(id="u1", start_ms=0, end_ms=3000, text="Welcome back."),
        ]

        # 6-gram detector check
        overlaps = find_six_gram_overlaps(
            ["Try opening with the three part secret nobody tells creators now."],
            ref_texts,
        )
        self.assertTrue(len(overlaps) > 0)

        output = StyleCoachingLLMOutput(
            summary="This video is guaranteed to go viral once edited.",
            timestamped_actions=[
                TimestampedCoachingAction(
                    id="bad-bounds",
                    category="dead_air",
                    start_ms=0,
                    end_ms=99_000,
                    segment_ids=["u1"],
                    observation="Out of bounds",
                    recommended_edit="Trim",
                    expected_structural_effect="Faster start",
                    reference_target_summary="Target <1s",
                ),
                TimestampedCoachingAction(
                    id="bad-seg",
                    category="hook_delay",
                    start_ms=0,
                    end_ms=1000,
                    segment_ids=["nonexistent-seg"],
                    observation="Hallucinated ID",
                    recommended_edit="Trim",
                    expected_structural_effect="Faster start",
                    reference_target_summary="Target <1s",
                ),
                TimestampedCoachingAction(
                    id="copy-ref",
                    category="narrative_structure",
                    start_ms=0,
                    end_ms=2000,
                    segment_ids=["u1"],
                    observation="Weak open",
                    recommended_edit="Say the three part secret nobody tells creators right away.",
                    expected_structural_effect="Better hook",
                    reference_target_summary="Hook <5s",
                ),
                TimestampedCoachingAction(
                    id="valid-virality",
                    category="dead_air",
                    priority="high",
                    start_ms=0,
                    end_ms=1200,
                    segment_ids=["u1"],
                    observation="Opening breath pause slows entry.",
                    recommended_edit="Trim 0.8s lead-in silence cleanly.",
                    expected_structural_effect="Will 100% go viral and align pacing.",
                    reference_target_summary="TTFW < 500ms",
                ),
            ],
        )

        cleaned, warnings, disclosure = validate_coaching_output(
            output,
            user_segments=user_segments,
            user_duration_ms=5000,
            ephemeral_reference_texts=ref_texts,
            creator_label="CreatorX",
        )
        self.assertEqual([a.id for a in cleaned.timestamped_actions], ["valid-virality"])
        self.assertNotIn("viral", cleaned.summary.lower())
        self.assertNotIn("viral", cleaned.timestamped_actions[0].expected_structural_effect.lower())
        self.assertGreaterEqual(len(warnings), 4)
        self.assertEqual(disclosure, STANDARD_LIMITATIONS_DISCLOSURE)

        nar_profile = NarrativeBlueprintResult(
            editing_signature_summary="Copy CreatorX and say the three part secret nobody tells creators.",
        )
        cleaned_nar, nar_warn = validate_narrative_profile(
            nar_profile,
            ephemeral_reference_texts=ref_texts,
            creator_label="CreatorX",
        )
        self.assertTrue(len(nar_warn) > 0)
        self.assertNotIn("three part secret nobody tells creators", cleaned_nar.editing_signature_summary.lower())

    def test_preset_mapper_and_heuristic_outputs_enforce_allowlists(self) -> None:
        from app.style_coach.schemas import VideoStyleMetrics

        ref = VideoStyleMetrics(
            duration_ms=40_000,
            aspect_ratio="9:16",
            cuts_per_min=16.0,
            avg_shot_length_sec=3.5,
            first_10s_cuts=3,
            dead_air_pct=12.0,
            recoverable_dead_air_sec=3.2,
            silence_gaps_per_min=4.0,
            integrated_lufs=-14.2,
            true_peak_db=-1.0,
            wpm=140.0,
            time_to_first_word_ms=1400,
            first_5s_words=6,
            avg_sentence_words=11.0,
        )
        q_profile = aggregate_reference_metrics([ref])
        narrative = build_heuristic_narrative_profile(quantitative_profile=q_profile)
        narrative = narrative.model_copy(
            update={
                "caption_style_hints": CaptionStyleHints(
                    suggested_font_family="Comic Sans Hacked",
                    suggested_primary_color="red",
                    suggested_outline_color="#112233",
                )
            }
        )
        tpl = build_export_template_payload_from_blueprint(
            blueprint_name="Tight Explainer",
            quantitative_profile=q_profile,
            narrative_profile=narrative,
        )
        caption_cfg = CaptionStyleConfig.model_validate(tpl["caption_style"])
        self.assertIn(caption_cfg.font_family, ALLOWED_FONT_FAMILIES)
        self.assertEqual(caption_cfg.primary_color, "#FFFFFF")
        self.assertEqual(caption_cfg.outline_color, "#112233")

        handoff = build_phase_handoff_presets(
            blueprint_name="Tight Explainer",
            quantitative_profile=q_profile,
            narrative_profile=narrative,
        )
        self.assertIn("phase7_clip_targets", handoff)
        self.assertIn("phase8_tone_and_cta_hints", handoff)
        self.assertIn("phase9_template_preview", handoff)

        gaps = analyze_style_gaps(user_metrics=ref, blueprint_profile=q_profile)
        heuristic_coach = build_heuristic_coaching_output(
            user_metrics=ref,
            blueprint_profile=q_profile,
            gap_analysis=gaps,
            user_segments=[TranscriptSegmentInput(id="seg-1", start_ms=0, end_ms=3000, text="Hello world.")],
        )
        self.assertIsInstance(heuristic_coach, StyleCoachingLLMOutput)
        self.assertTrue(heuristic_coach.summary)


if __name__ == "__main__":
    unittest.main()
