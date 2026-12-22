from __future__ import annotations

from dataclasses import dataclass
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock
import uuid

from app.transcription import (
    AudioInputError,
    EmptySpeechError,
    FakeTranscriptionBackend,
    MissingDependencyError,
    TranscriptionTimeoutError,
)

_HAS_ARQ = importlib.util.find_spec("arq") is not None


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
        if "SELECT id, storage_key FROM video_assets" in sql:
            if not self._state.get("has_audio_asset", True):
                return _FakeExecResult(row=None)
            return _FakeExecResult(row=(self._state["audio_asset_id"], self._state["audio_storage_key"]))
        if "DELETE FROM transcript_segments" in sql:
            self._state["segments"] = []
        elif "INSERT INTO transcript_segments" in sql:
            segs: list[dict[str, object]] = self._state["segments"]  # type: ignore[assignment]
            segs.append(dict(args))
        elif "UPDATE transcripts" in sql:
            if "status = 'completed'" in sql:
                self._state["transcript_status"] = "completed"
                self._state["warnings_json"] = args.get("warnings_json")
                self._state["limitation_note"] = args.get("limitation_note")
            elif "status = 'failed'" in sql:
                self._state["transcript_status"] = "failed"
                self._state["transcript_error_code"] = args.get("code") or "audio_input_invalid"
            elif "status = 'processing'" in sql:
                self._state["transcript_status"] = "processing"
        elif "UPDATE processing_jobs" in sql:
            if "stage" in args:
                self._state["job_stage"] = args["stage"]
            if "SET status = 'completed'" in sql:
                self._state["job_status"] = "completed"
            elif "SET status = 'retrying'" in sql:
                self._state["job_status"] = "retrying"
                self._state["job_error_code"] = args.get("code")
            elif "SET status = 'failed'" in sql:
                self._state["job_status"] = "failed"
                self._state["job_error_code"] = args.get("code") or "audio_input_invalid"
            elif "SET status = 'processing'" in sql:
                self._state["job_status"] = "processing"
        elif "INSERT INTO job_events" in sql:
            events: list[dict[str, object]] = self._state["events"]  # type: ignore[assignment]
            events.append({"status": args["status"], "stage": args["stage"]})
        return _FakeExecResult()


