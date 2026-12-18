from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
import inspect
import os
from pathlib import Path
import shutil
from typing import Any
import uuid

from app.media.audio import (
    AudioExtractionConfig,
    AudioExtractionResult,
    extract_audio_track,
    generate_audio_storage_key,
)
from app.media.errors import MediaErrorCode, MediaProcessingError
from app.media.ffprobe import ExtractedVideoMetadata, run_ffprobe
from app.media.runner import ensure_sufficient_disk_space
from app.media.validator import (
    MediaValidationPolicy,
    StreamValidationResult,
    resolve_confined_storage_path,
    validate_extracted_metadata,
)
from app.media.visual_hooks import (
    NoOpVisualContextExtractor,
    VisualContextExtractor,
    VisualSegment,
)
from app.media.workspace import TempMediaWorkspace

PIPELINE_STAGES: tuple[tuple[str, int], ...] = (
    ("validating_source", 10),
    ("staging_media", 20),
    ("probing_metadata", 35),
    ("extracting_audio", 55),
    ("publishing_assets", 75),
    ("visual_hooks", 85),
    ("completed", 100),
)


@dataclass(frozen=True, slots=True)
class MediaPipelineRequest:
    """Inputs and safety parameters governing one media pipeline execution."""

    project_id: uuid.UUID
    video_id: uuid.UUID
    storage_key: str
    storage_root: Path
    temp_root: Path | None = None
    ffprobe_timeout_seconds: float = 30.0
    ffmpeg_timeout_seconds: float = 120.0
    min_free_disk_bytes: int = 256 * 1024 * 1024
    validation_policy: MediaValidationPolicy = field(default_factory=MediaValidationPolicy)
    audio_config: AudioExtractionConfig | None = None


@dataclass(frozen=True, slots=True)
class MediaPipelineStageEvent:
    """Structured checkpoint emitted at each stage of the 7-stage media pipeline."""

    stage: str
    percent: int
    message: str
    detail: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class MediaPipelineResult:
    """Final artifacts and telemetry returned when all 7 media stages succeed."""

    metadata: ExtractedVideoMetadata
    validation: StreamValidationResult
    audio: AudioExtractionResult
    visual_segments: tuple[VisualSegment, ...]
    events: tuple[MediaPipelineStageEvent, ...]


StageObserver = Callable[[MediaPipelineStageEvent], Awaitable[None] | None]


async def _emit_stage(
    events: list[MediaPipelineStageEvent],
    observer: StageObserver | None,
    stage: str,
    percent: int,
    message: str,
    detail: dict[str, Any] | None = None,
) -> None:
    event = MediaPipelineStageEvent(
        stage=stage,
        percent=percent,
        message=message,
        detail=detail,
    )
    events.append(event)
    if observer is not None:
        outcome = observer(event)
        if inspect.isawaitable(outcome):
            await outcome


def publish_file_atomically(src_path: Path, dest_path: Path, storage_root: Path) -> Path:
    """Write src_path atomically under storage_root via a sibling .part staging file."""
    root = storage_root.resolve()
    dest_resolved = dest_path.resolve()
    if not dest_resolved.is_relative_to(root):
        raise MediaProcessingError(
            MediaErrorCode.INVALID_STORAGE_KEY,
            "Derived asset destination escapes storage root.",
            retryable=False,
            stage="publishing_assets",
        )

    dest_resolved.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_resolved.with_name(f".{dest_resolved.name}.{uuid.uuid4().hex[:8]}.part")
    try:
        shutil.copy2(src_path, part_path)
        os.replace(part_path, dest_resolved)
    except OSError as exc:
        raise MediaProcessingError(
            MediaErrorCode.STORAGE_WRITE_FAILED,
            f"Failed writing derived asset to storage: {type(exc).__name__}",
            retryable=True,
            stage="publishing_assets",
        ) from exc
    finally:
        if part_path.exists():
            part_path.unlink(missing_ok=True)

    return dest_resolved


