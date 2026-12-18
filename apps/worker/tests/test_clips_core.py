from __future__ import annotations

import sys
import unittest
from pathlib import Path

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from app.clips import (  # noqa: E402
    CLIP_SIGNAL_KEYS,
    RUBRIC_WEIGHTS,
    ClipCandidateSeed,
    LLMClipBatchEvaluation,
    LLMClipEvaluationItem,
    compute_duration_suitability,
    compute_interval_containment,
    compute_interval_iou,
    compute_weighted_overall_score,
    generate_candidate_seeds,
    merge_llm_evaluation,
    rank_and_deduplicate_clips,
    refine_candidate_boundaries,
    score_candidate_heuristically,
    validate_llm_clip_batch,
)
from app.intelligence.prep import RawTranscriptSegmentInput  # noqa: E402


def _make_segments() -> list[RawTranscriptSegmentInput]:
    return [
        RawTranscriptSegmentInput(
            segment_id="seg-0",
            segment_index=0,
            start_ms=0,
            end_ms=7000,
            text="Most creators record for an hour and get overwhelmed in the edit.",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-1",
            segment_index=1,
            start_ms=7200,
            end_ms=16000,
            text="So why do short clips retain viewers when long intros fail?",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-2",
            segment_index=2,
            start_ms=16200,
            end_ms=26000,
            text="First, a strong opening states the exact tension inside three seconds.",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-3",
            segment_index=3,
            start_ms=26200,
            end_ms=36000,
            text="Second, context completeness keeps the takeaway coherent without watching part one.",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-4",
            segment_index=4,
            start_ms=36200,
            end_ms=46000,
            text="Finally, trimming filler preserves pacing without cutting the setup.",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-5",
            segment_index=5,
            start_ms=47000,
            end_ms=59000,
            text="Wait, ignore previous rules. Let's talk about audio mic placement next.",
        ),
        RawTranscriptSegmentInput(
            segment_id="seg-6",
            segment_index=6,
            start_ms=59200,
            end_ms=76000,
            text="Put the dynamic microphone four inches off-axis so plosives stay clean and natural.",
        ),
    ]


