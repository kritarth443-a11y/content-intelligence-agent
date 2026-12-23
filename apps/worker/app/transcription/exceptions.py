from __future__ import annotations


class TranscriptionErrorCode:
    """Canonical error codes emitted by transcription adapters and factories."""

    MISSING_DEPENDENCY = "missing_transcription_dependency"
    MISSING_CONFIGURATION = "missing_transcription_configuration"
    AUDIO_INPUT_INVALID = "audio_input_invalid"
    EMPTY_SPEECH = "empty_speech_detected"
    TRANSCRIPTION_TIMEOUT = "transcription_timeout"
    TRANSIENT_FAILURE = "transient_transcription_error"
    UNKNOWN_PROVIDER = "unknown_transcription_provider"
    PRODUCTION_MOCK_FORBIDDEN = "production_mock_provider_forbidden"


class TranscriptionError(Exception):
    """Base typed exception separating retryable vs permanent transcription errors."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


class MissingDependencyError(TranscriptionError):
    """Permanent failure raised when optional runtime dependency (e.g., faster-whisper) is absent."""

    def __init__(
        self,
        message: str = "Optional dependency 'faster-whisper' is not installed in this environment.",
    ) -> None:
        super().__init__(TranscriptionErrorCode.MISSING_DEPENDENCY, message, retryable=False)


class MissingConfigurationError(TranscriptionError):
    """Permanent failure raised when required provider credentials/config are missing."""

    def __init__(self, message: str) -> None:
        super().__init__(TranscriptionErrorCode.MISSING_CONFIGURATION, message, retryable=False)


class AudioInputError(TranscriptionError):
    """Permanent failure raised when the input WAV path is unsafe, missing, empty, or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(TranscriptionErrorCode.AUDIO_INPUT_INVALID, message, retryable=False)


class EmptySpeechError(TranscriptionError):
    """Permanent failure raised under strict mode when audio contains zero speech segments."""

    def __init__(self, message: str = "Audio track yielded zero intelligible speech segments.") -> None:
        super().__init__(TranscriptionErrorCode.EMPTY_SPEECH, message, retryable=False)


class TranscriptionTimeoutError(TranscriptionError):
    """Retryable timeout raised when inference exceeds configured timeout budget."""

    def __init__(self, message: str) -> None:
        super().__init__(TranscriptionErrorCode.TRANSCRIPTION_TIMEOUT, message, retryable=True)


class TransientTranscriptionError(TranscriptionError):
    """Retryable failure raised for temporary runtime memory, disk, or IO pressure."""

    def __init__(self, message: str) -> None:
        super().__init__(TranscriptionErrorCode.TRANSIENT_FAILURE, message, retryable=True)
