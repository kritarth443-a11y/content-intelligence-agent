from __future__ import annotations

from dataclasses import dataclass
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock
import uuid

from app.media import (
    AudioExtractionResult,
    CorruptMediaError,
    DiskSpaceError,
    DurationLimitError,
    ExtractedVideoMetadata,
    MediaErrorCode,
    MediaPipelineStageEvent,
    MediaProcessingError,
    MediaTimeoutError,
    MissingAudioStreamError,
    StreamValidationResult,
    TransientMediaError,
    UnsupportedCodecError,
    validate_extracted_metadata,
)
from app.media.pipeline import MediaPipelineResult

_HAS_ARQ = importlib.util.find_spec("arq") is not None


class MediaErrorTaxonomyTests(unittest.TestCase):
    def test_permanent_vs_retryable_subclasses(self) -> None:
        permanent_errors = [
            CorruptMediaError("bad moov atom"),
            UnsupportedCodecError("unsupported hevc profile"),
            DurationLimitError("exceeds max duration"),
            MissingAudioStreamError(),
        ]
        for err in permanent_errors:
            with self.subTest(err=type(err).__name__):
                self.assertIsInstance(err, MediaProcessingError)
                self.assertFalse(err.retryable)

        retryable_errors = [
            TransientMediaError(MediaErrorCode.STORAGE_WRITE_FAILED, "io glitch"),
            MediaTimeoutError(MediaErrorCode.FFMPEG_TIMEOUT, "timed out", stage="extracting_audio"),
            DiskSpaceError("low scratch disk"),
        ]
        for err in retryable_errors:
            with self.subTest(err=type(err).__name__):
                self.assertIsInstance(err, MediaProcessingError)
                self.assertTrue(err.retryable)


@dataclass
class _FakeExecResult:
    row: tuple[object, ...] | None = None

    def first(self) -> tuple[object, ...] | None:
        return self.row


class _FakeSession:
    def __init__(self, state: dict[str, object]) -> None:
        self._state = state

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_args: object) -> None:
        return None

    def begin(self) -> _FakeSession:
        return self

    async def execute(self, statement: object, params: dict[str, object] | None = None) -> _FakeExecResult:
        sql = str(statement)
        args = params or {}
        if "SELECT status FROM processing_jobs" in sql:
            return _FakeExecResult(row=(self._state["job_status"],))
        if "SELECT p.workspace_id" in sql or "JOIN workspaces" in sql:
            wid = self._state.get("workspace_id") or uuid.UUID("00000000-0000-0000-0000-000000000001")
            return _FakeExecResult(row=(wid, None))
        if "UPDATE processing_jobs" in sql:
            if "stage" in args:
                self._state["job_stage"] = args["stage"]
            if "percent" in args:
                self._state["job_percent"] = args["percent"]
            if "SET status = 'completed'" in sql:
                self._state["job_status"] = "completed"
                self._state["job_percent"] = 100
            elif "SET status = 'retrying'" in sql:
                self._state["job_status"] = "retrying"
                self._state["error_code"] = args.get("code")
            elif "SET status = 'failed'" in sql:
                self._state["job_status"] = "failed"
                self._state["error_code"] = args.get("code")
            elif "SET status = 'processing'" in sql:
                self._state["job_status"] = "processing"
        elif "INSERT INTO job_events" in sql:
            events: list[dict[str, object]] = self._state["events"]  # type: ignore[assignment]
            events.append({"status": args["status"], "stage": args["stage"], "message": args["message"]})
        elif "SELECT id FROM video_assets" in sql:
            audio_assets: dict[str, dict[str, object]] = self._state["audio_assets"]  # type: ignore[assignment]
            existing = audio_assets.get(str(args["video_id"]))
            return _FakeExecResult(row=(existing["id"],) if existing else None)
        elif "INSERT INTO video_assets" in sql:
            audio_assets = self._state["audio_assets"]  # type: ignore[assignment]
            audio_assets[str(args["video_id"])] = dict(args)
        elif "UPDATE video_assets" in sql:
            audio_assets = self._state["audio_assets"]  # type: ignore[assignment]
            for asset in audio_assets.values():
                if asset["id"] == args["id"]:
                    asset.update(args)
        elif "UPDATE videos" in sql:
            if "SET status = 'completed'" in sql:
                self._state["video_status"] = "completed"
                self._state["has_audio"] = args.get("has_audio")
            elif "SET status = 'failed'" in sql:
                self._state["video_status"] = "failed"
        return _FakeExecResult()


