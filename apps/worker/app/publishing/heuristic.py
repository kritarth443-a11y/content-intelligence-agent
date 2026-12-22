from __future__ import annotations

from collections.abc import Sequence
import re

from app.publishing.schemas import (
    ALL_PLATFORMS,
    CTAOption,
    CTAType,
    CaptionItem,
    CaptionSet,
    DescriptionDraft,
    HashtagItem,
    HashtagSet,
    HookOption,
    PlatformCaptionItem,
    PlatformName,
    PublishingContentResult,
    PublishingTone,
    TitleOption,
    VideoPurpose,
)
from app.publishing.validator import GENERIC_SPAM_HASHTAGS, validate_and_ground_publishing

_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "also",
        "because",
        "before",
        "being",
        "could",
        "every",
        "first",
        "going",
        "great",
        "have",
        "here",
        "into",
        "just",
        "like",
        "make",
        "more",
        "most",
        "only",
        "other",
        "really",
        "should",
        "some",
        "such",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "thing",
        "think",
        "this",
        "those",
        "through",
        "very",
        "want",
        "what",
        "when",
        "where",
        "which",
        "while",
        "with",
        "would",
        "your",
    }
)

_PURPOSE_CTAS: dict[VideoPurpose, list[tuple[CTAType, str, str]]] = {
    "educational": [
        (
            "save_reference",
            "Save this breakdown so you can revisit the key steps later.",
            "Supports educational retention without pushy hype.",
        ),
        (
            "discussion_question",
            "Which part of this concept made the biggest difference in your workflow?",
            "Invites thoughtful peer discussion around the lesson.",
        ),
        (
            "watch_full_video",
            "Watch the full recording for the complete walkthrough and context.",
            "Directs curious learners back to the full long-form explanation.",
        ),
    ],
    "tutorial": [
        (
            "apply_step",
            "Try this step in your own setup and share what worked or broke.",
            "Matches hands-on tutorial intent with practical experimentation.",
        ),
        (
            "save_reference",
            "Bookmark this clip to keep the checklist handy while implementing.",
            "Gives builders a clear reason to keep the tutorial step.",
        ),
        (
            "watch_full_video",
            "See the full tutorial for surrounding setup details and edge cases.",
            "Connects short-form tip to full step-by-step guide.",
        ),
    ],
    "product_demo": [
        (
            "comment_takeaway",
            "What use case would you test first with this workflow?",
            "Collects real viewer feedback on the demonstrated feature.",
        ),
        (
            "watch_full_video",
            "Watch the full demo to see the end-to-end workflow in context.",
            "Helps interested viewers evaluate the complete demo.",
        ),
        (
            "share_with_peer",
            "Share this with a teammate exploring better tooling for this task.",
            "Encourages organic peer sharing inside relevant teams.",
        ),
    ],
    "podcast_interview": [
        (
            "discussion_question",
            "Do you agree with this perspective, or would you approach it differently?",
            "Fosters conversation around the guest's viewpoint.",
        ),
        (
            "watch_full_video",
            "Watch the full conversation for the complete context behind this point.",
            "Preserves nuance by linking back to the full interview.",
        ),
        (
            "follow_series",
            "Follow for more grounded clips from this interview series.",
            "Helps interested listeners discover future episodes.",
        ),
    ],
}


def _extract_sentences(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]
    return parts or ([text.strip()] if text.strip() else ["Grounded clip highlight."])


def _extract_topic_keywords(text: str, *, title_hint: str, limit: int = 6) -> list[str]:
    freq: dict[str, int] = {}
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]{3,24}", f"{title_hint} {text}"):
        lower = word.lower()
        if lower in _STOPWORDS or f"#{lower}" in GENERIC_SPAM_HASHTAGS:
            continue
        freq[lower] = freq.get(lower, 0) + 1
    ranked = sorted(freq.items(), key=lambda item: (-item[1], item[0]))
    return [word for word, _ in ranked[:limit]]


