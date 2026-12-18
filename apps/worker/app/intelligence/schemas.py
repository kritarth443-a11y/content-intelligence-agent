from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class TimestampEvidence(BaseModel):
    """Grounded citation linking an AI insight back to immutable transcript segments."""

    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    segment_ids: list[str] = Field(min_length=1, max_length=100)
    verbatim_excerpt: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def check_ordered_timestamps(self) -> TimestampEvidence:
        if self.end_ms < self.start_ms:
            raise ValueError("evidence.end_ms must be greater than or equal to evidence.start_ms")
        return self


class TopicItem(BaseModel):
    """Section 6.2 extracted topic, subtopics, topic shifts, and repeated theme marker."""

    id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    is_main_topic: bool = True
    subtopics: list[str] = Field(default_factory=list, max_length=20)
    is_topic_shift: bool = False
    is_repeated_theme: bool = False
    discussion_summary: str = Field(min_length=1, max_length=1000)
    evidence: TimestampEvidence


class KeyMomentItem(BaseModel):
    """Section 6.3 valuable explanation, insight, story, argument, or takeaway."""

    id: str = Field(min_length=1, max_length=64)
    category: Literal[
        "explanation",
        "strong_argument",
        "key_insight",
        "memorable_statement",
        "example",
        "story",
        "conclusion",
    ]
    title: str = Field(min_length=1, max_length=200)
    why_it_matters: str = Field(min_length=1, max_length=1000)
    evidence: TimestampEvidence
    confidence: float = Field(ge=0.0, le=1.0)


class RepeatedSectionItem(BaseModel):
    """Section 6.4 repetition finding preserved for explicit creator review."""

    id: str = Field(min_length=1, max_length=64)
    repetition_type: Literal[
        "repeated_explanation",
        "redundant_sentence",
        "repeated_example",
        "unnecessary_intro",
        "repeated_conclusion",
    ]
    what_section_contains: str = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=800)
    related_segment_ids: list[str] = Field(default_factory=list, max_length=100)
    potential_context_loss: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: TimestampEvidence
    human_review_required: bool = True


class UnnecessarySectionItem(BaseModel):
    """Sections 6.5–6.6 context-preserving candidate for editorial trim review."""

    id: str = Field(min_length=1, max_length=64)
    issue_type: Literal[
        "filler",
        "long_pause",
        "repeated_info",
        "off_topic_tangent",
        "unnecessary_transition",
        "low_information",
    ]
    what_section_contains: str = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=800)
    potential_context_loss: str = Field(min_length=1, max_length=500)
    uncertainty_note: str = Field(min_length=1, max_length=500)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: TimestampEvidence
    human_review_required: bool = True


class ImportantTimestampItem(BaseModel):
    """Notable timestamp anchor extracted for quick timeline navigation."""

    label: str = Field(min_length=1, max_length=200)
    timestamp_ms: int = Field(ge=0)
    segment_ids: list[str] = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=400)


class ContentIntelligenceResult(BaseModel):
    """Section 6.7 unified, schema-validated intelligence payload."""

    overall_summary: str = Field(min_length=1, max_length=3000)
    main_topics: list[TopicItem] = Field(default_factory=list)
    key_moments: list[KeyMomentItem] = Field(default_factory=list)
    repeated_sections: list[RepeatedSectionItem] = Field(default_factory=list)
    potentially_unnecessary_sections: list[UnnecessarySectionItem] = Field(default_factory=list)
    important_timestamps: list[ImportantTimestampItem] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    uncertainty_notes: list[str] = Field(default_factory=list)
    prompt_version: str = Field(default="p6-v1", max_length=32)
    schema_version: str = Field(default="1.0.0", max_length=32)
    validation_warnings: list[str] = Field(default_factory=list)