@unittest.skipUnless(_HAS_ARQ, "arq not installed on host; runs in Docker worker container")
class WorkerJobIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_video_metadata_persists_events_and_idempotent_audio_asset(self) -> None:
        from app.jobs.probe_metadata import probe_video_metadata

        project_id = uuid.uuid4()
        video_id = uuid.uuid4()
        job_id = uuid.uuid4()
        storage_key = f"videos/{project_id}/{video_id}/source.mp4"

        meta = ExtractedVideoMetadata(
            duration_ms=10_000,
            width=1920,
            height=1080,
            fps=30.0,
            aspect_ratio="16:9",
            video_codec="h264",
            audio_codec="aac",
            file_size_bytes=2048,
            bitrate_kbps=1200,
            has_audio=True,
            audio_channels=2,
            audio_sample_rate=48000,
        )
        validation = validate_extracted_metadata(meta)
        pipeline_result = MediaPipelineResult(
            metadata=meta,
            validation=validation,
            audio=AudioExtractionResult(
                produced=True,
                local_path=None,
                storage_key=f"videos/{project_id}/{video_id}/audio.wav",
                mime_type="audio/wav",
                file_size_bytes=320_000,
                sha256="abc123",
                duration_ms=10_000,
                sample_rate_hz=16000,
                channels=1,
            ),
            visual_segments=(),
            events=(),
        )

        class _FakePipeline:
            async def run(self, _req: object, observer: object = None) -> MediaPipelineResult:
                assert callable(observer)
                await observer(MediaPipelineStageEvent("validating_source", 10, "Validating"))
                await observer(MediaPipelineStageEvent("extracting_audio", 55, "Extracting WAV"))
                await observer(MediaPipelineStageEvent("completed", 100, "Done"))
                return pipeline_result

        state: dict[str, object] = {
            "job_status": "queued",
            "video_status": "queued",
            "events": [],
            "audio_assets": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            ctx = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": tmp,
                "db_session_factory": lambda: _FakeSession(state),
                "media_pipeline": _FakePipeline(),
            }
            payload = {
                "job_id": str(job_id),
                "video_id": str(video_id),
                "project_id": str(project_id),
                "storage_key": storage_key,
            }
            res1 = await probe_video_metadata(ctx, payload)
            self.assertEqual(res1["status"], "completed")
            self.assertTrue(res1["has_audio"])
            self.assertEqual(len(state["audio_assets"]), 1)  # type: ignore[arg-type]
            event_stages = [e["stage"] for e in state["events"]]  # type: ignore[index]
            self.assertEqual(event_stages, ["started", "validating_source", "extracting_audio", "completed"])

            # Redelivery of completed job skips idempotently with zero duplicate VideoAssets
            res2 = await probe_video_metadata(ctx, payload)
            self.assertTrue(res2.get("skipped"))
            self.assertEqual(len(state["audio_assets"]), 1)  # type: ignore[arg-type]

    async def test_probe_video_metadata_retryable_vs_permanent_errors_and_missing_audio(self) -> None:
        from arq import Retry
        from app.jobs.probe_metadata import probe_video_metadata

        project_id = uuid.uuid4()
        video_id = uuid.uuid4()
        job_id = uuid.uuid4()
        payload = {
            "job_id": str(job_id),
            "video_id": str(video_id),
            "project_id": str(project_id),
            "storage_key": f"videos/{project_id}/{video_id}/source.mp4",
        }

        class _RetryableFailPipeline:
            run = AsyncMock(
                side_effect=MediaTimeoutError(
                    MediaErrorCode.FFMPEG_TIMEOUT,
                    "ffmpeg timed out",
                    stage="extracting_audio",
                )
            )

        state_retry: dict[str, object] = {"job_status": "queued", "events": [], "audio_assets": {}}
        with tempfile.TemporaryDirectory() as tmp:
            ctx = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": tmp,
                "db_session_factory": lambda: _FakeSession(state_retry),
                "media_pipeline": _RetryableFailPipeline(),
            }
            with self.assertRaises(Retry):
                await probe_video_metadata(ctx, payload)
        self.assertEqual(state_retry["job_status"], "retrying")
        self.assertEqual(state_retry["error_code"], MediaErrorCode.FFMPEG_TIMEOUT)

        # Permanent error fails immediately without raising Retry
        class _PermFailPipeline:
            run = AsyncMock(side_effect=CorruptMediaError("moov atom not found"))

        state_perm: dict[str, object] = {"job_status": "queued", "events": [], "audio_assets": {}}
        with tempfile.TemporaryDirectory() as tmp:
            ctx_perm = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": tmp,
                "db_session_factory": lambda: _FakeSession(state_perm),
                "media_pipeline": _PermFailPipeline(),
            }
            res = await probe_video_metadata(ctx_perm, payload)
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["error_code"], MediaErrorCode.CORRUPT_MEDIA)
        self.assertEqual(state_perm["job_status"], "failed")
        self.assertEqual(state_perm["video_status"], "failed")

        # Missing audio track still completes metadata extraction without creating audio VideoAsset
        silent_meta = ExtractedVideoMetadata(
            duration_ms=5000,
            width=1280,
            height=720,
            fps=30.0,
            aspect_ratio="16:9",
            video_codec="h264",
            audio_codec=None,
            file_size_bytes=1024,
            bitrate_kbps=600,
            has_audio=False,
            audio_channels=0,
            audio_sample_rate=None,
        )
        silent_res = MediaPipelineResult(
            metadata=silent_meta,
            validation=validate_extracted_metadata(silent_meta),
            audio=AudioExtractionResult(
                produced=False,
                local_path=None,
                storage_key=None,
                mime_type="audio/wav",
                file_size_bytes=0,
                sha256=None,
                duration_ms=None,
                sample_rate_hz=None,
                channels=None,
                reason="no_audio_stream",
            ),
            visual_segments=(),
            events=(),
        )

        class _SilentPipeline:
            run = AsyncMock(return_value=silent_res)

        state_silent: dict[str, object] = {"job_status": "queued", "events": [], "audio_assets": {}}
        with tempfile.TemporaryDirectory() as tmp:
            ctx_silent = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": tmp,
                "db_session_factory": lambda: _FakeSession(state_silent),
                "media_pipeline": _SilentPipeline(),
            }
            out = await probe_video_metadata(ctx_silent, payload)
        self.assertEqual(out["status"], "completed")
        self.assertFalse(out["has_audio"])
        self.assertIsNone(out["audio_asset_id"])
        self.assertEqual(len(state_silent["audio_assets"]), 0)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
