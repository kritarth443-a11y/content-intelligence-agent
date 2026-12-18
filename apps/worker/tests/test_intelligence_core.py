from __future__ import annotations

from decimal import Decimal
import json
import unittest

from app.intelligence import (
    ContentIntelligenceResult,
    FakeLLMProvider,
    GeminiHTTPProvider,
    ImportantTimestampItem,
    KeyMomentItem,
    LLMConfigurationError,
    LLMRequest,
    LLMValidationError,
    OpenAICompatibleHTTPProvider,
    RawTranscriptSegmentInput,
    RepeatedSectionItem,
    TimestampEvidence,
    TopicItem,
    UnnecessarySectionItem,
    build_transcript_plan,
    create_llm_provider,
    estimate_cost_usd,
    generate_structured_with_repair,
    group_into_thought_units,
    redact_secrets,
    validate_and_ground_intelligence,
)


def _make_segments(count: int, text_len: int = 120) -> list[RawTranscriptSegmentInput]:
    segs: list[RawTranscriptSegmentInput] = []
    for i in range(count):
        base_text = f"Segment {i} discusses lighting calibration and pacing details " + ("x" * max(0, text_len - 50))
        segs.append(
            RawTranscriptSegmentInput(
                segment_id=f"seg-{i}",
                segment_index=i,
                start_ms=i * 3000,
                end_ms=(i + 1) * 3000 - 200,
                text=base_text,
                speaker_label="Host",
            )
        )
    return segs


class TranscriptPrepAndChunkerTests(unittest.TestCase):
    def test_preserves_raw_text_and_groups_thought_units(self) -> None:
        raw_segs = [
            RawTranscriptSegmentInput("s0", 0, 0, 1000, "Um, first key lighting step.", "Host"),
            RawTranscriptSegmentInput("s1", 1, 1500, 3000, "Keep 45 degree angle.", "Host"),
            RawTranscriptSegmentInput("s2", 2, 6000, 8000, "Now check audio.", "Guest"),
        ]
        units = group_into_thought_units(raw_segs, max_gap_ms=1000, strip_fillers=True)
        self.assertEqual(len(units), 2)
        self.assertEqual(units[0].segment_ids, ("s0", "s1"))
        self.assertIn("Um,", units[0].raw_text)
        self.assertFalse(units[0].clean_text.startswith("Um"))
        self.assertEqual(units[1].speaker_label, "Guest")

    def test_chunk_overlap_and_zero_dropped_segments_for_map_reduce(self) -> None:
        segs = _make_segments(18, text_len=240)
        plan = build_transcript_plan(segs, max_chunk_chars=900, overlap_units=1, max_unit_chars=260)
        self.assertEqual(plan.mode, "map_reduce")
        self.assertGreater(len(plan.chunks), 2)

        covered = {sid for chunk in plan.chunks for sid in chunk.segment_ids}
        self.assertEqual(covered, {s.segment_id for s in segs})

        # Short transcript uses single_pass
        short_plan = build_transcript_plan(segs[:2], max_chunk_chars=5000)
        self.assertEqual(short_plan.mode, "single_pass")
        self.assertEqual(len(short_plan.chunks), 1)


class ProviderAndTelemetryTests(unittest.IsolatedAsyncioTestCase):
    def test_decimal_cost_and_secret_redaction_and_prod_mock_guard(self) -> None:
        cost = estimate_cost_usd("gemini-2.5-flash", input_tokens=2_000_000, output_tokens=500_000)
        self.assertIsInstance(cost, Decimal)
        self.assertEqual(cost, Decimal("0.60000000"))

        scrubbed = redact_secrets(
            "Error using Authorization: Bearer sk-secret1234567 and ?key=AIzaFake9999",
            ("AIzaFake9999",),
        )
        self.assertNotIn("sk-secret1234567", scrubbed)
        self.assertNotIn("AIzaFake9999", scrubbed)

        with self.assertRaises(LLMConfigurationError):
            create_llm_provider("fake", env="production")

        with self.assertRaises(LLMConfigurationError):
            GeminiHTTPProvider(api_key="")

        with self.assertRaises(LLMConfigurationError):
            OpenAICompatibleHTTPProvider(api_key="k", base_url="http://insecure.example.com/v1")

    async def test_json_repair_loop_success_and_exhaustion_tracks_all_telemetry(self) -> None:
        valid_payload = json.dumps(
            {
                "overall_summary": "Recovered structured summary.",
                "main_topics": [],
                "key_moments": [],
                "repeated_sections": [],
                "potentially_unnecessary_sections": [],
                "important_timestamps": [],
                "overall_confidence": 0.85,
                "uncertainty_notes": [],
            }
        )
        provider_ok = FakeLLMProvider(scripted_responses=["{not json", valid_payload])
        req = LLMRequest(system_prompt="sys", user_prompt="usr", stage="single_pass")
        res, telemetry = await generate_structured_with_repair(
            provider_ok,
            req,
            ContentIntelligenceResult,
            max_repair_attempts=1,
        )
        self.assertEqual(res.overall_summary, "Recovered structured summary.")
        self.assertEqual([t.stage for t in telemetry], ["single_pass", "repair"])

        provider_fail = FakeLLMProvider(scripted_responses=["{bad1", "{bad2"])
        with self.assertRaises(LLMValidationError) as err_ctx:
            await generate_structured_with_repair(
                provider_fail,
                req,
                ContentIntelligenceResult,
                max_repair_attempts=1,
            )
        self.assertEqual(len(err_ctx.exception.telemetry_records), 2)


