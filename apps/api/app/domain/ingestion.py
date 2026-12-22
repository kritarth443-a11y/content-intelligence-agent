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


class BrandAssetType(StrEnum):
    LOGO = "logo"
    INTRO = "intro"
    OUTRO = "outro"


class ExportAspectRatio(StrEnum):
    VERTICAL_9_16 = "9:16"
    LANDSCAPE_16_9 = "16:9"
    SQUARE_1_1 = "1:1"


class ExportBackgroundStyle(StrEnum):
    CROP_FILL = "crop_fill"
    FIT_SOLID = "fit_solid"
    FIT_BLUR = "fit_blur"


class ExportLogoPlacement(StrEnum):
    NONE = "none"
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"


class ExportResolution(StrEnum):
    R720P = "720p"
    R1080P = "1080p"
    R2160P = "2160p"


class ExportOutputFormat(StrEnum):
    MP4 = "mp4"
    WEBM = "webm"
    MOV = "mov"


class ExportQualityPreset(StrEnum):
    DRAFT = "draft"
    STANDARD = "standard"
    HIGH = "high"


class ExportJobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"
    EXPIRED = "expired"


class AuthTokenType(StrEnum):
    EMAIL_VERIFICATION = "email_verification"
    PASSWORD_RESET = "password_reset"


class PlanCode(StrEnum):
    FREE = "free"
    PRO = "pro"
    TEAM = "team"


class SubscriptionStatus(StrEnum):
    FREE = "free"
    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    INCOMPLETE = "incomplete"


class BillingProviderType(StrEnum):
    NONE = "none"
    STRIPE = "stripe"
    RAZORPAY = "razorpay"
    MANUAL = "manual"


class WebhookEventStatus(StrEnum):
    RECEIVED = "received"
    PROCESSED = "processed"
    IGNORED = "ignored"
    FAILED = "failed"


class StyleBlueprintStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"
    ARCHIVED = "archived"


class StyleReferenceVideoStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    EXTRACTING = "extracting"
    COMPLETED = "completed"
    FAILED = "failed"
    CLEANED_UP = "cleaned_up"


class StyleCoachingStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class StyleActionStatus(StrEnum):
    OPEN = "open"
    APPLIED = "applied"
    DISMISSED = "dismissed"


class CostCategory(StrEnum):
    LLM_ANALYSIS = "llm_analysis"
    LLM_CLIPS = "llm_clips"
    LLM_PUBLISHING = "llm_publishing"
    LLM_STYLE_COACH = "llm_style_coach"
    TRANSCRIPTION = "transcription"
    COMPUTE_MEDIA = "compute_media"
    VIDEO_EXPORT = "video_export"
    STORAGE = "storage"


class CostUnitKind(StrEnum):
    TOKENS = "tokens"
    SECONDS = "seconds"
    BYTES = "bytes"
    REQUEST = "request"


class DeadLetterJobStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    REPLAYED = "replayed"
    DISCARDED = "discarded"


class FeedbackCategory(StrEnum):
    BUG = "bug"
    FEATURE_REQUEST = "feature_request"
    QUALITY_ISSUE = "quality_issue"
    BILLING_QUESTION = "billing_question"
    OTHER = "other"


class FeedbackSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FeedbackStatus(StrEnum):
    OPEN = "open"
    TRIAGED = "triaged"
    RESOLVED = "resolved"
    WONT_FIX = "wont_fix"


