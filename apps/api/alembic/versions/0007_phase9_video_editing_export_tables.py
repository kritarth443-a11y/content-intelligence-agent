"""Phase 9 video editing, templates, brand assets, subtitles, and export jobs.

Revision ID: 0007_phase9_video_editing_export_tables
Revises: 0006_phase8_publishing_tables
Create Date: 2026-12-22 11:15:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_phase9_video_editing_export_tables"
down_revision: Union[str, Sequence[str], None] = "0006_phase8_publishing_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.create_table(
        "brand_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("asset_type", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "asset_type IN ('logo', 'intro', 'outro')",
            name="brand_assets_type_valid",
        ),
        sa.CheckConstraint("file_size_bytes > 0", name="brand_assets_size_positive"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brand_assets_workspace_id", "brand_assets", ["workspace_id"], unique=False)
    op.create_index("ix_brand_assets_project_id", "brand_assets", ["project_id"], unique=False)
    op.create_index("ix_brand_assets_asset_type", "brand_assets", ["asset_type"], unique=False)

    op.create_table(
        "export_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("aspect_ratio", sa.String(length=16), nullable=False),
        sa.Column("background_style", sa.String(length=24), nullable=False),
        sa.Column("background_color", sa.String(length=7), nullable=False),
        sa.Column("caption_style", json_type, nullable=False),
        sa.Column("logo_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("logo_placement", sa.String(length=24), nullable=False),
        sa.Column("logo_opacity", sa.Float(), nullable=False),
        sa.Column("logo_scale_pct", sa.Integer(), nullable=False),
        sa.Column("logo_margin_px", sa.Integer(), nullable=False),
        sa.Column("intro_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("outro_asset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("audio_normalize", sa.Boolean(), nullable=False),
        sa.Column("audio_fade_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "aspect_ratio IN ('9:16', '16:9', '1:1')",
            name="export_templates_aspect_ratio_valid",
        ),
        sa.CheckConstraint(
            "background_style IN ('crop_fill', 'fit_solid', 'fit_blur')",
            name="export_templates_background_style_valid",
        ),
        sa.CheckConstraint(
            "logo_placement IN ('none', 'top_left', 'top_right', 'bottom_left', 'bottom_right')",
            name="export_templates_logo_placement_valid",
        ),
        sa.CheckConstraint(
            "logo_opacity >= 0.1 AND logo_opacity <= 1.0",
            name="export_templates_logo_opacity_range",
        ),
        sa.CheckConstraint(
            "logo_scale_pct >= 5 AND logo_scale_pct <= 35",
            name="export_templates_logo_scale_range",
        ),
        sa.CheckConstraint(
            "logo_margin_px >= 0 AND logo_margin_px <= 200",
            name="export_templates_logo_margin_range",
        ),
        sa.CheckConstraint(
            "audio_fade_ms >= 0 AND audio_fade_ms <= 5000",
            name="export_templates_audio_fade_range",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["logo_asset_id"], ["brand_assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["intro_asset_id"], ["brand_assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["outro_asset_id"], ["brand_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_export_templates_workspace_id", "export_templates", ["workspace_id"], unique=False)
    op.create_index("ix_export_templates_is_system", "export_templates", ["is_system"], unique=False)

    op.create_table(
        "subtitle_tracks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("clip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_transcript_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cues", json_type, nullable=False),
        sa.Column("original_cues_snapshot", json_type, nullable=False),
        sa.Column("is_edited", sa.Boolean(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("srt_storage_key", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision_number >= 1", name="subtitle_tracks_revision_positive"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["clip_id"], ["clip_candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_transcript_id"], ["transcripts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_subtitle_tracks_workspace_id", "subtitle_tracks", ["workspace_id"], unique=False)
    op.create_index("ix_subtitle_tracks_project_id", "subtitle_tracks", ["project_id"], unique=False)
    op.create_index("ix_subtitle_tracks_video_id", "subtitle_tracks", ["video_id"], unique=False)
    op.create_index("ix_subtitle_tracks_clip_id", "subtitle_tracks", ["clip_id"], unique=False)

    op.create_table(
        "export_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("clip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("processing_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("subtitle_track_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_stage", sa.String(length=64), nullable=False),
        sa.Column("progress_pct", sa.Integer(), nullable=False),
        sa.Column("eta_seconds", sa.Integer(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.Column("out_time_ms", sa.Integer(), nullable=True),
        sa.Column("source_start_ms", sa.Integer(), nullable=False),
        sa.Column("source_end_ms", sa.Integer(), nullable=False),
        sa.Column("concat_segments", json_type, nullable=True),
        sa.Column("aspect_ratio", sa.String(length=16), nullable=False),
        sa.Column("resolution", sa.String(length=16), nullable=False),
        sa.Column("output_format", sa.String(length=16), nullable=False),
        sa.Column("quality_preset", sa.String(length=16), nullable=False),
        sa.Column("burn_subtitles", sa.Boolean(), nullable=False),
        sa.Column("export_srt_sidecar", sa.Boolean(), nullable=False),
        sa.Column("template_snapshot", json_type, nullable=False),
        sa.Column("output_storage_key", sa.String(length=512), nullable=True),
        sa.Column("srt_storage_key", sa.String(length=512), nullable=True),
        sa.Column("output_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("output_duration_ms", sa.Integer(), nullable=True),
        sa.Column("output_width", sa.Integer(), nullable=True),
        sa.Column("output_height", sa.Integer(), nullable=True),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("output_codec_video", sa.String(length=64), nullable=True),
        sa.Column("output_codec_audio", sa.String(length=64), nullable=True),
        sa.Column("quality_report", json_type, nullable=True),
        sa.Column("warnings", json_type, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'verifying', 'completed', 'failed', 'cancelled', 'retrying')",
            name="export_jobs_status_valid",
        ),
        sa.CheckConstraint(
            "progress_pct >= 0 AND progress_pct <= 100",
            name="export_jobs_progress_range",
        ),
        sa.CheckConstraint(
            "source_start_ms >= 0 AND source_end_ms > source_start_ms",
            name="export_jobs_bounds_valid",
        ),
        sa.CheckConstraint(
            "aspect_ratio IN ('9:16', '16:9', '1:1')",
            name="export_jobs_aspect_ratio_valid",
        ),
        sa.CheckConstraint(
            "resolution IN ('720p', '1080p', '2160p')",
            name="export_jobs_resolution_valid",
        ),
        sa.CheckConstraint(
            "output_format IN ('mp4', 'webm', 'mov')",
            name="export_jobs_output_format_valid",
        ),
        sa.CheckConstraint(
            "quality_preset IN ('draft', 'standard', 'high')",
            name="export_jobs_quality_preset_valid",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["clip_id"], ["clip_candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["processing_job_id"], ["processing_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["template_id"], ["export_templates.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["subtitle_track_id"], ["subtitle_tracks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_export_jobs_workspace_id", "export_jobs", ["workspace_id"], unique=False)
    op.create_index("ix_export_jobs_project_id", "export_jobs", ["project_id"], unique=False)
    op.create_index("ix_export_jobs_video_id", "export_jobs", ["video_id"], unique=False)
    op.create_index("ix_export_jobs_clip_id", "export_jobs", ["clip_id"], unique=False)
    op.create_index("ix_export_jobs_status", "export_jobs", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_export_jobs_status", table_name="export_jobs")
    op.drop_index("ix_export_jobs_clip_id", table_name="export_jobs")
    op.drop_index("ix_export_jobs_video_id", table_name="export_jobs")
    op.drop_index("ix_export_jobs_project_id", table_name="export_jobs")
    op.drop_index("ix_export_jobs_workspace_id", table_name="export_jobs")
    op.drop_table("export_jobs")

    op.drop_index("ix_subtitle_tracks_clip_id", table_name="subtitle_tracks")
    op.drop_index("ix_subtitle_tracks_video_id", table_name="subtitle_tracks")
    op.drop_index("ix_subtitle_tracks_project_id", table_name="subtitle_tracks")
    op.drop_index("ix_subtitle_tracks_workspace_id", table_name="subtitle_tracks")
    op.drop_table("subtitle_tracks")

    op.drop_index("ix_export_templates_is_system", table_name="export_templates")
    op.drop_index("ix_export_templates_workspace_id", table_name="export_templates")
    op.drop_table("export_templates")

    op.drop_index("ix_brand_assets_asset_type", table_name="brand_assets")
    op.drop_index("ix_brand_assets_project_id", table_name="brand_assets")
    op.drop_index("ix_brand_assets_workspace_id", table_name="brand_assets")
    op.drop_table("brand_assets")
