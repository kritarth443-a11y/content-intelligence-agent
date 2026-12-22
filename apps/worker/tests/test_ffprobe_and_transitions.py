from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.jobs.probe_metadata import resolve_confined_storage_path, should_skip_terminal_job
from app.main import WorkerSettings
from app.media.errors import MediaProcessingError
from app.media.ffprobe import FFprobeError, parse_ffprobe_output, parse_fps, run_ffprobe


def test_parse_ffprobe_output_valid_h264_aac() -> None:
    sample = json.dumps(
        {
            "format": {"duration": "125.432", "size": "15728640", "bit_rate": "1003200"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "30000/1001",
                    "display_aspect_ratio": "16:9",
                },
                {
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "channels": 2,
                    "sample_rate": "48000",
                },
            ],
        }
    )
    meta = parse_ffprobe_output(sample, file_size_bytes=15728640)
    assert meta.duration_ms == 125432
    assert meta.width == 1920
    assert meta.height == 1080
    assert meta.fps == 29.97
    assert meta.aspect_ratio == "16:9"
    assert meta.video_codec == "h264"
    assert meta.audio_codec == "aac"
    assert meta.has_audio is True
    assert meta.audio_channels == 2
    assert meta.audio_sample_rate == 48000
    assert meta.bitrate_kbps == 1003


def test_parse_ffprobe_output_missing_audio_track() -> None:
    sample = json.dumps(
        {
            "format": {"duration": "10.0", "bit_rate": "500000"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "vp9",
                    "width": 1080,
                    "height": 1920,
                    "avg_frame_rate": "60/1",
                }
            ],
        }
    )
    meta = parse_ffprobe_output(sample, file_size_bytes=625000)
    assert meta.has_audio is False
    assert meta.audio_codec is None
    assert meta.audio_channels == 0
    assert meta.audio_sample_rate is None
    assert meta.aspect_ratio == "9:16"
    assert meta.fps == 60.0


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json",
        "{}",
        json.dumps({"format": {"duration": "5.0"}, "streams": [{"codec_type": "audio", "codec_name": "aac"}]}),
        json.dumps({"format": {"duration": "0"}, "streams": [{"codec_type": "video", "width": 100, "height": 100}]}),
    ],
)
def test_parse_ffprobe_output_rejects_corrupt_or_non_video(raw: str) -> None:
    with pytest.raises(FFprobeError):
        parse_ffprobe_output(raw, file_size_bytes=128)


def test_parse_fps_edge_cases() -> None:
    assert parse_fps("0/0") == 0.0
    assert parse_fps("bad") == 0.0
    assert parse_fps(None) == 0.0
    assert parse_fps("24000/1001") == 23.976


@pytest.mark.asyncio
async def test_run_ffprobe_timeout_kills_process(tmp_path: Path) -> None:
    video = tmp_path / "sample.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypisom")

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
    with patch("app.media.ffprobe.asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)):
        with pytest.raises(FFprobeError) as exc_info:
            await run_ffprobe(video, timeout_seconds=0.05)

    assert exc_info.value.code == "ffprobe_timeout"
    assert exc_info.value.retryable is True
    assert proc.killed is True
    assert proc.waited is True


def test_worker_registers_probe_job_and_confines_paths(tmp_path: Path) -> None:
    func_names = [fn.__name__ for fn in WorkerSettings.functions]
    assert "probe_video_metadata" in func_names
    assert should_skip_terminal_job("completed") is True
    assert should_skip_terminal_job("cancelled") is True
    assert should_skip_terminal_job("queued") is False

    ok = resolve_confined_storage_path(tmp_path, "videos/p1/v1/source.mp4")
    assert ok.is_relative_to(tmp_path.resolve())

    with pytest.raises((FFprobeError, MediaProcessingError)):
        resolve_confined_storage_path(tmp_path, "../escape.mp4")
    with pytest.raises((FFprobeError, MediaProcessingError)):
        resolve_confined_storage_path(tmp_path, "videos/p1/v1/source.exe")
