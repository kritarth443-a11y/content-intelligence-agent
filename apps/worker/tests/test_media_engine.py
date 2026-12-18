from __future__ import annotations

import asyncio
from collections import namedtuple
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

from app.media import (
    AudioExtractionConfig,
    BoundingBox,
    ExtractedVideoMetadata,
    FFprobeError,
    MediaContext,
    MediaErrorCode,
    MediaPipelineOrchestrator,
    MediaPipelineRequest,
    MediaProcessingError,
    MediaValidationPolicy,
    NoOpVisualContextExtractor,
    PIPELINE_STAGES,
    TempMediaWorkspace,
    VisualSegment,
    build_audio_extract_command,
    ensure_sufficient_disk_space,
    extract_audio_track,
    generate_audio_storage_key,
    resolve_confined_storage_path,
    run_media_command,
    sweep_stale_workspaces,
    truncate_stderr,
    validate_extracted_metadata,
)

_DiskUsage = namedtuple("_DiskUsage", ["total", "used", "free"])


def _sample_metadata(*, has_audio: bool = True, duration_ms: int = 12000) -> ExtractedVideoMetadata:
    return ExtractedVideoMetadata(
        duration_ms=duration_ms,
        width=1920,
        height=1080,
        fps=30.0,
        aspect_ratio="16:9",
        video_codec="h264",
        audio_codec="aac" if has_audio else None,
        file_size_bytes=4096,
        bitrate_kbps=1500,
        has_audio=has_audio,
        audio_channels=2 if has_audio else 0,
        audio_sample_rate=48000 if has_audio else None,
    )


