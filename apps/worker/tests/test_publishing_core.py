from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from app.publishing.exporters import (  # noqa: E402
    export_project_bundle,
    export_single_package,
    sanitize_export_filename,
)
from app.publishing.heuristic import heuristic_generate_publishing  # noqa: E402
from app.publishing.schemas import (  # noqa: E402
    CTAOption,
    CaptionItem,
    CaptionSet,
    DescriptionDraft,
    HashtagItem,
    HashtagSet,
    HookOption,
    PLATFORM_CAPTION_SOFT_LIMITS,
    PLATFORM_TITLE_SOFT_LIMITS,
    PlatformCaptionItem,
    PublishingContentResult,
    TitleOption,
)
from app.publishing.validator import (  # noqa: E402
    compute_limit_status,
    validate_and_ground_publishing,
)


class Phase8PublishingCoreTests(unittest.TestCase):
    def test_deterministic_char_count_and_platform_limit_status_recomputation(self) -> None:
        short_title = "Short grounded title"
        long_yt_title = "X" * (PLATFORM_TITLE_SOFT_LIMITS["youtube_shorts"] + 15)
        near_x_caption = "A" * int(PLATFORM_CAPTION_SOFT_LIMITS["x_twitter"] * 0.9)

        c1, s1 = compute_limit_status(short_title, soft_limit=100)
        c2, s2 = compute_limit_status(long_yt_title, soft_limit=100)
        c3, s3 = compute_limit_status(near_x_caption, soft_limit=280)
        self.assertEqual((c1, s1), (len(short_title), "within_limit"))
        self.assertEqual((c2, s2), (len(long_yt_title), "over_limit"))
        self.assertEqual((c3, s3), (len(near_x_caption), "near_limit"))

        raw = PublishingContentResult(
            hooks=[
                HookOption(
                    id="h1",
                    style="question",
                    text="How do small teams ship reliable AI video pipelines?",
                    grounded_segment_ids=["seg-1", "seg-fake"],
                    rationale="Grounded in opening hook.",
                ),
                HookOption(
                    id="h2",
                    style="direct_value",
                    text="Stop skipping grounding validation in LLM outputs.",
                    grounded_segment_ids=["seg-1"],
                    rationale="Core takeaway.",
                ),
                HookOption(
                    id="h3",
                    style="curiosity_gap",
                    text="The quiet failure mode in automated clip pipelines.",
                    grounded_segment_ids=["seg-2"],
                    rationale="Explains edge case.",
                ),
            ],
            titles=[
                TitleOption(
                    id="t1",
                    platform="youtube_shorts",
                    audience_focus="Engineers",
                    text=long_yt_title,
                    char_count=5,
                    platform_limit_status="within_limit",
                    grounded_segment_ids=["seg-1", "bad-seg"],
                )
            ],
            captions=CaptionSet(
                short=CaptionItem(text="Short summary caption.", char_count=1, grounded_segment_ids=["seg-1"]),
                long=CaptionItem(text="Long grounded walkthrough caption.", char_count=1, grounded_segment_ids=["seg-1"]),
                informative=CaptionItem(text="Informative overview caption.", char_count=1, grounded_segment_ids=["seg-1"]),
                conversational=CaptionItem(text="Curious how you handle this?", char_count=1, grounded_segment_ids=["seg-1"]),
                platform_specific={
                    "x_twitter": PlatformCaptionItem(
                        platform="x_twitter",
                        text=near_x_caption,
                        char_count=1,
                        platform_limit_status="within_limit",
                        grounded_segment_ids=["seg-1"],
                    )
                },
            ),
            description=DescriptionDraft(
                text="Walkthrough of grounded video pipelines.",
                summary_bullets=["Validate segment IDs."],
                grounded_segment_ids=["seg-1", "missing-seg"],
            ),
            hashtags=HashtagSet(
                tags=[
                    HashtagItem(tag="#AIWorkflows", category="topic", relevance_reason="Core subject"),
                ]
            ),
            ctas=[
                CTAOption(
                    id="c1",
                    cta_type="discussion_question",
                    text="What validation check caught your worst bug?",
                    fits_purpose_reason="Encourages engineering discussion.",
                ),
                CTAOption(
                    id="c2",
                    cta_type="save_reference",
                    text="Save this checklist for your next pipeline review.",
                    fits_purpose_reason="Educational reference.",
                ),
            ],
        )

        validated = validate_and_ground_publishing(
            raw,
            valid_segment_ids={"seg-1", "seg-2"},
            source_corpus="Small teams ship reliable AI video pipelines by validating grounding.",
            target_platforms=("youtube_shorts", "x_twitter"),
        )

        self.assertEqual(validated.titles[0].char_count, len(long_yt_title))
        self.assertEqual(validated.titles[0].platform_limit_status, "over_limit")
        self.assertEqual(validated.titles[0].grounded_segment_ids, ["seg-1"])
        self.assertEqual(validated.hooks[0].grounded_segment_ids, ["seg-1"])
        self.assertEqual(validated.description.grounded_segment_ids, ["seg-1"])
        self.assertEqual(validated.captions.short.char_count, len("Short summary caption."))
        self.assertEqual(
            validated.captions.platform_specific["x_twitter"].platform_limit_status,
            "near_limit",
        )
        self.assertTrue(any("invalid_grounded_segment_ids" in w for w in validated.validation_warnings))

    def test_unsupported_numeric_claims_and_virality_guarantees_flagged(self) -> None:
        base = heuristic_generate_publishing(
            title_hint="Audio Extraction Basics",
            opening_hook_excerpt="Clean 16 kHz mono WAV extraction keeps transcripts consistent.",
            transcript_excerpt="Clean 16 kHz mono WAV extraction keeps transcripts consistent.",
            segment_ids=["seg-1"],
            target_platforms=("youtube_shorts",),
        )
        tampered = base.model_copy(
            update={
                "description": base.description.model_copy(
                    update={
                        "text": "85% of founders fail without this workflow and it costs $10,000.",
                    }
                ),
                "hooks": [
                    base.hooks[0].model_copy(
                        update={"text": "Guaranteed viral method that will get 1M views overnight."}
                    ),
                    *base.hooks[1:],
                ],
            }
        )

        validated = validate_and_ground_publishing(
            tampered,
            valid_segment_ids={"seg-1"},
            source_corpus="Clean 16 kHz mono WAV extraction keeps transcripts consistent.",
            target_platforms=("youtube_shorts",),
        )

        self.assertTrue(
            any("85%" in f for f in validated.description.unsupported_claim_flags)
        )
        self.assertTrue(
            any("$10,000" in f for f in validated.description.unsupported_claim_flags)
        )
        self.assertNotIn("guaranteed viral", validated.hooks[0].text.lower())
        self.assertTrue(any("virality_guarantee_removed" in w for w in validated.validation_warnings))

    def test_hashtag_hygiene_dedup_spam_denylist_and_caps(self) -> None:
        base = heuristic_generate_publishing(
            title_hint="Creator Workflow",
            opening_hook_excerpt="Document every edit carefully.",
            transcript_excerpt="Document every edit carefully across creator workflows.",
            segment_ids=["seg-1"],
            target_platforms=("x_twitter", "youtube_shorts"),
        )
        stuffed = base.model_copy(
            update={
                "hashtags": HashtagSet(
                    tags=[
                        HashtagItem(tag=" #CreatorWorkflow ", category="topic", relevance_reason="Main topic"),
                        HashtagItem(tag="#creatorworkflow", category="topic", relevance_reason="Duplicate case"),
                        HashtagItem(tag="#viral", category="broad", relevance_reason="Spam"),
                        HashtagItem(tag="#fyp", category="broad", relevance_reason="Spam"),
                        HashtagItem(tag="#foryoupage", category="broad", relevance_reason="Spam"),
                        HashtagItem(tag="#VideoEditing", category="niche", relevance_reason="Domain"),
                        HashtagItem(tag="#bad tag!", category="topic", relevance_reason="Invalid"),
                        HashtagItem(tag="#PodcastPrep", category="niche", relevance_reason="Topic"),
                        HashtagItem(tag="#AudioQuality", category="niche", relevance_reason="Topic"),
                    ],
                    platform_sets={"x_twitter": ["#viral", "#CreatorWorkflow", "#VideoEditing", "#PodcastPrep", "#AudioQuality"]},
                )
            }
        )

        validated = validate_and_ground_publishing(
            stuffed,
            valid_segment_ids={"seg-1"},
            source_corpus="Document every edit carefully across creator workflows.",
            target_platforms=("x_twitter", "youtube_shorts"),
        )

        kept_tags = [t.tag for t in validated.hashtags.tags]
        self.assertIn("#CreatorWorkflow", kept_tags)
        self.assertNotIn("#viral", [t.lower() for t in kept_tags])
        self.assertNotIn("#fyp", [t.lower() for t in kept_tags])
        self.assertEqual(len([t for t in kept_tags if t.lower() == "#creatorworkflow"]), 1)
        self.assertLessEqual(len(validated.hashtags.platform_sets["x_twitter"]), 3)
        rejected_lower = {r.tag.lower() for r in validated.hashtags.rejected_tags}
        self.assertTrue({"#viral", "#fyp", "#foryoupage"}.issubset(rejected_lower))

    def test_heuristic_fallback_covers_all_caption_modes_and_exports(self) -> None:
        result = heuristic_generate_publishing(
            title_hint="Structured Output Repair Loops",
            opening_hook_excerpt="Bounded JSON repair avoids throwing away valid LLM work.",
            transcript_excerpt="Bounded JSON repair avoids throwing away valid LLM work. Keep prompts focused and deterministic.",
            segment_ids=["seg-10", "seg-11"],
            video_purpose="tutorial",
            target_platforms=("youtube_shorts", "instagram_reels", "linkedin", "x_twitter"),
            tone="direct",
            audience="Backend developers",
        )

        self.assertGreaterEqual(len(result.hooks), 3)
        self.assertEqual(len(result.titles), 4)
        self.assertTrue(result.captions.short.text)
        self.assertTrue(result.captions.long.text)
        self.assertTrue(result.captions.informative.text)
        self.assertTrue(result.captions.conversational.text)
        self.assertEqual(
            set(result.captions.platform_specific.keys()),
            {"youtube_shorts", "instagram_reels", "linkedin", "x_twitter"},
        )
        self.assertGreaterEqual(len(result.ctas), 2)

        pkg_dict = {
            "clip_id": "clip-1",
            "clip_title": "Structured Output Repair Loops",
            "approval_status": "approved",
            "video_purpose": "tutorial",
            "tone": "direct",
            "revision_number": 1,
            "provider": "fake",
            "model": "heuristic",
            **result.model_dump(),
        }
        for fmt in ("json", "md", "txt"):
            body, mime, filename = export_single_package(pkg_dict, fmt)  # type: ignore[arg-type]
            self.assertTrue(body)
            self.assertIn("charset=utf-8", mime)
            self.assertTrue(filename.endswith(f".{fmt}"))
            if fmt == "json":
                parsed = json.loads(body)
                self.assertEqual(parsed["clip_id"], "clip-1")

        bundle_body, _, bundle_name = export_project_bundle("My Creator Project", [pkg_dict], "md")
        self.assertIn("# Publishing Bundle", bundle_body)
        self.assertEqual(bundle_name, "my-creator-project-publishing-bundle.md")

        unsafe_name = sanitize_export_filename("../../etc/passwd\r\nSet-Cookie: bad", "txt")
        self.assertNotIn("..", unsafe_name)
        self.assertNotIn("/", unsafe_name)
        self.assertNotIn("\r", unsafe_name)
        self.assertNotIn("\n", unsafe_name)
        self.assertTrue(unsafe_name.endswith(".txt"))


if __name__ == "__main__":
    unittest.main()