def heuristic_generate_publishing(
    *,
    title_hint: str,
    opening_hook_excerpt: str,
    transcript_excerpt: str,
    segment_ids: Sequence[str],
    video_purpose: VideoPurpose = "educational",
    target_platforms: Sequence[PlatformName] | None = None,
    tone: PublishingTone = "informative",
    audience: str | None = None,
    analysis_summary: str | None = None,
    topic_labels: Sequence[str] = (),
) -> PublishingContentResult:
    """Deterministic zero-API fallback grounded strictly in the clip's transcript & context."""
    platforms: list[PlatformName] = list(target_platforms or ("youtube_shorts", "instagram_reels", "linkedin"))
    if not platforms:
        platforms = ["youtube_shorts"]

    segs = list(dict.fromkeys(s for s in segment_ids if s))
    if not segs:
        segs = []

    sentences = _extract_sentences(transcript_excerpt)
    lead = opening_hook_excerpt.strip() or sentences[0]
    lead_clean = lead.rstrip(".!?")
    core_title = (title_hint.strip() or lead_clean[:72]).strip()
    audience_note = audience.strip() if audience and audience.strip() else "General creators and practitioners"

    tone_prefix = {
        "neutral": "Key takeaway:",
        "informative": "Breakdown:",
        "conversational": "Here is the core point:",
        "direct": "Core point:",
    }.get(tone, "Breakdown:")

    hooks = [
        HookOption(
            id="hook-1",
            style="direct_value",
            text=f"{lead_clean}."[:260],
            grounded_segment_ids=segs[:2],
            rationale="Opens directly on the clip's strongest grounded statement.",
        ),
        HookOption(
            id="hook-2",
            style="question",
            text=f"How does {core_title.lower()} actually work in practice?"[:260],
            grounded_segment_ids=segs[:2],
            rationale="Frames the clip topic as an approachable question without hype.",
        ),
        HookOption(
            id="hook-3",
            style="curiosity_gap",
            text=f"Most people overlook this detail about {core_title}."[:260],
            grounded_segment_ids=segs[:2],
            rationale="Highlights the specific detail covered in the middle of the clip.",
        ),
        HookOption(
            id="hook-4",
            style="contrarian",
            text=f"Why {core_title.lower()} is less about shortcuts and more about structure."[:260],
            grounded_segment_ids=segs[:2],
            rationale="Positions the grounded point cleanly against vague advice.",
        ),
    ]

    titles: list[TitleOption] = []
    for idx, platform in enumerate(platforms, start=1):
        if platform in {"youtube_shorts", "youtube_long"}:
            t_text = f"{core_title}"[:95]
        elif platform == "linkedin":
            t_text = f"{tone_prefix} {core_title}"[:140]
        elif platform == "x_twitter":
            t_text = f"{core_title} — grounded takeaway"[:260]
        else:
            t_text = f"{core_title} ({video_purpose.replace('_', ' ')})"[:115]
        titles.append(
            TitleOption(
                id=f"title-{idx}",
                platform=platform,
                audience_focus=audience_note,
                text=t_text,
                grounded_segment_ids=segs[:2],
            )
        )

    short_caption = CaptionItem(
        text=f"{core_title} — {sentences[0]}"[:420],
        grounded_segment_ids=segs[:2],
    )
    long_body = " ".join(sentences[:4]) if len(sentences) > 1 else transcript_excerpt.strip()
    if analysis_summary and analysis_summary.strip():
        context_note = f"Context from the full video: {analysis_summary.strip()[:260]}"
    else:
        context_note = "Excerpted directly from the approved clip segments."
    long_caption = CaptionItem(
        text=f"{core_title}\n\n{long_body}\n\n{context_note}"[:2000],
        grounded_segment_ids=segs,
    )
    informative_caption = CaptionItem(
        text=f"{tone_prefix} {core_title}. {sentences[0]}"[:900],
        grounded_segment_ids=segs,
    )
    conversational_caption = CaptionItem(
        text=f"Worth noting from this moment: {sentences[0]} What stands out most to you here?"[:900],
        grounded_segment_ids=segs[:2],
    )

    platform_specific: dict[PlatformName, PlatformCaptionItem] = {}
    for platform in platforms:
        if platform == "x_twitter":
            p_text = f"{core_title}: {sentences[0]}"[:265]
        elif platform == "linkedin":
            p_text = f"{core_title}\n\n{long_body[:900]}\n\n{context_note}"[:1800]
        else:
            p_text = f"{core_title}\n\n{sentences[0]}"[:1200]
        platform_specific[platform] = PlatformCaptionItem(
            platform=platform,
            text=p_text,
            grounded_segment_ids=segs,
        )

    bullets = [s[:220] for s in sentences[:3]]
    description = DescriptionDraft(
        text=(
            f"Clip summary: {core_title}.\n\n"
            f"Transcript context: {long_body[:900]}\n\n"
            "Generated with heuristic fallback grounded directly in the clip transcript."
        ),
        summary_bullets=bullets,
        grounded_segment_ids=segs,
        unsupported_claim_flags=[],
    )

    topic_words = list(topic_labels[:3]) + _extract_topic_keywords(
        transcript_excerpt, title_hint=core_title, limit=6
    )
    hashtag_items: list[HashtagItem] = []
    seen_kw: set[str] = set()
    for word in topic_words:
        clean_kw = re.sub(r"[^A-Za-z0-9]", "", word)
        if len(clean_kw) < 3 or clean_kw.lower() in seen_kw:
            continue
        seen_kw.add(clean_kw.lower())
        hashtag_items.append(
            HashtagItem(
                tag=f"#{clean_kw.lower()}",
                category="topic",
                relevance_reason=f"Derived directly from clip topic keyword '{clean_kw}'.",
            )
        )
    if len(hashtag_items) < 2:
        hashtag_items.append(
            HashtagItem(
                tag=f"#{video_purpose.replace('_', '')}",
                category="format",
                relevance_reason="Reflects the selected video purpose.",
            )
        )
    hashtag_set = HashtagSet(
        tags=hashtag_items,
        platform_sets={p: [h.tag for h in hashtag_items] for p in platforms if p in ALL_PLATFORMS},
        rejected_tags=[],
    )

    cta_templates = _PURPOSE_CTAS.get(video_purpose, _PURPOSE_CTAS["educational"])
    ctas = [
        CTAOption(
            id=f"cta-{idx}",
            cta_type=cta_type,
            text=cta_text,
            fits_purpose_reason=reason,
        )
        for idx, (cta_type, cta_text, reason) in enumerate(cta_templates, start=1)
    ]

    raw_result = PublishingContentResult(
        hooks=hooks,
        titles=titles,
        captions=CaptionSet(
            short=short_caption,
            long=long_caption,
            informative=informative_caption,
            conversational=conversational_caption,
            platform_specific=platform_specific,
        ),
        description=description,
        hashtags=hashtag_set,
        ctas=ctas,
        validation_warnings=[
            "Generated using deterministic local heuristic fallback (non-LLM)."
        ],
    )

    source_corpus = "\n".join(
        part
        for part in (
            transcript_excerpt,
            opening_hook_excerpt,
            title_hint,
            analysis_summary or "",
        )
        if part
    )
    return validate_and_ground_publishing(
        raw_result,
        valid_segment_ids=set(segs),
        source_corpus=source_corpus,
        target_platforms=platforms,
    )
