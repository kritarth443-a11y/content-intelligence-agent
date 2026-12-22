from __future__ import annotations

from enum import StrEnum


class VideoStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class VideoAssetKind(StrEnum):
    SOURCE = "source"
    AUDIO = "audio"
    THUMBNAIL = "thumbnail"
    EXPORT = "export"


class PipelineJobStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class TranscriptStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AnalysisStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class ReviewDecisionStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DISMISSED = "dismissed"


class ClipRunStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class ClipReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ClipSourceType(StrEnum):
    ANALYSIS_MOMENT = "analysis_moment"
    TOPIC_SEGMENT = "topic_segment"
    TRANSCRIPT_FALLBACK = "transcript_fallback"


class PublishingStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class PublishingApprovalStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    NEEDS_REVISION = "needs_revision"


class PublishingVideoPurpose(StrEnum):
    EDUCATIONAL = "educational"
    COMMENTARY = "commentary"
    STORYTELLING = "storytelling"
    PRODUCT_DEMO = "product_demo"
    PODCAST_INTERVIEW = "podcast_interview"
    TUTORIAL = "tutorial"
    NEWS_ANALYSIS = "news_analysis"
    GENERAL = "general"


class PublishingPlatform(StrEnum):
    YOUTUBE_SHORTS = "youtube_shorts"
    INSTAGRAM_REELS = "instagram_reels"
    TIKTOK = "tiktok"
    LINKEDIN = "linkedin"
    YOUTUBE_LONG = "youtube_long"
    X_TWITTER = "x_twitter"


class PublishingTone(StrEnum):
    NEUTRAL = "neutral"
    INFORMATIVE = "informative"
    CONVERSATIONAL = "conversational"
    DIRECT = "direct"


class PublishingChangeType(StrEnum):
    AI_GENERATED = "ai_generated"
    AI_REGENERATED_SECTION = "ai_regenerated_section"
    USER_SAVED = "user_saved"
    APPROVED = "approved"
    REVERTED = "reverted"