class GroundingValidatorTests(unittest.TestCase):
    def test_rejects_hallucinations_flags_excerpt_mismatch_and_enforces_human_review(self) -> None:
        segs = [
            RawTranscriptSegmentInput("seg-1", 0, 0, 4000, "Key lighting at 45 degrees improves depth."),
            RawTranscriptSegmentInput("seg-2", 1, 4000, 9000, "Lock audio gain before adjusting exposure."),
        ]
        seg_map = {s.segment_id: s for s in segs}

        raw_result = ContentIntelligenceResult(
            overall_summary="Studio setup walkthrough.",
            main_topics=[
                TopicItem(
                    id="top-ok",
                    title="Key Lighting",
                    is_main_topic=True,
                    discussion_summary="Explains lighting geometry.",
                    evidence=TimestampEvidence(
                        start_ms=0,
                        end_ms=4000,
                        segment_ids=["seg-1"],
                        verbatim_excerpt="Key lighting at 45 degrees",
                    ),
                ),
                TopicItem(
                    id="top-bad-id",
                    title="Hallucinated Topic",
                    is_main_topic=True,
                    discussion_summary="Cites nonexistent segment.",
                    evidence=TimestampEvidence(
                        start_ms=0,
                        end_ms=2000,
                        segment_ids=["seg-999"],
                        verbatim_excerpt="Does not exist",
                    ),
                ),
            ],
            key_moments=[
                KeyMomentItem(
                    id="km-mismatch",
                    category="key_insight",
                    title="Gain Rule",
                    why_it_matters="Prevents clipping.",
                    evidence=TimestampEvidence(
                        start_ms=4000,
                        end_ms=9000,
                        segment_ids=["seg-2"],
                        verbatim_excerpt="Completely unrelated banana smoothie quote",
                    ),
                    confidence=0.95,
                )
            ],
            repeated_sections=[
                RepeatedSectionItem(
                    id="rep-1",
                    repetition_type="repeated_explanation",
                    what_section_contains="Restates gain check.",
                    rationale="Already stated.",
                    related_segment_ids=["seg-2"],
                    potential_context_loss="Clarifies order of checks.",
                    confidence=0.72,
                    evidence=TimestampEvidence(
                        start_ms=4000,
                        end_ms=9000,
                        segment_ids=["seg-2"],
                        verbatim_excerpt="Lock audio gain",
                    ),
                    human_review_required=False,  # LLM tried setting False!
                )
            ],
            potentially_unnecessary_sections=[
                UnnecessarySectionItem(
                    id="unn-ok",
                    issue_type="long_pause",
                    what_section_contains="Brief dramatic pause.",
                    rationale="Slow cadence.",
                    potential_context_loss="Emphasizes lighting rule.",
                    uncertainty_note="Pacing could be intentional.",
                    confidence=0.65,
                    evidence=TimestampEvidence(
                        start_ms=0,
                        end_ms=4000,
                        segment_ids=["seg-1"],
                        verbatim_excerpt="Key lighting at 45 degrees",
                    ),
                    human_review_required=False,  # LLM tried setting False!
                ),
                UnnecessarySectionItem(
                    id="unn-oob",
                    issue_type="off_topic_tangent",
                    what_section_contains="Out of range span.",
                    rationale="Exceeds recording length.",
                    potential_context_loss="None.",
                    uncertainty_note="Check timecode.",
                    confidence=0.8,
                    evidence=TimestampEvidence(
                        start_ms=0,
                        end_ms=99000,
                        segment_ids=["seg-1"],
                        verbatim_excerpt="Key lighting",
                    ),
                    human_review_required=True,
                ),
            ],
            important_timestamps=[
                ImportantTimestampItem(
                    label="Valid Stamp",
                    timestamp_ms=4000,
                    segment_ids=["seg-2"],
                    reason="Audio transition.",
                ),
                ImportantTimestampItem(
                    label="Bad Stamp",
                    timestamp_ms=50000,
                    segment_ids=["seg-2"],
                    reason="Past end of video.",
                ),
            ],
            overall_confidence=0.82,
            uncertainty_notes=[],
        )

        grounded = validate_and_ground_intelligence(
            raw_result,
            segment_lookup=seg_map,
            transcript_duration_ms=9000,
            timestamp_tolerance_ms=1000,
        )

        self.assertEqual([t.id for t in grounded.main_topics], ["top-ok"])
        self.assertEqual([u.id for u in grounded.potentially_unnecessary_sections], ["unn-ok"])
        self.assertEqual(len(grounded.important_timestamps), 1)

        # Excerpt mismatch lowers confidence safely
        self.assertLessEqual(grounded.key_moments[0].confidence, 0.55)
        self.assertTrue(any("excerpt_mismatch:moment:km-mismatch" in w for w in grounded.validation_warnings))

        # Mandatory human review enforced regardless of LLM output
        self.assertTrue(grounded.repeated_sections[0].human_review_required)
        self.assertTrue(grounded.potentially_unnecessary_sections[0].human_review_required)


if __name__ == "__main__":
    unittest.main()
