from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PUBLISHING_PROMPT_VERSION = "p8-v1"
PUBLISHING_SCHEMA_VERSION = "1.0.0"

PlatformName = Literal[
    "youtube_shorts",
    "instagram_reels",
    "tiktok",
    "linkedin",
    "youtube_long",
    "x_twitter",
]

VideoPurpose = Literal[
    "educational",
    "commentary",
    "storytelling",
    "product_demo",
    "podcast_interview",
    "tutorial",
    "news_analysis",
    "general",
]
PublishingVideoPurpose = VideoPurpose

PublishingTone = Literal["neutral", "informative", "conversational", "direct"]
PlatformLimitStatus = Literal["within_limit", "near_limit", "over_limit"]
HookStyle = Literal[
    "question",
    "contrarian",
    "curiosity_gap",
    "bold_claim",
    "direct_value",
    "story_open",
]
SectionKey = Literal["hooks", "titles", "captions", "description", "hashtags", "ctas"]
CTAType = Literal[
    "discussion_question",
    "save_reference",
    "watch_full_video",
    "follow_series",
    "share_with_peer",
    "apply_step",
    "comment_takeaway",
]
HashtagCategory = Literal["topic", "niche", "format", "broad"]

ALL_PLATFORMS: tuple[PlatformName, ...] = (
    "youtube_shorts",
    "instagram_reels",
    "tiktok",
    "linkedin",
    "youtube_long",
    "x_twitter",
)

# Soft UX reference guides only — NOT rigid guarantees of external platform API limits.
PLATFORM_TITLE_SOFT_LIMITS: dict[str, int] = {
    "youtube_shorts": 100,
    "youtube_long": 100,
    "instagram_reels": 120,
    "tiktok": 150,
    "linkedin": 150,
    "x_twitter": 280,
}

# Soft UX reference guides for captions/posts across platforms.
PLATFORM_CAPTION_SOFT_LIMITS: dict[str, int] = {
    "youtube_shorts": 1000,
    "youtube_long": 5000,
    "instagram_reels": 2200,
    "tiktok": 2200,
    "linkedin": 3000,
    "x_twitter": 280,
}

PLATFORM_MAX_HASHTAGS: dict[str, int] = {
    "youtube_shorts": 5,
    "youtube_long": 5,
    "instagram_reels": 8,
    "tiktok": 6,
    "linkedin": 5,
    "x_twitter": 3,
}


def _strip_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


class HookOption(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    style: HookStyle
    text: str = Field(min_length=3, max_length=280)
    grounded_segment_ids: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=3, max_length=400)

    @field_validator("id", "text", "rationale")
    @classmethod
    def _clean_text(cls, value: str, info) -> str:  # type: ignore[no-untyped-def]
        return _strip_non_empty(value, info.field_name)


class TitleOption(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    platform: PlatformName
    audience_focus: str = Field(min_length=2, max_length=140)
    text: str = Field(min_length=3, max_length=360)
    char_count: int = Field(default=0, ge=0)
    platform_limit_status: PlatformLimitStatus = "within_limit"
    grounded_segment_ids: list[str] = Field(default_factory=list)

    @field_validator("id", "audience_focus", "text")
    @classmethod
    def _clean_text(cls, value: str, info) -> str:  # type: ignore[no-untyped-def]
        return _strip_non_empty(value, info.field_name)


class CaptionItem(BaseModel):
    text: str = Field(min_length=3, max_length=5500)
    char_count: int = Field(default=0, ge=0)
    grounded_segment_ids: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _strip_non_empty(value, "text")


class PlatformCaptionItem(BaseModel):
    platform: PlatformName
    text: str = Field(min_length=3, max_length=5500)
    char_count: int = Field(default=0, ge=0)
    platform_limit_status: PlatformLimitStatus = "within_limit"
    grounded_segment_ids: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _strip_non_empty(value, "text")


class CaptionSet(BaseModel):
    short: CaptionItem
    long: CaptionItem
    informative: CaptionItem
    conversational: CaptionItem
    platform_specific: dict[PlatformName, PlatformCaptionItem] = Field(default_factory=dict)


class DescriptionDraft(BaseModel):
    text: str = Field(min_length=5, max_length=6000)
    summary_bullets: list[str] = Field(default_factory=list)
    grounded_segment_ids: list[str] = Field(default_factory=list)
    unsupported_claim_flags: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return _strip_non_empty(value, "text")


class HashtagItem(BaseModel):
    tag: str = Field(min_length=2, max_length=64)
    category: HashtagCategory = "topic"
    relevance_reason: str = Field(min_length=2, max_length=240)

    @field_validator("tag", "relevance_reason")
    @classmethod
    def _clean_text(cls, value: str, info) -> str:  # type: ignore[no-untyped-def]
        return _strip_non_empty(value, info.field_name)


class RejectedHashtagItem(BaseModel):
    tag: str = Field(min_length=1, max_length=80)
    reason: str = Field(min_length=2, max_length=240)


class HashtagSet(BaseModel):
    tags: list[HashtagItem] = Field(default_factory=list)
    platform_sets: dict[PlatformName, list[str]] = Field(default_factory=dict)
    rejected_tags: list[RejectedHashtagItem] = Field(default_factory=list)


class CTAOption(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    cta_type: CTAType
    text: str = Field(min_length=3, max_length=320)
    fits_purpose_reason: str = Field(min_length=3, max_length=320)

    @field_validator("id", "text", "fits_purpose_reason")
    @classmethod
    def _clean_text(cls, value: str, info) -> str:  # type: ignore[no-untyped-def]
        return _strip_non_empty(value, info.field_name)


class PublishingContentResult(BaseModel):
    hooks: list[HookOption] = Field(min_length=3)
    titles: list[TitleOption] = Field(min_length=1)
    captions: CaptionSet
    description: DescriptionDraft
    hashtags: HashtagSet
    ctas: list[CTAOption] = Field(min_length=2)
    validation_warnings: list[str] = Field(default_factory=list)
    prompt_version: str = PUBLISHING_PROMPT_VERSION
    schema_version: str = PUBLISHING_SCHEMA_VERSION


class HooksSectionPayload(BaseModel):
    hooks: list[HookOption] = Field(min_length=3)


class TitlesSectionPayload(BaseModel):
    titles: list[TitleOption] = Field(min_length=1)


class CaptionsSectionPayload(BaseModel):
    captions: CaptionSet


class DescriptionSectionPayload(BaseModel):
    description: DescriptionDraft


class HashtagsSectionPayload(BaseModel):
    hashtags: HashtagSet


class CTAsSectionPayload(BaseModel):
    ctas: list[CTAOption] = Field(min_length=2)


def get_publishing_json_schema() -> dict[str, object]:
    return PublishingContentResult.model_json_schema()
