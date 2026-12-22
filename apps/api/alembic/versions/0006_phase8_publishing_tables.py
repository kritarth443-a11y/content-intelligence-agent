"""Phase 8 publishing content packages, revisions, and LLM telemetry extension.

Revision ID: 0006_phase8_publishing_tables
Revises: 0005_phase7_clip_intelligence_tables
Create Date: 2026-12-22 10:45:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase8_publishing_tables"
down_revision: Union[str, Sequence[str], None] = "0005_phase7_clip_intelligence_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.create_table(
        "publishing_packages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transcript_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("clip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("warnings_acknowledged", sa.Boolean(), nullable=False),
        sa.Column("video_purpose", sa.String(length=32), nullable=False),
        sa.Column("target_platforms", json_type, nullable=False),
        sa.Column("tone", sa.String(length=32), nullable=False),
        sa.Column("audience", sa.String(length=200), nullable=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("hooks", json_type, nullable=False),
        sa.Column("titles", json_type, nullable=False),
        sa.Column("captions", json_type, nullable=False),
        sa.Column("description", json_type, nullable=False),
        sa.Column("hashtags", json_type, nullable=False),
        sa.Column("ctas", json_type, nullable=False),
        sa.Column("ai_baseline_snapshot", json_type, nullable=False),
        sa.Column("user_edited_sections", json_type, nullable=False),
        sa.Column("validation_warnings", json_type, nullable=False),
        sa.Column("is_edited", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="publishing_packages_status_valid",
        ),
        sa.CheckConstraint(
            "approval_status IN ('draft', 'approved', 'needs_revision')",
            name="publishing_packages_approval_status_valid",
        ),
        sa.CheckConstraint(
            "video_purpose IN ('educational', 'commentary', 'storytelling', 'product_demo', "
            "'podcast_interview', 'tutorial', 'news_analysis', 'general')",
            name="publishing_packages_video_purpose_valid",
        ),
        sa.CheckConstraint(
            "tone IN ('neutral', 'informative', 'conversational', 'direct')",
            name="publishing_packages_tone_valid",
        ),
        sa.CheckConstraint("revision_number >= 1", name="publishing_packages_revision_positive"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transcript_id"], ["transcripts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["clip_id"], ["clip_candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["content_analyses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_publishing_packages_workspace_id", "publishing_packages", ["workspace_id"], unique=False)
    op.create_index("ix_publishing_packages_project_id", "publishing_packages", ["project_id"], unique=False)
    op.create_index("ix_publishing_packages_video_id", "publishing_packages", ["video_id"], unique=False)
    op.create_index("ix_publishing_packages_clip_id", "publishing_packages", ["clip_id"], unique=False)
    op.create_index("ix_publishing_packages_approval_status", "publishing_packages", ["approval_status"], unique=False)

    op.create_table(
        "publishing_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("publishing_package_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("change_type", sa.String(length=32), nullable=False),
        sa.Column("changed_sections", json_type, nullable=False),
        sa.Column("snapshot", json_type, nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "change_type IN ('ai_generated', 'ai_regenerated_section', 'user_saved', 'approved', 'reverted')",
            name="publishing_revisions_change_type_valid",
        ),
        sa.CheckConstraint("revision_number >= 1", name="publishing_revisions_number_positive"),
        sa.ForeignKeyConstraint(
            ["publishing_package_id"], ["publishing_packages.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_publishing_revisions_package_revision",
        "publishing_revisions",
        ["publishing_package_id", "revision_number"],
        unique=False,
    )
    op.create_index(
        "ix_publishing_revisions_workspace_id",
        "publishing_revisions",
        ["workspace_id"],
        unique=False,
    )

    op.add_column(
        "llm_usage_records",
        sa.Column("publishing_package_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_llm_usage_records_publishing_package_id",
        "llm_usage_records",
        "publishing_packages",
        ["publishing_package_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_llm_usage_records_publishing_package_id",
        "llm_usage_records",
        ["publishing_package_id"],
        unique=False,
    )
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair', 'publishing_full', 'publishing_section', 'publishing_repair')",
    )


def downgrade() -> None:
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair')",
    )
    op.drop_index("ix_llm_usage_records_publishing_package_id", table_name="llm_usage_records")
    op.drop_constraint(
        "fk_llm_usage_records_publishing_package_id",
        "llm_usage_records",
        type_="foreignkey",
    )
    op.drop_column("llm_usage_records", "publishing_package_id")

    op.drop_index("ix_publishing_revisions_workspace_id", table_name="publishing_revisions")
    op.drop_index("ix_publishing_revisions_package_revision", table_name="publishing_revisions")
    op.drop_table("publishing_revisions")

    op.drop_index("ix_publishing_packages_approval_status", table_name="publishing_packages")
    op.drop_index("ix_publishing_packages_clip_id", table_name="publishing_packages")
    op.drop_index("ix_publishing_packages_video_id", table_name="publishing_packages")
    op.drop_index("ix_publishing_packages_project_id", table_name="publishing_packages")
    op.drop_index("ix_publishing_packages_workspace_id", table_name="publishing_packages")
    op.drop_table("publishing_packages")