@unittest.skipUnless(_HAS_ARQ, "arq not installed on host; runs in Docker worker container")
class WorkerTranscribeJobTests(unittest.IsolatedAsyncioTestCase):
    async def test_transcribe_video_audio_idempotent_segments_and_job_events(self) -> None:
        from app.jobs.transcribe_audio import transcribe_video_audio
        from app.main import WorkerSettings

        func_names = [fn.__name__ for fn in WorkerSettings.functions]
        self.assertIn("transcribe_video_audio", func_names)

        project_id = uuid.uuid4()
        video_id = uuid.uuid4()
        transcript_id = uuid.uuid4()
        audio_asset_id = uuid.uuid4()
        job_id = uuid.uuid4()
        audio_key = f"videos/{project_id}/{video_id}/audio.wav"

        with tempfile.TemporaryDirectory() as tmp:
            storage_root = Path(tmp)
            audio_file = storage_root / audio_key
            audio_file.parent.mkdir(parents=True, exist_ok=True)
            audio_file.write_bytes(b"RIFF0000WAVE")

            state: dict[str, object] = {
                "job_status": "queued",
                "transcript_status": "queued",
                "has_audio_asset": True,
                "audio_asset_id": audio_asset_id,
                "audio_storage_key": audio_key,
                "events": [],
                "segments": [{"segment_index": 99, "text": "stale-retry-row"}],
            }
            ctx = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": str(storage_root),
                "db_session_factory": lambda: _FakeSession(state),
                "transcription_backend": FakeTranscriptionBackend(),
            }
            payload = {
                "job_id": str(job_id),
                "transcript_id": str(transcript_id),
                "video_id": str(video_id),
                "project_id": str(project_id),
                "audio_asset_id": str(audio_asset_id),
                "audio_storage_key": audio_key,
            }
            res = await transcribe_video_audio(ctx, payload)
            self.assertEqual(res["status"], "completed")
            self.assertEqual(len(state["segments"]), 2)  # type: ignore[arg-type]
            stages = [e["stage"] for e in state["events"]]  # type: ignore[index]
            self.assertEqual(
                stages,
                ["loading_audio", "transcribing", "persisting_transcript", "completed"],
            )

            # Completed redelivery skips cleanly without altering segments
            res2 = await transcribe_video_audio(ctx, payload)
            self.assertTrue(res2.get("skipped"))
            self.assertEqual(len(state["segments"]), 2)  # type: ignore[arg-type]

    async def test_transcribe_errors_and_empty_speech_warning(self) -> None:
        from arq import Retry
        from app.jobs.transcribe_audio import transcribe_video_audio

        project_id = uuid.uuid4()
        video_id = uuid.uuid4()
        transcript_id = uuid.uuid4()
        audio_asset_id = uuid.uuid4()
        job_id = uuid.uuid4()
        audio_key = f"videos/{project_id}/{video_id}/audio.wav"
        payload = {
            "job_id": str(job_id),
            "transcript_id": str(transcript_id),
            "video_id": str(video_id),
            "project_id": str(project_id),
            "audio_asset_id": str(audio_asset_id),
            "audio_storage_key": audio_key,
        }

        with tempfile.TemporaryDirectory() as tmp:
            storage_root = Path(tmp)
            audio_file = storage_root / audio_key
            audio_file.parent.mkdir(parents=True, exist_ok=True)
            audio_file.write_bytes(b"RIFF0000WAVE")

            # Timeout triggers Retry
            state_to: dict[str, object] = {
                "job_status": "queued",
                "has_audio_asset": True,
                "audio_asset_id": audio_asset_id,
                "audio_storage_key": audio_key,
                "events": [],
                "segments": [],
            }
            ctx_to = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": str(storage_root),
                "db_session_factory": lambda: _FakeSession(state_to),
                "transcription_backend": AsyncMock(
                    transcribe=AsyncMock(side_effect=TranscriptionTimeoutError("timed out"))
                ),
            }
            with self.assertRaises(Retry):
                await transcribe_video_audio(ctx_to, payload)
            self.assertEqual(state_to["job_status"], "retrying")

            # Permanent MissingDependencyError fails immediately
            state_perm: dict[str, object] = {
                "job_status": "queued",
                "has_audio_asset": True,
                "audio_asset_id": audio_asset_id,
                "audio_storage_key": audio_key,
                "events": [],
                "segments": [],
            }
            ctx_perm = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": str(storage_root),
                "db_session_factory": lambda: _FakeSession(state_perm),
                "transcription_backend": AsyncMock(
                    transcribe=AsyncMock(side_effect=MissingDependencyError("no faster-whisper"))
                ),
            }
            fail_res = await transcribe_video_audio(ctx_perm, payload)
            self.assertEqual(fail_res["status"], "failed")
            self.assertEqual(state_perm["transcript_status"], "failed")

            # EmptySpeechError degrades gracefully with warning/limitation record
            state_empty: dict[str, object] = {
                "job_status": "queued",
                "has_audio_asset": True,
                "audio_asset_id": audio_asset_id,
                "audio_storage_key": audio_key,
                "events": [],
                "segments": [],
            }
            ctx_empty = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": str(storage_root),
                "db_session_factory": lambda: _FakeSession(state_empty),
                "transcription_backend": AsyncMock(
                    provider_name="fake",
                    model_name="base",
                    transcribe=AsyncMock(side_effect=EmptySpeechError("silence")),
                ),
            }
            empty_res = await transcribe_video_audio(ctx_empty, payload)
            self.assertEqual(empty_res["status"], "completed")
            self.assertEqual(empty_res["segment_count"], 0)
            self.assertIn("no_speech_detected", str(state_empty["warnings_json"]))

            # Missing audio VideoAsset fails explicitly without invoking backend
            state_missing: dict[str, object] = {
                "job_status": "queued",
                "has_audio_asset": False,
                "events": [],
                "segments": [],
            }
            ctx_missing = {
                "job_try": 1,
                "max_tries": 3,
                "storage_root": str(storage_root),
                "db_session_factory": lambda: _FakeSession(state_missing),
            }
            miss_res = await transcribe_video_audio(ctx_missing, payload)
            self.assertEqual(miss_res["status"], "failed")
            self.assertEqual(miss_res["error_code"], "audio_input_invalid")


if __name__ == "__main__":
    unittest.main()
