from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch
import uuid

from app.transcription import (
    AudioInputError,
    EmptySpeechError,
    FakeTranscriptionBackend,
    FasterWhisperBackend,
    FasterWhisperConfig,
    MissingDependencyError,
    TranscriptSegmentData,
    TranscriptionError,
    TranscriptionErrorCode,
    TranscriptionRequest,
    TranscriptionResult,
    TranscriptionTimeoutError,
    TransientTranscriptionError,
    create_transcription_backend,
    export_transcript_json,
    export_transcript_srt,
    export_transcript_txt,
    format_srt_timestamp,
    logprob_to_confidence,
)


@dataclass
class _MockRawSegment:
    start: float
    end: float
    text: str
    avg_logprob: float | None = -0.25
    no_speech_prob: float | None = 0.05


@dataclass
class _MockInfo:
    language: str = "en"
    language_probability: float = 0.94
    duration: float = 12.5


class TranscriptionRegistryAndExporterTests(unittest.TestCase):
    def test_faster_whisper_is_never_imported_at_module_import_time(self) -> None:
        self.assertNotIn("faster_whisper", sys.modules)

    def test_registry_lookup_and_production_mock_guard(self) -> None:
        backend_fw = create_transcription_backend("faster_whisper", env="production", model_size="tiny")
        self.assertIsInstance(backend_fw, FasterWhisperBackend)

        backend_fake = create_transcription_backend("fake", env="test")
        self.assertIsInstance(backend_fake, FakeTranscriptionBackend)

        with self.assertRaises(TranscriptionError) as prod_ctx:
            create_transcription_backend("fake", env="production")
        self.assertEqual(prod_ctx.exception.code, TranscriptionErrorCode.PRODUCTION_MOCK_FORBIDDEN)
        self.assertFalse(prod_ctx.exception.retryable)

        with self.assertRaises(TranscriptionError) as mock_ctx:
            create_transcription_backend("mock", env="PRODUCTION")
        self.assertEqual(mock_ctx.exception.code, TranscriptionErrorCode.PRODUCTION_MOCK_FORBIDDEN)

        with self.assertRaises(TranscriptionError) as unk_ctx:
            create_transcription_backend("nonexistent_provider", env="development")
        self.assertEqual(unk_ctx.exception.code, TranscriptionErrorCode.UNKNOWN_PROVIDER)

    def test_exporters_handle_multihour_empty_text_and_unicode(self) -> None:
        self.assertEqual(format_srt_timestamp(0), "00:00:00,000")
        self.assertEqual(format_srt_timestamp(3_661_500), "01:01:01,500")

        segments = (
            TranscriptSegmentData(
                segment_index=0,
                start_ms=1_250,
                end_ms=4_800,
                text="Hola café — 日本語テスト 🎬",
                language="es",
                confidence=0.91,
                speaker_label="Speaker 1",
            ),
            TranscriptSegmentData(
                segment_index=1,
                start_ms=5_000,
                end_ms=6_000,
                text="   \n\t  ",
                language="es",
            ),
            TranscriptSegmentData(
                segment_index=2,
                start_ms=3_661_500,
                end_ms=3_665_250,
                text="Second cue after one hour.",
                language="es",
            ),
        )

        srt = export_transcript_srt(segments)
        self.assertIn("1\n00:00:01,250 --> 00:00:04,800\nHola café — 日本語テスト 🎬", srt)
        self.assertIn("2\n01:01:01,500 --> 01:01:05,250\nSecond cue after one hour.", srt)
        self.assertNotIn("3\n", srt)

        txt = export_transcript_txt(segments, include_timestamps=True)
        self.assertIn("[00:00:01,250] Speaker 1: Hola café — 日本語テスト 🎬", txt)
        self.assertIn("[01:01:01,500] Second cue after one hour.", txt)

        result = TranscriptionResult(
            provider="faster_whisper",
            model_name="base",
            language="es",
            language_probability=0.92,
            duration_ms=3_665_250,
            segments=segments,
            warnings=(),
            limitation_notes="Single-track audio.",
        )
        raw_json = export_transcript_json(result)
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["language"], "es")
        self.assertEqual(parsed["segments"][0]["text"], "Hola café — 日本語テスト 🎬")
        self.assertIn("日本語テスト", raw_json)

    def test_logprob_to_confidence_bounds(self) -> None:
        self.assertIsNone(logprob_to_confidence(None))
        self.assertIsNone(logprob_to_confidence(float("nan")))
        self.assertEqual(logprob_to_confidence(0.0), 1.0)
        self.assertGreater(logprob_to_confidence(-0.2) or 0.0, 0.8)


class TranscriptionBackendAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_fake_backend_produces_segments_and_validates_file_when_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "audio.wav"
            wav_path.write_bytes(b"RIFF-fake-wav")

            req = TranscriptionRequest(
                project_id=uuid.uuid4(),
                video_id=uuid.uuid4(),
                audio_path=wav_path,
            )
            fake = FakeTranscriptionBackend()
            res = await fake.transcribe(req)
            self.assertEqual(res.provider, "fake")
            self.assertEqual(len(res.segments), 2)
            self.assertIn("fake_transcription_provider_active", res.warnings)

            strict_fake = FakeTranscriptionBackend(require_existing_file=True)
            bad_req = TranscriptionRequest(
                project_id=uuid.uuid4(),
                video_id=uuid.uuid4(),
                audio_path=Path(tmp) / "missing.wav",
            )
            with self.assertRaises(AudioInputError):
                await strict_fake.transcribe(bad_req)

    async def test_faster_whisper_backend_validates_paths_and_missing_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            allowed_root = root / "storage"
            outside_file = root / "outside.wav"
            outside_file.write_bytes(b"wav")
            allowed_root.mkdir(parents=True)

            backend = FasterWhisperBackend()
            traversal_req = TranscriptionRequest(
                project_id=uuid.uuid4(),
                video_id=uuid.uuid4(),
                audio_path=allowed_root / ".." / "outside.wav",
                allowed_root=allowed_root,
            )
            with self.assertRaises(AudioInputError):
                await backend.transcribe(traversal_req)

            empty_file = allowed_root / "empty.wav"
            empty_file.write_bytes(b"")
            with self.assertRaises(AudioInputError):
                await backend.transcribe(
                    TranscriptionRequest(
                        project_id=uuid.uuid4(),
                        video_id=uuid.uuid4(),
                        audio_path=empty_file,
                        allowed_root=allowed_root,
                    )
                )

            valid_wav = allowed_root / "audio.wav"
            valid_wav.write_bytes(b"RIFF0000WAVE")
            with patch.dict(sys.modules, {"faster_whisper": None}):
                with self.assertRaises(MissingDependencyError) as dep_ctx:
                    await backend.transcribe(
                        TranscriptionRequest(
                            project_id=uuid.uuid4(),
                            video_id=uuid.uuid4(),
                            audio_path=valid_wav,
                            allowed_root=allowed_root,
                        )
                    )
                self.assertFalse(dep_ctx.exception.retryable)

    async def test_faster_whisper_backend_normalizes_segments_handles_silence_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage_root = Path(tmp)
            wav_path = storage_root / "audio.wav"
            wav_path.write_bytes(b"RIFF0000WAVE")

            captured_init: dict[str, object] = {}

            class _FakeWhisperModel:
                def __init__(self, model_size: str, **kwargs: object) -> None:
                    captured_init["model_size"] = model_size
                    captured_init.update(kwargs)

                def transcribe(self, path: str, **_kwargs: object) -> tuple[list[_MockRawSegment], _MockInfo]:
                    self.last_path = path
                    return (
                        [
                            _MockRawSegment(start=0.5, end=2.0, text="  First sentence. ", avg_logprob=-0.1),
                            _MockRawSegment(start=2.0, end=2.4, text="   ", avg_logprob=-0.5),
                            # Slight backward jitter tests monotonic clamping (start=1.8 -> clamped to 2.0)
                            _MockRawSegment(start=1.8, end=5.2, text="Second clause.", avg_logprob=-0.3),
                        ],
                        _MockInfo(language="fr", language_probability=0.91, duration=5.5),
                    )

            fake_mod = ModuleType("faster_whisper")
            fake_mod.WhisperModel = _FakeWhisperModel  # type: ignore[attr-defined]

            req = TranscriptionRequest(
                project_id=uuid.uuid4(),
                video_id=uuid.uuid4(),
                audio_path=wav_path,
                allowed_root=storage_root,
            )

            with patch.dict(sys.modules, {"faster_whisper": fake_mod}):
                backend = FasterWhisperBackend(
                    FasterWhisperConfig(model_size="small", device="cpu", compute_type="int8")
                )
                result = await backend.transcribe(req)

            self.assertEqual(captured_init["model_size"], "small")
            self.assertEqual(captured_init["device"], "cpu")
            self.assertEqual(captured_init["compute_type"], "int8")
            self.assertEqual(result.language, "fr")
            self.assertEqual(result.duration_ms, 5500)
            self.assertEqual(len(result.segments), 2)
            self.assertEqual(result.segments[0].start_ms, 500)
            self.assertEqual(result.segments[0].end_ms, 2000)
            self.assertEqual(result.segments[0].text, "First sentence.")
            # Clamped monotonically to previous segment's end_ms (2000)
            self.assertEqual(result.segments[1].segment_index, 1)
            self.assertEqual(result.segments[1].start_ms, 2000)
            self.assertEqual(result.segments[1].end_ms, 5200)

            # Silence handling (warn vs strict EmptySpeechError)
            class _SilentWhisperModel:
                def __init__(self, *_args: object, **_kwargs: object) -> None:
                    pass

                def transcribe(self, *_args: object, **_kwargs: object) -> tuple[list[_MockRawSegment], _MockInfo]:
                    return ([], _MockInfo(language="en", language_probability=0.4, duration=4.0))

            silent_mod = ModuleType("faster_whisper")
            silent_mod.WhisperModel = _SilentWhisperModel  # type: ignore[attr-defined]

            with patch.dict(sys.modules, {"faster_whisper": silent_mod}):
                warn_backend = FasterWhisperBackend(FasterWhisperConfig(raise_on_empty_speech=False))
                silent_res = await warn_backend.transcribe(req)
                self.assertEqual(silent_res.segments, ())
                self.assertIn("no_speech_detected", silent_res.warnings)

                strict_backend = FasterWhisperBackend(FasterWhisperConfig(raise_on_empty_speech=True))
                with self.assertRaises(EmptySpeechError) as emp_ctx:
                    await strict_backend.transcribe(req)
                self.assertFalse(emp_ctx.exception.retryable)

            # Timeout mapping
            async def _hang(*_args: object, **_kwargs: object) -> object:
                await asyncio.sleep(5)
                return ([], _MockInfo())

            with patch("app.transcription.faster_whisper_adapter.asyncio.to_thread", side_effect=_hang):
                timeout_req = TranscriptionRequest(
                    project_id=uuid.uuid4(),
                    video_id=uuid.uuid4(),
                    audio_path=wav_path,
                    timeout_seconds=0.05,
                )
                with self.assertRaises(TranscriptionTimeoutError) as to_ctx:
                    await FasterWhisperBackend().transcribe(timeout_req)
                self.assertTrue(to_ctx.exception.retryable)

            # Transient runtime IO/memory mapping
            with patch(
                "app.transcription.faster_whisper_adapter.asyncio.to_thread",
                side_effect=MemoryError("oom"),
            ):
                with self.assertRaises(TransientTranscriptionError) as mem_ctx:
                    await FasterWhisperBackend().transcribe(req)
                self.assertTrue(mem_ctx.exception.retryable)


if __name__ == "__main__":
    unittest.main()
