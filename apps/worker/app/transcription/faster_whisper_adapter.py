from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

from app.transcription.base import (
    TranscriptionBackend,
    TranscriptionRequest,
    TranscriptionResult,
    TranscriptSegmentData,
)
from app.transcription.exceptions import (
    AudioInputError,
    EmptySpeechError,
    MissingDependencyError,
    TranscriptionTimeoutError,
    TransientTranscriptionError,
)


@dataclass(frozen=True, slots=True)
class FasterWhisperConfig:
    """CPU-friendly default configuration for lazy CTranslate2 faster-whisper execution."""

    model_size: str = "base"
    device: str = "cpu"
    compute_type: str = "int8"
    cpu_threads: int = 0
    download_root: str | None = None
    vad_filter: bool = True
    beam_size: int = 5
    raise_on_empty_speech: bool = False


def resolve_confined_audio_path(audio_path: Path, allowed_root: Path | None = None) -> Path:
    """Validate audio file path safety, existence, and non-empty byte size."""
    raw_str = str(audio_path)
    if not raw_str or "\x00" in raw_str:
        raise AudioInputError("Unsafe audio path containing empty value or null byte.")

    resolved = audio_path.resolve()
    if allowed_root is not None:
        root_resolved = allowed_root.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise AudioInputError("Resolved audio path escapes allowed storage/workspace root.")

    if not resolved.is_file():
        raise AudioInputError(f"Audio file does not exist: {resolved.name}")

    if resolved.stat().st_size <= 0:
        raise AudioInputError(f"Audio file is empty (0 bytes): {resolved.name}")

    return resolved


def logprob_to_confidence(avg_logprob: float | None) -> float | None:
    """Convert Whisper segment average log-probability into bounded [0.0, 1.0] confidence."""
    if avg_logprob is None or not math.isfinite(avg_logprob):
        return None
    prob = math.exp(min(0.0, avg_logprob))
    return round(min(1.0, max(0.0, prob)), 4)


def _normalize_segments(
    raw_segments: Iterable[Any],
    *,
    default_language: str | None,
) -> tuple[TranscriptSegmentData, ...]:
    normalized: list[TranscriptSegmentData] = []
    prev_end_ms = 0

    for seg in raw_segments:
        raw_text = str(getattr(seg, "text", "") or "").strip()
        if not raw_text:
            continue

        raw_start = float(getattr(seg, "start", 0.0) or 0.0)
        raw_end = float(getattr(seg, "end", raw_start) or raw_start)
        start_ms = max(0, int(round(raw_start * 1000)))
        end_ms = max(0, int(round(raw_end * 1000)))

        if start_ms < prev_end_ms:
            start_ms = prev_end_ms
        if end_ms < start_ms:
            end_ms = start_ms
        prev_end_ms = end_ms

        raw_logprob = getattr(seg, "avg_logprob", None)
        avg_logprob = float(raw_logprob) if raw_logprob is not None else None
        raw_no_speech = getattr(seg, "no_speech_prob", None)
        no_speech_prob = (
            round(min(1.0, max(0.0, float(raw_no_speech))), 4)
            if raw_no_speech is not None and math.isfinite(float(raw_no_speech))
            else None
        )

        normalized.append(
            TranscriptSegmentData(
                segment_index=len(normalized),
                start_ms=start_ms,
                end_ms=end_ms,
                text=raw_text,
                language=default_language,
                avg_logprob=avg_logprob,
                confidence=logprob_to_confidence(avg_logprob),
                no_speech_prob=no_speech_prob,
                speaker_label=None,
            )
        )

    return tuple(normalized)


def _load_whisper_model(config: FasterWhisperConfig) -> Any:
    """Import faster_whisper lazily so workers/APIs can boot without ML deps installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError as exc:
        raise MissingDependencyError(
            "faster-whisper package is not installed; install optional 'transcription' extra."
        ) from exc

    kwargs: dict[str, Any] = {
        "device": config.device,
        "compute_type": config.compute_type,
    }
    if config.cpu_threads > 0:
        kwargs["cpu_threads"] = config.cpu_threads
    if config.download_root:
        kwargs["download_root"] = config.download_root

    return WhisperModel(config.model_size, **kwargs)


class FasterWhisperBackend(TranscriptionBackend):
    """Lazy-loading CTranslate2 faster-whisper adapter targeting 16 kHz mono WAV audio."""

    provider_name = "faster_whisper"

    def __init__(self, config: FasterWhisperConfig | None = None) -> None:
        self._config = config or FasterWhisperConfig()
        self._model: Any | None = None

    def _get_or_load_model(self) -> Any:
        if self._model is None:
            self._model = _load_whisper_model(self._config)
        return self._model

    async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult:
        audio_path = resolve_confined_audio_path(request.audio_path, request.allowed_root)

        def _execute_sync() -> tuple[list[Any], Any]:
            model = self._get_or_load_model()
            segments_iter, info = model.transcribe(
                str(audio_path),
                language=request.language_hint,
                beam_size=request.beam_size or self._config.beam_size,
                vad_filter=request.vad_filter,
                word_timestamps=request.word_timestamps,
            )
            return list(segments_iter), info

        try:
            raw_segments, info = await asyncio.wait_for(
                asyncio.to_thread(_execute_sync),
                timeout=request.timeout_seconds,
            )
        except TimeoutError as exc:
            raise TranscriptionTimeoutError(
                f"faster-whisper transcription exceeded timeout of {request.timeout_seconds}s."
            ) from exc
        except asyncio.CancelledError:
            raise
        except (MissingDependencyError, AudioInputError, EmptySpeechError):
            raise
        except (OSError, MemoryError, RuntimeError) as exc:
            raise TransientTranscriptionError(
                f"faster-whisper runtime failure ({type(exc).__name__}): {exc}"
            ) from exc
        except ValueError as exc:
            raise AudioInputError(f"Invalid audio input for faster-whisper: {exc}") from exc

        detected_language = str(getattr(info, "language", None) or request.language_hint or "unknown")
        raw_lang_prob = getattr(info, "language_probability", None)
        lang_prob = (
            round(min(1.0, max(0.0, float(raw_lang_prob))), 4)
            if raw_lang_prob is not None and math.isfinite(float(raw_lang_prob))
            else None
        )
        raw_duration_s = float(getattr(info, "duration", 0.0) or 0.0)
        segments = _normalize_segments(raw_segments, default_language=detected_language)
        max_seg_end = max((s.end_ms for s in segments), default=0)
        duration_ms = max(max_seg_end, max(0, int(round(raw_duration_s * 1000))))

        warnings: list[str] = []
        limitation_notes = (
            f"Generated via faster-whisper ({self._config.model_size}, {self._config.device}/{self._config.compute_type}); "
            "single-track transcription without speaker diarization."
        )
        if not segments:
            if self._config.raise_on_empty_speech:
                raise EmptySpeechError("No intelligible speech segments detected in audio.")
            warnings.append("no_speech_detected")
            limitation_notes = (
                "No intelligible speech detected; track may be silent or instrumental music."
            )

        return TranscriptionResult(
            provider=self.provider_name,
            model_name=self._config.model_size,
            language=detected_language,
            language_probability=lang_prob,
            duration_ms=duration_ms,
            segments=segments,
            warnings=tuple(warnings),
            limitation_notes=limitation_notes,
        )