class MediaEngineSyncTests(unittest.TestCase):
    def test_ffprobe_error_subclasses_media_processing_error(self) -> None:
        err = FFprobeError("ffprobe_timeout", "timed out", retryable=True)
        self.assertIsInstance(err, MediaProcessingError)
        self.assertEqual(err.code, "ffprobe_timeout")
        self.assertTrue(err.retryable)
        self.assertEqual(err.stage, "probing_metadata")

    def test_truncate_stderr_bounds_and_collapses_whitespace(self) -> None:
        raw = b"line1\n   line2\t" + (b"x" * 500)
        preview = truncate_stderr(raw, limit=50)
        self.assertEqual(len(preview), 50)
        self.assertTrue(preview.startswith("line1 line2 x"))

    def test_disk_space_preflight_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch(
                "app.media.runner.shutil.disk_usage",
                return_value=_DiskUsage(total=1000, used=900, free=100),
            ):
                with self.assertRaises(MediaProcessingError) as ctx:
                    ensure_sufficient_disk_space(root, min_free_bytes=512)
                self.assertEqual(ctx.exception.code, MediaErrorCode.INSUFFICIENT_DISK_SPACE)
                self.assertTrue(ctx.exception.retryable)

            with patch(
                "app.media.runner.shutil.disk_usage",
                return_value=_DiskUsage(total=1000, used=200, free=800),
            ):
                free_bytes = ensure_sufficient_disk_space(root, min_free_bytes=512)
                self.assertEqual(free_bytes, 800)

    def test_storage_key_confinement_blocks_traversal_and_unsafe_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            valid = resolve_confined_storage_path(
                root,
                "videos/11111111-1111-1111-1111-111111111111/source.mp4",
            )
            self.assertTrue(valid.is_relative_to(root.resolve()))

            bad_keys = [
                "",
                "../escape.mp4",
                "videos/../../etc/passwd.mp4",
                "/abs/path.mp4",
                "videos\\backslash.mp4",
                "videos/null\x00byte.mp4",
                "C:/drive/letter.mp4",
                "videos/script.exe",
            ]
            for bad in bad_keys:
                with self.subTest(bad=bad):
                    with self.assertRaises(MediaProcessingError) as ctx:
                        resolve_confined_storage_path(root, bad)
                    self.assertEqual(ctx.exception.code, MediaErrorCode.INVALID_STORAGE_KEY)
                    self.assertFalse(ctx.exception.retryable)

    def test_validate_extracted_metadata_policies(self) -> None:
        valid_meta = _sample_metadata(has_audio=True, duration_ms=10_000)
        res = validate_extracted_metadata(valid_meta)
        self.assertTrue(res.valid)
        self.assertEqual(res.warnings, ())

        silent_meta = _sample_metadata(has_audio=False, duration_ms=10_000)
        silent_ok = validate_extracted_metadata(silent_meta)
        self.assertEqual(silent_ok.warnings, ("no_audio_stream",))

        with self.assertRaises(MediaProcessingError) as req_audio_ctx:
            validate_extracted_metadata(
                silent_meta,
                MediaValidationPolicy(require_audio_stream=True),
            )
        self.assertEqual(req_audio_ctx.exception.code, MediaErrorCode.MISSING_AUDIO_STREAM)

        with self.assertRaises(MediaProcessingError) as dur_ctx:
            validate_extracted_metadata(
                _sample_metadata(duration_ms=7201_000),
                MediaValidationPolicy(max_duration_seconds=7200),
            )
        self.assertEqual(dur_ctx.exception.code, MediaErrorCode.DURATION_EXCEEDED)

        with self.assertRaises(MediaProcessingError) as codec_ctx:
            validate_extracted_metadata(
                valid_meta,
                MediaValidationPolicy(allowed_video_codecs=frozenset({"vp9"})),
            )
        self.assertEqual(codec_ctx.exception.code, MediaErrorCode.UNSUPPORTED_CODEC)

    def test_build_audio_extract_command_uses_16khz_mono_pcm_and_no_shell(self) -> None:
        argv = build_audio_extract_command(
            Path("/tmp/source.mp4"),
            Path("/tmp/audio.wav"),
            AudioExtractionConfig(),
        )
        self.assertEqual(argv[0], "ffmpeg")
        self.assertIn("-vn", argv)
        self.assertEqual(argv[argv.index("-ac") + 1], "1")
        self.assertEqual(argv[argv.index("-ar") + 1], "16000")
        self.assertEqual(argv[argv.index("-c:a") + 1], "pcm_s16le")

    def test_temp_workspace_cleans_up_on_exception_and_orphan_sweeper_prunes_stale_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_root = Path(tmp)
            captured_root: Path | None = None

            with self.assertRaises(RuntimeError):
                with TempMediaWorkspace(video_id="vid-crash", temp_root=temp_root) as ws:
                    captured_root = ws.root
                    (ws.source_dir / "source.mp4").write_bytes(b"temp")
                    self.assertTrue(captured_root.is_dir())
                    raise RuntimeError("simulated worker crash")

            assert captured_root is not None
            self.assertFalse(captured_root.exists())

            # Stale vs fresh vs unrelated directory sweep check
            stale_dir = temp_root / "cia_media_stale_001"
            fresh_dir = temp_root / "cia_media_fresh_002"
            unrelated_dir = temp_root / "other_service_dir"
            for d in (stale_dir, fresh_dir, unrelated_dir):
                d.mkdir(parents=True)
                (d / "artifact.tmp").write_bytes(b"abc")

            now = time.time()
            os.utime(stale_dir, (now - 7200, now - 7200))
            os.utime(fresh_dir, (now - 30, now - 30))
            os.utime(unrelated_dir, (now - 7200, now - 7200))

            removed = sweep_stale_workspaces(
                temp_root,
                max_age_seconds=3600.0,
                now_ts=now,
            )
            self.assertEqual(removed, 1)
            self.assertFalse(stale_dir.exists())
            self.assertTrue(fresh_dir.exists())
            self.assertTrue(unrelated_dir.exists())


class MediaEngineAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_media_command_timeout_kills_and_waits(self) -> None:
        class _SlowProc:
            returncode = None

            def __init__(self) -> None:
                self.killed = False
                self.waited = False

            async def communicate(self) -> tuple[bytes, bytes]:
                await asyncio.sleep(5)
                return b"", b""

            def kill(self) -> None:
                self.killed = True

            async def wait(self) -> int:
                self.waited = True
                return -9

        proc = _SlowProc()
        with patch("app.media.runner.asyncio.create_subprocess_exec", return_value=proc):
            with self.assertRaises(MediaProcessingError) as ctx:
                await run_media_command(
                    ["ffmpeg", "-version"],
                    timeout_seconds=0.05,
                    exec_error_code=MediaErrorCode.FFMPEG_EXEC_FAILED,
                    timeout_error_code=MediaErrorCode.FFMPEG_TIMEOUT,
                    stage="extracting_audio",
                )
        self.assertTrue(proc.killed)
        self.assertTrue(proc.waited)
        self.assertEqual(ctx.exception.code, MediaErrorCode.FFMPEG_TIMEOUT)
        self.assertTrue(ctx.exception.retryable)

    async def test_run_media_command_handles_oserror_on_missing_binary(self) -> None:
        with patch(
            "app.media.runner.asyncio.create_subprocess_exec",
            side_effect=FileNotFoundError("ffmpeg missing"),
        ):
            with self.assertRaises(MediaProcessingError) as ctx:
                await run_media_command(
                    ["ffmpeg", "-version"],
                    timeout_seconds=5.0,
                    exec_error_code=MediaErrorCode.FFMPEG_EXEC_FAILED,
                    timeout_error_code=MediaErrorCode.FFMPEG_TIMEOUT,
                    stage="extracting_audio",
                )
        self.assertEqual(ctx.exception.code, MediaErrorCode.FFMPEG_EXEC_FAILED)
        self.assertTrue(ctx.exception.retryable)

    async def test_extract_audio_track_skips_silent_video_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "silent.mp4"
            src.write_bytes(b"video")
            out = root / "audio.wav"

            with patch("app.media.audio.run_media_command") as mock_cmd:
                res = await extract_audio_track(src, out, _sample_metadata(has_audio=False))

            mock_cmd.assert_not_called()
            self.assertFalse(res.produced)
            self.assertEqual(res.reason, "no_audio_stream")
            self.assertFalse(out.exists())

    async def test_extract_audio_track_produces_wav_hash_and_rejects_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source.mp4"
            src.write_bytes(b"fake-video-bytes")
            out = root / "audio.wav"
            wav_payload = b"RIFF0000WAVEfmt " + (b"\x01\x02" * 16)
            expected_sha = hashlib.sha256(wav_payload).hexdigest()

            async def _fake_ffmpeg_ok(argv: list[str], **_kwargs: object) -> object:
                Path(argv[-1]).write_bytes(wav_payload)
                from app.media.runner import CommandResult

                return CommandResult(returncode=0, stdout=b"", stderr=b"", elapsed_ms=12)

            with patch("app.media.audio.run_media_command", side_effect=_fake_ffmpeg_ok):
                res = await extract_audio_track(
                    src,
                    out,
                    _sample_metadata(has_audio=True, duration_ms=15000),
                    target_storage_key="videos/p/v/audio.wav",
                )

            self.assertTrue(res.produced)
            self.assertEqual(res.file_size_bytes, len(wav_payload))
            self.assertEqual(res.sha256, expected_sha)
            self.assertEqual(res.sample_rate_hz, 16000)
            self.assertEqual(res.channels, 1)

            # Empty 0-byte WAV artifact failure check
            empty_out = root / "empty.wav"

            async def _fake_ffmpeg_empty(argv: list[str], **_kwargs: object) -> object:
                Path(argv[-1]).write_bytes(b"")
                from app.media.runner import CommandResult

                return CommandResult(returncode=0, stdout=b"", stderr=b"", elapsed_ms=5)

            with patch("app.media.audio.run_media_command", side_effect=_fake_ffmpeg_empty):
                with self.assertRaises(MediaProcessingError) as empty_ctx:
                    await extract_audio_track(src, empty_out, _sample_metadata(has_audio=True))
                self.assertEqual(empty_ctx.exception.code, MediaErrorCode.EMPTY_OUTPUT_ARTIFACT)

            # Nonzero FFmpeg failure check
            async def _fake_ffmpeg_fail(_argv: list[str], **_kwargs: object) -> object:
                from app.media.runner import CommandResult

                return CommandResult(returncode=1, stdout=b"", stderr=b"Invalid codec", elapsed_ms=5)

            with patch("app.media.audio.run_media_command", side_effect=_fake_ffmpeg_fail):
                with self.assertRaises(MediaProcessingError) as fail_ctx:
                    await extract_audio_track(src, out, _sample_metadata(has_audio=True))
                self.assertEqual(fail_ctx.exception.code, MediaErrorCode.FFMPEG_NONZERO_EXIT)
                self.assertFalse(fail_ctx.exception.retryable)

    async def test_pipeline_orchestrator_runs_7_stages_idempotently_and_cleans_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage_root = root / "storage"
            temp_root = root / "scratch"
            project_id = uuid.uuid4()
            video_id = uuid.uuid4()
            source_key = f"videos/{project_id}/{video_id}/source.mp4"
            source_file = storage_root / source_key
            source_file.parent.mkdir(parents=True, exist_ok=True)
            original_video_bytes = b"\x00\x00\x00\x18ftypisom-original-source"
            source_file.write_bytes(original_video_bytes)

            probe_json = json.dumps(
                {
                    "format": {"duration": "22.5", "size": str(len(original_video_bytes)), "bit_rate": "800000"},
                    "streams": [
                        {
                            "codec_type": "video",
                            "codec_name": "h264",
                            "width": 1280,
                            "height": 720,
                            "avg_frame_rate": "30/1",
                        },
                        {
                            "codec_type": "audio",
                            "codec_name": "aac",
                            "channels": 2,
                            "sample_rate": "48000",
                        },
                    ],
                }
            ).encode("utf-8")

            wav_v1 = b"RIFF-audio-v1"
            wav_v2 = b"RIFF-audio-v2-retry"
            current_wav = wav_v1

            class _FakeExecProc:
                def __init__(self, stdout: bytes) -> None:
                    self.returncode = 0
                    self._stdout = stdout

                async def communicate(self) -> tuple[bytes, bytes]:
                    return self._stdout, b""

            async def _fake_subprocess(*argv: str, **_kwargs: object) -> _FakeExecProc:
                if argv[0] == "ffprobe":
                    return _FakeExecProc(probe_json)
                if argv[0] == "ffmpeg":
                    Path(argv[-1]).write_bytes(current_wav)
                    return _FakeExecProc(b"")
                raise AssertionError(f"Unexpected binary: {argv[0]}")

            observed_stages: list[tuple[str, int]] = []
            orchestrator = MediaPipelineOrchestrator()
            request = MediaPipelineRequest(
                project_id=project_id,
                video_id=video_id,
                storage_key=source_key,
                storage_root=storage_root,
                temp_root=temp_root,
                min_free_disk_bytes=1024,
            )

            with (
                patch("app.media.ffprobe.asyncio.create_subprocess_exec", side_effect=_fake_subprocess),
                patch("app.media.runner.asyncio.create_subprocess_exec", side_effect=_fake_subprocess),
                patch(
                    "app.media.runner.shutil.disk_usage",
                    return_value=_DiskUsage(total=10_000_000, used=1_000_000, free=9_000_000),
                ),
            ):
                result1 = await orchestrator.run(
                    request,
                    observer=lambda evt: observed_stages.append((evt.stage, evt.percent)),
                )

            self.assertEqual(tuple(observed_stages), PIPELINE_STAGES)
            self.assertTrue(result1.audio.produced)
            self.assertEqual(result1.visual_segments, ())

            expected_audio_key = generate_audio_storage_key(project_id, video_id)
            published_audio = storage_root / expected_audio_key
            self.assertEqual(published_audio.read_bytes(), wav_v1)
            # Source file must remain completely untouched
            self.assertEqual(source_file.read_bytes(), original_video_bytes)
            # Temp workspace must be empty after run
            self.assertEqual(list(temp_root.iterdir()), [])
            # Zero leftover .part staging files
            self.assertEqual(list((storage_root / f"videos/{project_id}/{video_id}").glob("*.part")), [])

            # Re-run with new output to verify idempotent atomic overwrite on retry
            current_wav = wav_v2
            with (
                patch("app.media.ffprobe.asyncio.create_subprocess_exec", side_effect=_fake_subprocess),
                patch("app.media.runner.asyncio.create_subprocess_exec", side_effect=_fake_subprocess),
                patch(
                    "app.media.runner.shutil.disk_usage",
                    return_value=_DiskUsage(total=10_000_000, used=1_000_000, free=9_000_000),
                ),
            ):
                result2 = await orchestrator.run(request)

            self.assertEqual(published_audio.read_bytes(), wav_v2)
            self.assertEqual(result2.audio.sha256, hashlib.sha256(wav_v2).hexdigest())

    async def test_pipeline_cleans_workspace_when_ffmpeg_fails_and_supports_visual_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage_root = root / "storage"
            temp_root = root / "scratch"
            project_id = uuid.uuid4()
            video_id = uuid.uuid4()
            source_key = f"videos/{project_id}/{video_id}/source.mp4"
            source_file = storage_root / source_key
            source_file.parent.mkdir(parents=True, exist_ok=True)
            source_file.write_bytes(b"sample-video")

            probe_json = json.dumps(
                {
                    "format": {"duration": "8.0", "size": "12", "bit_rate": "500000"},
                    "streams": [
                        {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920},
                        {"codec_type": "audio", "codec_name": "aac", "channels": 1, "sample_rate": "44100"},
                    ],
                }
            ).encode("utf-8")

            class _FakeExecProc:
                def __init__(self, code: int, stdout: bytes, stderr: bytes = b"") -> None:
                    self.returncode = code
                    self._stdout = stdout
                    self._stderr = stderr

                async def communicate(self) -> tuple[bytes, bytes]:
                    return self._stdout, self._stderr

            async def _fake_fail_ffmpeg(*argv: str, **_kwargs: object) -> _FakeExecProc:
                if argv[0] == "ffprobe":
                    return _FakeExecProc(0, probe_json)
                return _FakeExecProc(1, b"", b"corrupt audio frame")

            orchestrator = MediaPipelineOrchestrator()
            request = MediaPipelineRequest(
                project_id=project_id,
                video_id=video_id,
                storage_key=source_key,
                storage_root=storage_root,
                temp_root=temp_root,
                min_free_disk_bytes=1024,
            )

            with (
                patch("app.media.ffprobe.asyncio.create_subprocess_exec", side_effect=_fake_fail_ffmpeg),
                patch("app.media.runner.asyncio.create_subprocess_exec", side_effect=_fake_fail_ffmpeg),
                patch(
                    "app.media.runner.shutil.disk_usage",
                    return_value=_DiskUsage(total=10_000_000, used=1_000_000, free=9_000_000),
                ),
            ):
                with self.assertRaises(MediaProcessingError) as ctx:
                    await orchestrator.run(request)

            self.assertEqual(ctx.exception.code, MediaErrorCode.FFMPEG_NONZERO_EXIT)
            self.assertEqual(ctx.exception.stage, "extracting_audio")
            self.assertEqual(list(temp_root.iterdir()), [])
            self.assertFalse(
                (storage_root / generate_audio_storage_key(project_id, video_id)).exists()
            )

            # Verify custom VisualContextExtractor + MediaContext contract
            class _FakeVisualExtractor:
                async def extract(
                    self,
                    source_path: Path,
                    metadata: ExtractedVideoMetadata,
                ) -> list[VisualSegment]:
                    _ = source_path
                    return [
                        VisualSegment(
                            start_ms=0,
                            end_ms=metadata.duration_ms,
                            scene_change=True,
                            speaker_bbox=BoundingBox(x=10, y=20, width=200, height=300),
                        )
                    ]

            noop = NoOpVisualContextExtractor()
            self.assertEqual(await noop.extract(source_file, _sample_metadata()), [])

            custom = _FakeVisualExtractor()
            segments = await custom.extract(source_file, _sample_metadata(duration_ms=8000))
            context = MediaContext(
                media_asset_id=video_id,
                duration_ms=8000,
                metadata=_sample_metadata(duration_ms=8000),
                visual_segments=segments,
            )
            self.assertEqual(len(context.visual_segments), 1)
            self.assertTrue(context.visual_segments[0].scene_change)


if __name__ == "__main__":
    unittest.main()
