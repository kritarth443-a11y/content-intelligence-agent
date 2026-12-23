from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.transcription.base import TranscriptionBackend
from app.transcription.exceptions import TranscriptionError, TranscriptionErrorCode
from app.transcription.fake import FakeTranscriptionBackend
from app.transcription.faster_whisper_adapter import FasterWhisperBackend, FasterWhisperConfig
from app.transcription.india_stt import GeminiTranscribeBackend, SarvamSTTBackend

BackendBuilder = Callable[..., TranscriptionBackend]

_MOCK_PROVIDER_NAMES: frozenset[str] = frozenset({"fake", "mock"})


def _build_faster_whisper(**kwargs: Any) -> TranscriptionBackend:
    config = kwargs.get("config")
    if isinstance(config, FasterWhisperConfig):
        return FasterWhisperBackend(config=config)
    return FasterWhisperBackend(
        config=FasterWhisperConfig(
            model_size=str(kwargs.get("model_size", "base")),
            device=str(kwargs.get("device", "cpu")),
            compute_type=str(kwargs.get("compute_type", "int8")),
            cpu_threads=int(kwargs.get("cpu_threads", 0)),
            download_root=kwargs.get("download_root"),
            vad_filter=bool(kwargs.get("vad_filter", True)),
            beam_size=int(kwargs.get("beam_size", 5)),
            raise_on_empty_speech=bool(kwargs.get("raise_on_empty_speech", False)),
        )
    )


def _build_fake(**kwargs: Any) -> TranscriptionBackend:
    return FakeTranscriptionBackend(
        model_name=str(kwargs.get("model_name", "fake-whisper-v1")),
        language=str(kwargs.get("language", "en")),
        require_existing_file=bool(kwargs.get("require_existing_file", False)),
    )


def _build_sarvam(**kwargs: Any) -> TranscriptionBackend:
    return SarvamSTTBackend(
        api_key=kwargs.get("api_key"),
        model_name=kwargs.get("model_name"),
        base_url=str(kwargs.get("base_url", "https://api.sarvam.ai")),
    )


def _build_gemini(**kwargs: Any) -> TranscriptionBackend:
    return GeminiTranscribeBackend(
        api_key=kwargs.get("api_key"),
        model_name=kwargs.get("model_name"),
        base_url=str(kwargs.get("base_url", "https://generativelanguage.googleapis.com")),
    )


_REGISTRY: dict[str, BackendBuilder] = {
    "faster_whisper": _build_faster_whisper,
    "sarvam": _build_sarvam,
    "gemini": _build_gemini,
    "fake": _build_fake,
    "mock": _build_fake,
}


def register_transcription_backend(name: str, builder: BackendBuilder) -> None:
    """Register a custom TranscriptionBackend builder under a normalized provider key."""
    key = name.strip().lower()
    if not key:
        raise ValueError("Provider name cannot be blank.")
    _REGISTRY[key] = builder


def create_transcription_backend(
    provider: str,
    *,
    env: str = "development",
    **kwargs: Any,
) -> TranscriptionBackend:
    """Instantiate a configured TranscriptionBackend while enforcing production mock guards."""
    key = provider.strip().lower()
    env_normalized = env.strip().lower()

    if env_normalized == "production" and key in _MOCK_PROVIDER_NAMES:
        raise TranscriptionError(
            TranscriptionErrorCode.PRODUCTION_MOCK_FORBIDDEN,
            "Mock/Fake transcription providers are strictly forbidden when ENV=production.",
            retryable=False,
        )

    builder = _REGISTRY.get(key)
    if builder is None:
        raise TranscriptionError(
            TranscriptionErrorCode.UNKNOWN_PROVIDER,
            f"Unknown transcription provider {provider!r}. Available: {sorted(_REGISTRY)}.",
            retryable=False,
        )
    return builder(**kwargs)