class MediaPipelineOrchestrator:
    """Executes the 7-stage non-destructive, idempotent media processing pipeline."""

    def __init__(
        self,
        *,
        visual_extractor: VisualContextExtractor | None = None,
    ) -> None:
        self._visual_extractor: VisualContextExtractor = (
            visual_extractor or NoOpVisualContextExtractor()
        )

    async def run(
        self,
        request: MediaPipelineRequest,
        observer: StageObserver | None = None,
    ) -> MediaPipelineResult:
        events: list[MediaPipelineStageEvent] = []

        # Stage 1: Validate storage confinement, disk space preflight, and source availability
        await _emit_stage(
            events,
            observer,
            "validating_source",
            10,
            "Validating source storage key and available disk space.",
        )
        source_path = resolve_confined_storage_path(request.storage_root, request.storage_key)
        if not source_path.is_file():
            raise MediaProcessingError(
                MediaErrorCode.MISSING_SOURCE_FILE,
                f"Source video file not found in storage: {source_path.name}",
                retryable=False,
                stage="validating_source",
            )
        ensure_sufficient_disk_space(
            request.temp_root or request.storage_root,
            request.min_free_disk_bytes,
            stage="validating_source",
        )

        # Stage 2..7 execute inside an isolated TempMediaWorkspace cleaned on exit
        with TempMediaWorkspace(video_id=request.video_id, temp_root=request.temp_root) as workspace:
            # Stage 2: Copy source read-only to scratch workspace (source immutability)
            await _emit_stage(
                events,
                observer,
                "staging_media",
                20,
                "Staging source recording read-only into isolated temp workspace.",
            )
            staged_source = workspace.source_dir / f"source{source_path.suffix.lower()}"
            try:
                shutil.copy2(source_path, staged_source)
            except OSError as exc:
                raise MediaProcessingError(
                    MediaErrorCode.STORAGE_WRITE_FAILED,
                    f"Failed staging source file into workspace: {type(exc).__name__}",
                    retryable=True,
                    stage="staging_media",
                ) from exc

            # Stage 3: FFprobe technical inspection & guardrail validation
            await _emit_stage(
                events,
                observer,
                "probing_metadata",
                35,
                "Inspecting media container and streams via FFprobe.",
            )
            metadata = await run_ffprobe(
                staged_source,
                timeout_seconds=request.ffprobe_timeout_seconds,
            )
            validation = validate_extracted_metadata(metadata, request.validation_policy)

            # Stage 4: Extract normalized mono 16 kHz WAV audio for Phase 5 Whisper
            await _emit_stage(
                events,
                observer,
                "extracting_audio",
                55,
                "Extracting normalized mono 16 kHz audio track.",
            )
            audio_cfg = request.audio_config or AudioExtractionConfig(
                timeout_seconds=request.ffmpeg_timeout_seconds
            )
            local_audio_path = workspace.artifacts_dir / "audio.wav"
            audio_storage_key = generate_audio_storage_key(request.project_id, request.video_id)
            audio_result = await extract_audio_track(
                staged_source,
                local_audio_path,
                metadata,
                config=audio_cfg,
                target_storage_key=audio_storage_key,
            )

            # Stage 5: Atomically publish derived assets into StorageBackend root
            await _emit_stage(
                events,
                observer,
                "publishing_assets",
                75,
                "Publishing derived audio artifact atomically.",
                detail={"audio_produced": audio_result.produced},
            )
            if audio_result.produced and audio_result.local_path is not None:
                dest_audio = resolve_confined_storage_path(
                    request.storage_root,
                    audio_storage_key,
                    allowed_extensions=frozenset({".wav"}),
                )
                publish_file_atomically(audio_result.local_path, dest_audio, request.storage_root)
                audio_result = replace(audio_result, local_path=None)

            # Stage 6: Invoke optional VisualContextExtractor hook (No-Op in Milestone 1)
            await _emit_stage(
                events,
                observer,
                "visual_hooks",
                85,
                "Running pluggable visual context extractor hook.",
            )
            try:
                visual_segments = await self._visual_extractor.extract(staged_source, metadata)
            except MediaProcessingError:
                raise
            except Exception as exc:
                raise MediaProcessingError(
                    MediaErrorCode.VISUAL_EXTRACTION_FAILED,
                    f"Visual context extractor failed: {type(exc).__name__}",
                    retryable=True,
                    stage="visual_hooks",
                ) from exc

            # Stage 7: Completed
            await _emit_stage(
                events,
                observer,
                "completed",
                100,
                "Media processing pipeline completed.",
                detail={
                    "duration_ms": metadata.duration_ms,
                    "has_audio": metadata.has_audio,
                    "audio_storage_key": audio_result.storage_key,
                    "visual_segments_count": len(visual_segments),
                },
            )

            return MediaPipelineResult(
                metadata=metadata,
                validation=validation,
                audio=audio_result,
                visual_segments=tuple(visual_segments),
                events=tuple(events),
            )
