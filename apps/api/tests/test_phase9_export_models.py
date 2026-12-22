from __future__ import annotations

import ast
from pathlib import Path
import sys
import unittest

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.domain.ingestion import (  # noqa: E402
    BrandAssetType,
    ExportAspectRatio,
    ExportBackgroundStyle,
    ExportJobStatus,
    ExportLogoPlacement,
    ExportOutputFormat,
    ExportQualityPreset,
    ExportResolution,
)
from app.infrastructure.db.models import (  # noqa: E402
    BrandAsset,
    ExportJob,
    ExportTemplate,
    SubtitleTrack,
)


class Phase9ExportModelsTests(unittest.TestCase):
    def test_tables_columns_and_fks_registered(self) -> None:
        self.assertTrue(
            {
                "id",
                "workspace_id",
                "project_id",
                "asset_type",
                "name",
                "storage_key",
                "mime_type",
                "file_size_bytes",
                "sha256",
                "width",
                "height",
                "duration_ms",
                "has_audio",
            }.issubset(set(BrandAsset.__table__.columns.keys()))
        )
        self.assertEqual(
            {fk.target_fullname for fk in BrandAsset.__table__.foreign_keys},
            {"workspaces.id", "projects.id"},
        )

        self.assertTrue(
            {
                "id",
                "workspace_id",
                "is_system",
                "name",
                "aspect_ratio",
                "background_style",
                "background_color",
                "caption_style",
                "logo_asset_id",
                "logo_placement",
                "logo_opacity",
                "logo_scale_pct",
                "logo_margin_px",
                "intro_asset_id",
                "outro_asset_id",
                "audio_normalize",
                "audio_fade_ms",
            }.issubset(set(ExportTemplate.__table__.columns.keys()))
        )
        self.assertEqual(
            {fk.target_fullname for fk in ExportTemplate.__table__.foreign_keys},
            {"workspaces.id", "brand_assets.id"},
        )

        self.assertTrue(
            {
                "id",
                "workspace_id",
                "project_id",
                "video_id",
                "clip_id",
                "source_transcript_id",
                "cues",
                "original_cues_snapshot",
                "is_edited",
                "revision_number",
                "language",
                "srt_storage_key",
            }.issubset(set(SubtitleTrack.__table__.columns.keys()))
        )

        self.assertTrue(
            {
                "id",
                "workspace_id",
                "project_id",
                "video_id",
                "clip_id",
                "processing_job_id",
                "template_id",
                "subtitle_track_id",
                "status",
                "current_stage",
                "progress_pct",
                "eta_seconds",
                "fps",
                "out_time_ms",
                "source_start_ms",
                "source_end_ms",
                "concat_segments",
                "aspect_ratio",
                "resolution",
                "output_format",
                "quality_preset",
                "burn_subtitles",
                "export_srt_sidecar",
                "template_snapshot",
                "output_storage_key",
                "srt_storage_key",
                "output_size_bytes",
                "output_duration_ms",
                "output_width",
                "output_height",
                "output_sha256",
                "output_codec_video",
                "output_codec_audio",
                "quality_report",
                "warnings",
                "error_code",
            }.issubset(set(ExportJob.__table__.columns.keys()))
        )
        self.assertEqual(
            {fk.target_fullname for fk in ExportJob.__table__.foreign_keys},
            {
                "workspaces.id",
                "projects.id",
                "videos.id",
                "clip_candidates.id",
                "processing_jobs.id",
                "export_templates.id",
                "subtitle_tracks.id",
            },
        )

    def test_phase9_enums_match_contract(self) -> None:
        self.assertEqual([e.value for e in BrandAssetType], ["logo", "intro", "outro"])
        self.assertEqual([e.value for e in ExportAspectRatio], ["9:16", "16:9", "1:1"])
        self.assertEqual(
            [e.value for e in ExportBackgroundStyle], ["crop_fill", "fit_solid", "fit_blur"]
        )
        self.assertEqual(
            [e.value for e in ExportLogoPlacement],
            ["none", "top_left", "top_right", "bottom_left", "bottom_right"],
        )
        self.assertEqual([e.value for e in ExportResolution], ["720p", "1080p", "2160p"])
        self.assertEqual([e.value for e in ExportOutputFormat], ["mp4", "webm", "mov"])
        self.assertEqual([e.value for e in ExportQualityPreset], ["draft", "standard", "high"])
        self.assertEqual(
            [e.value for e in ExportJobStatus],
            ["queued", "processing", "verifying", "completed", "failed", "cancelled", "retrying"],
        )

    def test_alembic_0007_chains_from_0006_and_is_reversible(self) -> None:
        mig_path = (
            API_ROOT / "alembic" / "versions" / "0007_phase9_video_editing_export_tables.py"
        )
        self.assertTrue(mig_path.is_file())
        src = mig_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(mig_path))
        self.assertIn('revision: str = "0007_phase9_video_editing_export_tables"', src)
        self.assertIn(
            'down_revision: Union[str, Sequence[str], None] = "0006_phase8_publishing_tables"',
            src,
        )
        funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertTrue({"upgrade", "downgrade"}.issubset(funcs))


if __name__ == "__main__":
    unittest.main()
