from __future__ import annotations

import unittest

from app.clips.boundaries import refine_candidate_boundaries
from app.clips.prompts import build_clip_scoring_prompt
from app.clips.schemas import ClipCandidateSeed
from app.intelligence.prep import RawTranscriptSegmentInput


class Phase13EducationModeTests(unittest.TestCase):
    def _make_segments(self) -> list[RawTranscriptSegmentInput]:
        return [
            RawTranscriptSegmentInput(
                segment_id="s1",
                segment_index=0,
                start_ms=0,
                end_ms=10_000,
                text="Toh basically Newton ka second law formula dekhte hain.",
            ),
            RawTranscriptSegmentInput(
                segment_id="s2",
                segment_index=1,
                start_ms=10_000,
                end_ms=20_000,
                text="Step 1 mein force ko mass into acceleration likhte hain.",
            ),
            RawTranscriptSegmentInput(
                segment_id="s3",
                segment_index=2,
                start_ms=20_000,
                end_ms=30_000,
                text="Therefore acceleration inversely proportional hota hai mass ke.",
            ),
            RawTranscriptSegmentInput(
                segment_id="s4",
                segment_index=3,
                start_ms=30_000,
                end_ms=40_000,
                text="Next topic shuru karte hain.",
            ),
        ]

    def test_education_mode_extends_derivation_span(self) -> None:
        segs = self._make_segments()
        seed = ClipCandidateSeed(
            candidate_index=0,
            source_type="analysis_moment",
            raw_start_ms=0,
            raw_end_ms=10_000,
            title_hint="Newton Law",
            segment_ids=["s1"],
        )
        edu = refine_candidate_boundaries(
            seed, segs, duration_ms=40_000, target_max_ms=60_000, creator_mode="education"
        )
        gen = refine_candidate_boundaries(
            seed, segs, duration_ms=40_000, target_max_ms=60_000, creator_mode="general"
        )
        self.assertGreaterEqual(edu.end_ms, 30_000)
        self.assertEqual(gen.end_ms, 10_000)
        self.assertIn("s3", edu.segment_ids)

    def test_education_mode_warns_when_derivation_exceeds_max(self) -> None:
        segs = self._make_segments()
        seed = ClipCandidateSeed(
            candidate_index=0,
            source_type="analysis_moment",
            raw_start_ms=0,
            raw_end_ms=10_000,
            title_hint="Newton Law",
            segment_ids=["s1"],
        )
        edu = refine_candidate_boundaries(
            seed, segs, duration_ms=40_000, target_max_ms=10_000, creator_mode="education"
        )
        self.assertTrue(any("Education boundary warning" in w for w in edu.boundary_warnings))

    def test_education_prompt_includes_guidance_only_in_education_mode(self) -> None:
        segs = self._make_segments()
        seed = ClipCandidateSeed(
            candidate_index=0,
            source_type="analysis_moment",
            raw_start_ms=0,
            raw_end_ms=20_000,
            title_hint="Formula",
            segment_ids=["s1", "s2"],
        )
        proposal = refine_candidate_boundaries(seed, segs, duration_ms=40_000)
        edu_sys, _ = build_clip_scoring_prompt(
            [proposal], target_min_ms=20_000, target_max_ms=60_000, creator_mode="education"
        )
        gen_sys, _ = build_clip_scoring_prompt(
            [proposal], target_min_ms=20_000, target_max_ms=60_000, creator_mode="general"
        )
        self.assertIn("EDUCATION CREATOR MODE", edu_sys)
        self.assertNotIn("EDUCATION CREATOR MODE", gen_sys)


if __name__ == "__main__":
    unittest.main()
