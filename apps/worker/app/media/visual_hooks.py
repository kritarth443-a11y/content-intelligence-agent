from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol
import uuid

from app.media.ffprobe import ExtractedVideoMetadata


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Normalized frame bounding box prepared for post-Milestone-1 visual tracking."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class VisualSegment:
    """Future OpenCV/scene visual intelligence segment contract (docs/ARCHITECTURE.md Section 4)."""

    start_ms: int
    end_ms: int
    scene_change: bool = False
    speaker_bbox: BoundingBox | None = None
    on_screen_text: str | None = None
    keyframe_key: str | None = None


@dataclass(frozen=True, slots=True)
class TranscriptSegmentStub:
    """Transcript segment contract alignment placeholder prior to Phase 5 transcription."""

    start_ms: int
    end_ms: int
    text: str
    speaker_id: str | None = None
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class MediaContext:
    """Unified multimodal analysis context passed into downstream intelligence stages."""

    media_asset_id: uuid.UUID
    duration_ms: int
    metadata: ExtractedVideoMetadata
    transcript_segments: list[TranscriptSegmentStub] = field(default_factory=list)
    visual_segments: list[VisualSegment] = field(default_factory=list)


class VisualContextExtractor(Protocol):
    """Pluggable visual context extractor interface (OpenCV / scene detection deferred post-MVP)."""

    async def extract(
        self,
        source_path: Path,
        metadata: ExtractedVideoMetadata,
    ) -> list[VisualSegment]: ...


class NoOpVisualContextExtractor:
    """Default transcript-first visual extractor returning an empty segment list."""

    async def extract(
        self,
        source_path: Path,
        metadata: ExtractedVideoMetadata,
    ) -> list[VisualSegment]:
        _ = (source_path, metadata)
        return []
