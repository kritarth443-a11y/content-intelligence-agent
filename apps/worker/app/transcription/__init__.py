"""Provider-independent speech transcription abstraction and lazy faster-whisper adapter."""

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
    TranscriptionError,
    TranscriptionErrorCode,
    TranscriptionTimeoutError,
    TransientTranscriptionError,
)
from app.transcription.exporters import (
    export_transcript_json,
    export_transcript_srt,
    export_transcript_txt,
    format_srt_timestamp,
)
from app.transcription.factory import (
    create_transcription_backend,
    register_transcription_backend,
)
from app.transcription.fake import FakeTranscriptionBackend
from app.transcription.faster_whisper_adapter import (
    FasterWhisperBackend,
    FasterWhisperConfig,
    logprob_to_confidence,
    resolve_confined_audio_path,
)

__all__ = [
    "AudioInputError",
    "EmptySpeechError",
    "FakeTranscriptionBackend",
    "FasterWhisperBackend",
    "FasterWhisperConfig",
    "MissingDependencyError",
    "TranscriptSegmentData",
    "TranscriptionBackend",
    "TranscriptionError",
    "TranscriptionErrorCode",
    "TranscriptionRequest",
    "TranscriptionResult",
    "TranscriptionTimeoutError",
    "TransientTranscriptionError",
    "create_transcription_backend",
    "export_transcript_json",
    "export_transcript_srt",
    "export_transcript_txt",
    "format_srt_timestamp",
    "logprob_to_confidence",
    "register_transcription_backend",
    "resolve_confined_audio_path",
]
