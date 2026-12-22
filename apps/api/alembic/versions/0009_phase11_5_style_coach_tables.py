"""Phase 11.5 creator style blueprints, reference videos, coaching reports, and telemetry extensions.

Revision ID: 0009_phase11_5_style_coach_tables
Revises: 0008_phase10_auth_workspace_quota_tables
Create Date: 2026-12-22 13:15:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_phase11_5_style_coach_tables"
down_revision: Union[str, Sequence[str], None] = "0008_phase10_auth_workspace_quota_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.create_table(
        "style_blueprints",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("creator_label", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="draft", nullable=False),
        sa.Column("inspiration_attestation_accepted", sa.Boolean(), nullable=False),
        sa.Column(
            "auto_delete_references_after_extract",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("reference_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("quantitative_profile", json_type, nullable=False),
        sa.Column("narrative_profile", json_type, nullable=False),
        sa.Column("generated_export_template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("schema_version", sa.String(length=32), nullable=True),
        sa.Column("limitations_disclosure", sa.Text(), server_default="", nullable=False),
        sa.Column("validation_warnings", json_type, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'queued', 'processing', 'ready', 'failed', 'archived')",
            name="style_blueprints_status_valid",
        ),
        sa.CheckConstraint("reference_count >= 0", name="style_blueprints_ref_count_non_neg"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["generated_export_template_id"], ["export_templates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_style_blueprints_workspace_id", "style_blueprints", ["workspace_id"])
    op.create_index("ix_style_blueprints_status", "style_blueprints", ["status"])

    op.create_table(
        "style_reference_videos",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blueprint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column(
            "is_source_deleted",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="uploaded", nullable=False),
        sa.Column("extracted_metrics", json_type, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('uploaded', 'queued', 'extracting', 'completed', 'failed', 'cleaned_up')",
            name="style_reference_videos_status_valid",
        ),
        sa.CheckConstraint("file_size_bytes >= 0", name="style_reference_videos_size_non_neg"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["blueprint_id"], ["style_blueprints.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("blueprint_id", "sha256", name="uq_style_ref_blueprint_sha256"),
    )
    op.create_index(
        "ix_style_reference_videos_workspace_id", "style_reference_videos", ["workspace_id"]
    )
    op.create_index(
        "ix_style_reference_videos_blueprint_id", "style_reference_videos", ["blueprint_id"]
    )

    op.create_table(
        "style_coaching_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transcript_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("blueprint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="queued", nullable=False),
        sa.Column("user_video_metrics", json_type, nullable=False),
        sa.Column("gap_analysis", json_type, nullable=False),
        sa.Column("alignment_score", sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column("dimension_scores", json_type, nullable=False),
        sa.Column("timestamped_actions", json_type, nullable=False),
        sa.Column("phase_handoff_presets", json_type, nullable=False),
        sa.Column("generated_export_template_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("schema_version", sa.String(length=32), nullable=True),
        sa.Column("limitations_disclosure", sa.Text(), server_default="", nullable=False),
        sa.Column("validation_warnings", json_type, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="style_coaching_reports_status_valid",
        ),
        sa.CheckConstraint(
            "alignment_score IS NULL OR (alignment_score >= 0 AND alignment_score <= 100)",
            name="style_coaching_reports_alignment_range",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transcript_id"], ["transcripts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["blueprint_id"], ["style_blueprints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["generated_export_template_id"], ["export_templates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_style_coaching_reports_workspace_id", "style_coaching_reports", ["workspace_id"])
    op.create_index("ix_style_coaching_reports_project_id", "style_coaching_reports", ["project_id"])
    op.create_index("ix_style_coaching_reports_video_id", "style_coaching_reports", ["video_id"])
    op.create_index("ix_style_coaching_reports_blueprint_id", "style_coaching_reports", ["blueprint_id"])

    # Extend llm_usage_records cleanly for Phase 11.5 telemetry
    op.add_column(
        "llm_usage_records",
        sa.Column("style_blueprint_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "llm_usage_records",
        sa.Column("style_coaching_report_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_llm_usage_style_blueprint_id",
        "llm_usage_records",
        "style_blueprints",
        ["style_blueprint_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_llm_usage_style_coaching_report_id",
        "llm_usage_records",
        "style_coaching_reports",
        ["style_coaching_report_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_llm_usage_records_style_blueprint_id",
        "llm_usage_records",
        ["style_blueprint_id"],
    )
    op.create_index(
        "ix_llm_usage_records_style_coaching_report_id",
        "llm_usage_records",
        ["style_coaching_report_id"],
    )
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair', 'publishing_full', 'publishing_section', 'publishing_repair', 'style_blueprint', 'style_coaching', 'style_repair')",
    )


def downgrade() -> None:
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair', 'publishing_full', 'publishing_section', 'publishing_repair')",
    )
    op.drop_index("ix_llm_usage_records_style_coaching_report_id", table_name="llm_usage_records")
    op.drop_index("ix_llm_usage_records_style_blueprint_id", table_name="llm_usage_records")
    op.drop_constraint("fk_llm_usage_style_coaching_report_id", "llm_usage_records", type_="foreignkey")
    op.drop_constraint("fk_llm_usage_style_blueprint_id", "llm_usage_records", type_="foreignkey")
    op.drop_column("llm_usage_records", "style_coaching_report_id")
    op.drop_column("llm_usage_records", "style_blueprint_id")

    op.drop_index("ix_style_coaching_reports_blueprint_id", table_name="style_coaching_reports")
    op.drop_index("ix_style_coaching_reports_video_id", table_name="style_coaching_reports")
    op.drop_index("ix_style_coaching_reports_project_id", table_name="style_coaching_reports")
    op.drop_index("ix_style_coaching_reports_workspace_id", table_name="style_coaching_reports")
    op.drop_table("style_coaching_reports")

    op.drop_index("ix_style_reference_videos_blueprint_id", table_name="style_reference_videos")
    op.drop_index("ix_style_reference_videos_workspace_id", table_name="style_reference_videos")
    op.drop_table("style_reference_videos")

    op.drop_index("ix_style_blueprints_status", table_name="style_blueprints")
    op.drop_index("ix_style_blueprints_workspace_id", table_name="style_blueprints")
    op.drop_table("style_blueprints")