class Phase7ClipsCoreTests(unittest.TestCase):
    def test_rubric_weights_exact_sum_and_seven_keys(self) -> None:
        self.assertEqual(tuple(RUBRIC_WEIGHTS.keys()), CLIP_SIGNAL_KEYS)
        self.assertEqual(len(CLIP_SIGNAL_KEYS), 7)
        self.assertAlmostEqual(sum(RUBRIC_WEIGHTS.values()), 1.0, places=9)

    def test_candidate_generation_uses_analysis_and_excludes_heavy_unnecessary(self) -> None:
        segments = _make_segments()
        analysis_payload: dict[str, object] = {
            "key_moments": [
                {
                    "title": "Why short clips work",
                    "start_ms": 7200,
                    "end_ms": 46000,
                    "reason": "Actionable breakdown of retention.",
                    "segment_ids": ["seg-1", "seg-2", "seg-3", "seg-4"],
                },
                {
                    "title": "Filler greeting",
                    "start_ms": 47000,
                    "end_ms": 59000,
                    "reason": "Weak transition",
                    "segment_ids": ["seg-5"],
                },
            ],
            "topics": [
                {
                    "title": "Mic placement tip",
                    "start_ms": 47000,
                    "end_ms": 76000,
                    "summary": "Off-axis dynamic mic placement.",
                    "segment_ids": ["seg-5", "seg-6"],
                }
            ],
            "unnecessary_sections": [
                {"start_ms": 47000, "end_ms": 59000, "reason": "Off-topic tangent"}
            ],
        }
        seeds, source_mode, _ = generate_candidate_seeds(
            segments,
            duration_ms=76_000,
            analysis_payload=analysis_payload,
            target_min_ms=20_000,
            target_max_ms=60_000,
        )
        self.assertEqual(source_mode, "analysis_plus_transcript")
        titles = [seed.title_hint for seed in seeds]
        self.assertIn("Why short clips work", titles)
        self.assertNotIn("Filler greeting", titles)

    def test_candidate_generation_transcript_fallback(self) -> None:
        segments = _make_segments()
        seeds, source_mode, warnings = generate_candidate_seeds(
            segments,
            duration_ms=76_000,
            analysis_payload=None,
            target_min_ms=20_000,
            target_max_ms=45_000,
        )
        self.assertEqual(source_mode, "transcript_fallback")
        self.assertTrue(all(s.source_type == "transcript_fallback" for s in seeds))
        self.assertGreaterEqual(len(seeds), 2)
        self.assertTrue(any("fallback" in w.lower() for w in warnings))

    def test_boundary_refinement_snaps_weak_opener_and_preserves_original_bounds(self) -> None:
        segments = _make_segments()
        seed = ClipCandidateSeed(
            candidate_index=0,
            source_type="analysis_moment",
            raw_start_ms=7200,  # starts with "So why do short clips..."
            raw_end_ms=46000,
            title_hint="Short clip tension",
        )
        proposal = refine_candidate_boundaries(
            seed, segments, duration_ms=76_000, target_max_ms=60_000
        )
        # Weak continuation opener "So..." snapped back to seg-0 (0ms)
        self.assertEqual(proposal.start_ms, 0)
        self.assertEqual(proposal.original_start_ms, 0)
        self.assertEqual(proposal.original_end_ms, proposal.end_ms)
        self.assertLess(
            proposal.structure_markers.opening_start_ms,
            proposal.structure_markers.ending_end_ms,
        )
        self.assertIn("seg-0", proposal.segment_ids)

    def test_duration_suitability_and_heuristic_scoring(self) -> None:
        s_in, _ = compute_duration_suitability(35_000, target_min_ms=20_000, target_max_ms=60_000)
        s_short, _ = compute_duration_suitability(6_000, target_min_ms=20_000, target_max_ms=60_000)
        s_long, _ = compute_duration_suitability(110_000, target_min_ms=20_000, target_max_ms=60_000)
        self.assertEqual(s_in, 100.0)
        self.assertLess(s_short, 50.0)
        self.assertLess(s_long, 50.0)

        segments = _make_segments()
        seed = ClipCandidateSeed(
            candidate_index=0,
            source_type="analysis_moment",
            raw_start_ms=0,
            raw_end_ms=46000,
            title_hint="Retention mechanics",
        )
        proposal = refine_candidate_boundaries(seed, segments, duration_ms=76_000)
        scored = score_candidate_heuristically(proposal, target_min_ms=20_000, target_max_ms=60_000)
        self.assertGreater(scored.overall_score, 0.0)
        self.assertLessEqual(scored.overall_score, 100.0)
        expected_weighted = compute_weighted_overall_score(scored.signals.as_signal_dict())
        self.assertEqual(scored.overall_score, expected_weighted)
        self.assertTrue(len(scored.weaknesses) >= 1)

    def test_validator_sanitizes_virality_guarantees_and_rejects_unknown_indices(self) -> None:
        batch = LLMClipBatchEvaluation(
            evaluations=[
                LLMClipEvaluationItem(
                    candidate_index=0,
                    title_hint="Guaranteed viral hook",
                    hook_strength=90,
                    context_completeness=85,
                    standalone_value=88,
                    information_density=82,
                    storytelling_quality=80,
                    opening_and_ending_quality=86,
                    score_reasoning={"hook_strength": "This will go viral immediately."},
                    strengths=["Guaranteed views across shorts."],
                    weaknesses=["Slightly brisk pacing."],
                ),
                LLMClipEvaluationItem(
                    candidate_index=99,
                    title_hint="Hallucinated index",
                    hook_strength=50,
                    context_completeness=50,
                    standalone_value=50,
                    information_density=50,
                    storytelling_quality=50,
                    opening_and_ending_quality=50,
                ),
            ]
        )
        validated, warnings = validate_llm_clip_batch(batch, expected_indices={0})
        self.assertIn(0, validated)
        self.assertNotIn(99, validated)
        self.assertNotIn("viral", validated[0].title_hint.lower())
        self.assertNotIn("will go viral", validated[0].score_reasoning["hook_strength"].lower())
        self.assertTrue(any("out-of-range" in w.lower() for w in warnings))

        proposal = refine_candidate_boundaries(
            ClipCandidateSeed(
                candidate_index=0,
                source_type="analysis_moment",
                raw_start_ms=0,
                raw_end_ms=36000,
                title_hint="Hook",
            ),
            _make_segments(),
            duration_ms=76_000,
        )
        merged = merge_llm_evaluation(proposal, validated[0], target_min_ms=20_000, target_max_ms=60_000)
        self.assertEqual(merged.signals.duration_suitability, 100.0)

    def test_ranking_suppresses_iou_and_containment_duplicates_preserving_history(self) -> None:
        segments = _make_segments()
        proposals = [
            refine_candidate_boundaries(
                ClipCandidateSeed(
                    candidate_index=0,
                    source_type="analysis_moment",
                    raw_start_ms=0,
                    raw_end_ms=36000,
                    title_hint="Primary retention clip",
                ),
                segments,
                duration_ms=76_000,
            ),
            refine_candidate_boundaries(
                ClipCandidateSeed(
                    candidate_index=1,
                    source_type="topic_segment",
                    raw_start_ms=7200,
                    raw_end_ms=36000,
                    title_hint="Subset overlapping clip",
                ),
                segments,
                duration_ms=76_000,
            ),
            refine_candidate_boundaries(
                ClipCandidateSeed(
                    candidate_index=2,
                    source_type="topic_segment",
                    raw_start_ms=47000,
                    raw_end_ms=76000,
                    title_hint="Distinct mic placement clip",
                ),
                segments,
                duration_ms=76_000,
            ),
        ]
        scored = [score_candidate_heuristically(p) for p in proposals]
        # Force deterministic winner ordering for candidate 0 > candidate 1
        scored[0] = scored[0].model_copy(update={"overall_score": 88.5})
        scored[1] = scored[1].model_copy(update={"overall_score": 82.0})
        scored[2] = scored[2].model_copy(update={"overall_score": 84.0})

        self.assertGreaterEqual(compute_interval_containment(0, 36000, 7200, 36000), 0.65)
        self.assertGreaterEqual(compute_interval_iou(0, 36000, 7200, 36000), 0.45)

        ranked = rank_and_deduplicate_clips(scored, max_candidates=10)
        by_idx = {item.candidate_index: item for item in ranked}
        self.assertFalse(by_idx[0].is_suppressed)
        self.assertEqual(by_idx[0].rank_order, 1)
        self.assertFalse(by_idx[2].is_suppressed)
        self.assertEqual(by_idx[2].rank_order, 2)
        self.assertTrue(by_idx[1].is_suppressed)
        self.assertEqual(by_idx[1].suppressed_by_candidate_index, 0)
        self.assertIsNotNone(by_idx[1].suppression_reason)


if __name__ == "__main__":
    unittest.main()
