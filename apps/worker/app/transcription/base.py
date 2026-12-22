from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
import uuid


@dataclass(frozen=True, slots=True)
class TranscriptionRequest:
    """Normalized request passed into any TranscriptionBackend implementation."""

    project_id: uuid.UUID | None
    video_id: uuid.UUID | None
    audio_path: Path
    audio_asset_id: uuid.UUID | None = None
    allowed_root: Path | None = None
    language_hint: str | None = None
    vad_filter: bool = True
    beam_size: int = 5
    word_timestamps: bool = False
    timeout_seconds: float = 600.0


@dataclass(frozen=True, slots=True)
class TranscriptSegmentData:
    """Normalized speech segment with monotonic millisecond boundaries."""

    segment_index: int
    start_ms: int
    end_ms: int
    text: str
    language: str | None = None
    avg_logprob: float | None = None
    confidence: float | None = None
    no_speech_prob: float | None = None
    speaker_label: str | None = None


@dataclass(frozen=True, slots=True)
class TranscriptionResult:
    """Normalized output returned by a TranscriptionBackend implementation."""

    provider: str
    model_name: str
    language: str
    language_probability: float | None
    duration_ms: int
    segments: tuple[TranscriptSegmentData, ...] = field(default_factory=tuple)
    warnings: tuple[str, ...] = field(default_factory=tuple)
    limitation_notes: str | None = None


class TranscriptionBackend(ABC):
    """Provider-independent interface for speech-to-text backends."""

    provider_name: str

    @abstractmethod
    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        """Transcribe normalized WAV audio into ordered timestamped segments."""
