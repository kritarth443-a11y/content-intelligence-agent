from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from app.editing.pipeline import (  # noqa: E402
    ExportRenderConfig,
    QualityVerificationError,
    execute_export_pipeline,
)
from app.editing.progress import RenderProgressSnapshot  # noqa: E402
from app.editing.schemas import (  # noqa: E402
    EffectiveTemplateConfig,
    ExportQualityReport,
    QualityCheckItem,
    SubtitleCueItem,
    TrimSegmentSpec,
)
from app.editing.verify import ExportProbeDetails, verify_rendered_export  # noqa: E402
from app.media.errors import MediaErrorCode, MediaProcessingError  # noqa: E402
from app.media.ffprobe import ExtractedVideoMetadata  # noqa: E402

_HAS_ARQ = importlib.util.find_spec("arq") is not None


class Phase9EditingPipelineTests(unittest.IsolatedAsyncioTestCase):
    def _base_config(self, storage_root: Path, **overrides: object) -> ExportRenderConfig:
        export_id = uuid.uuid4()
        params: dict[str, object] = {
            "export_id": export_id,
            "video_id": uuid.uuid4(),
            "storage_root": storage_root,
            "source_storage_key": "videos/proj/vid/source.mp4",
            "output_storage_key": f"exports/ws/{export_id}/export.mp4",
            "srt_storage_key": f"exports/ws/{export_id}/subtitles.srt",
            "source_has_audio": True,
            "segments": (TrimSegmentSpec(start_ms=1000, end_ms=11000),),
            "resolution": "1080p",
            "output_format": "mp4",
            "quality_preset": "standard",
            "template": EffectiveTemplateConfig(aspect_ratio="9:16"),
            "burn_subtitles": True,
            "export_srt_sidecar": True,
            "cues": (
                SubtitleCueItem(id="cue-1", start_ms=500, end_ms=4500, text="Hello world"),
                SubtitleCueItem(id="cue-2", start_ms=5000, end_ms=9000, text="Second caption"),
            ),
            "ffmpeg_timeout_seconds": 30.0,
            "ffprobe_timeout_seconds": 10.0,
            "min_free_disk_bytes": 1024,
        }
        params.update(overrides)
        return ExportRenderConfig(**params)  # type: ignore[arg-type]

    async def test_execute_export_pipeline_publishes_verified_artifacts_and_cleans_temp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage_root = root / "storage"
            temp_root = root / "temp"
            src_file = storage_root / "videos/proj/vid/source.mp4"
            src_file.parent.mkdir(parents=True, exist_ok=True)
            src_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 512)

            progress_seen: list[RenderProgressSnapshot] = []
            stages_seen: list[str] = []

            async def fake_runner(
                argv: list[str],
                *,
                cwd: Path,
                expected_duration_ms: int,
                timeout_seconds: float,
                on_progress=None,
                cancel_checker=None,
            ) -> None:
                output_path = cwd / argv[-1]
                output_path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"X" * 2048)
                if on_progress is not None:
                    await on_progress(
                        RenderProgressSnapshot(
                            out_time_ms=expected_duration_ms // 2,
                            progress_pct=55,
                            fps=29.5,
                            speed=1.4,
                            eta_seconds=2,
                        )
                    )

            async def fake_prober(
                output_path: Path,
                *,
                expected_total_duration_ms: int,
                expected_clip_duration_ms: int,
                aspect_ratio: str,
                resolution: str,
                output_format: str,
                cues,
                expect_audio: bool,
                ffprobe_bin: str = "ffprobe",
                timeout_seconds: float = 30.0,
            ) -> tuple[ExportQualityReport, ExportProbeDetails]:
                meta = ExtractedVideoMetadata(
                    duration_ms=10000,
                    width=1080,
                    height=1920,
                    fps=30.0,
                    aspect_ratio="9:16",
                    video_codec="h264",
                    audio_codec="aac",
                    file_size_bytes=output_path.stat().st_size,
                    bitrate_kbps=1200,
                    has_audio=True,
                    audio_channels=2,
                    audio_sample_rate=48000,
                )
                details = ExportProbeDetails(
                    metadata=meta,
                    video_duration_ms=10000,
                    audio_duration_ms=10000,
                    video_start_ms=0,
                    audio_start_ms=0,
                    pix_fmt="yuv420p",
                )
                report = verify_rendered_export(
                    file_exists=True,
                    file_size_bytes=output_path.stat().st_size,
                    probe=details,
                    expected_total_duration_ms=expected_total_duration_ms,
                    expected_clip_duration_ms=expected_clip_duration_ms,
                    aspect_ratio=aspect_ratio,  # type: ignore[arg-type]
                    resolution=resolution,  # type: ignore[arg-type]
                    output_format=output_format,  # type: ignore[arg-type]
                    cues=cues,
                    expect_audio=expect_audio,
                )
                return report, details

            async def on_prog(snap: RenderProgressSnapshot) -> None:
                progress_seen.append(snap)

            async def on_stage(stage: str, pct: int, msg: str) -> None:
                stages_seen.append(stage)

            cfg = self._base_config(storage_root, temp_root=temp_root)
            result = await execute_export_pipeline(
                cfg,
                on_stage=on_stage,
                on_progress=on_prog,
                ffmpeg_runner=fake_runner,
                quality_prober=fake_prober,
            )

            self.assertTrue(result.quality_report.passed)
            self.assertEqual(result.probe_details.metadata.width, 1080)
            self.assertEqual(result.probe_details.metadata.height, 1920)
            self.assertGreater(result.output_size_bytes, 100)
            self.assertTrue((storage_root / result.output_storage_key).is_file())
            self.assertIsNotNone(result.srt_storage_key)
            assert result.srt_storage_key is not None
            self.assertTrue((storage_root / result.srt_storage_key).is_file())
            self.assertIn("rendering_video", stages_seen)
            self.assertIn("verifying_quality", stages_seen)
            self.assertEqual(len(progress_seen), 1)
            self.assertEqual(list(temp_root.glob("cia_export_*")), [])

    async def test_failed_quality_check_blocks_publish_and_cleans_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage_root = root / "storage"
            temp_root = root / "temp"
            src_file = storage_root / "videos/proj/vid/source.mp4"
            src_file.parent.mkdir(parents=True, exist_ok=True)
            src_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 512)

            async def fake_runner(argv: list[str], *, cwd: Path, **_: object) -> None:
                (cwd / argv[-1]).write_bytes(b"rendered-bad-dimensions")

            async def bad_prober(output_path: Path, **_: object):
                report = ExportQualityReport(
                    passed=False,
                    checks=[
                        QualityCheckItem(
                            name="aspect_ratio_and_dimensions",
                            status="fail",
                            expected="1080x1920",
                            actual="1920x1080",
                            message="Wrong output dimensions",
                        )
                    ],
                    failed_reasons=["aspect_ratio_and_dimensions: Wrong output dimensions"],
                )
                return report, None

            cfg = self._base_config(storage_root, temp_root=temp_root)
            with self.assertRaises(QualityVerificationError) as ctx:
                await execute_export_pipeline(
                    cfg,
                    ffmpeg_runner=fake_runner,
                    quality_prober=bad_prober,
                )

            self.assertFalse(ctx.exception.report.passed)
            self.assertFalse((storage_root / cfg.output_storage_key).exists())
            self.assertEqual(list(temp_root.glob("cia_export_*")), [])

    async def test_cancellation_aborts_before_publish_and_rejects_traversal_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage_root = root / "storage"
            temp_root = root / "temp"
            src_file = storage_root / "videos/proj/vid/source.mp4"
            src_file.parent.mkdir(parents=True, exist_ok=True)
            src_file.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 256)

            bad_cfg = self._base_config(storage_root, source_storage_key="../etc/passwd")
            with self.assertRaises(MediaProcessingError) as bad_ctx:
                await execute_export_pipeline(bad_cfg)
            self.assertEqual(bad_ctx.exception.code, MediaErrorCode.INVALID_STORAGE_KEY)

            async def cancel_check() -> bool:
                return True

            cfg = self._base_config(storage_root, temp_root=temp_root)
            with self.assertRaises(MediaProcessingError) as cancel_ctx:
                await execute_export_pipeline(cfg, cancel_checker=cancel_check)
            self.assertEqual(cancel_ctx.exception.code, MediaErrorCode.CANCELLED)
            self.assertEqual(list(temp_root.glob("cia_export_*")), [])

    def test_worker_main_registers_render_video_export_and_cleanup(self) -> None:
        main_src = (WORKER_ROOT / "app" / "main.py").read_text(encoding="utf-8")
        tree = ast.parse(main_src)
        names = {
            node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
        }
        self.assertIn("render_video_export", names)
        self.assertIn("sweep_stale_workspaces", names)
        self.assertIn("cia_export_", main_src)


@unittest.skipUnless(_HAS_ARQ, "arq required for render_video_export worker job tests")
class Phase9WorkerTaskRegistrationTests(unittest.TestCase):
    def test_render_video_export_is_registered_in_worker_settings(self) -> None:
        from app.jobs.render_export import render_video_export
        from app.main import WorkerSettings

        self.assertIn(render_video_export, WorkerSettings.functions)
