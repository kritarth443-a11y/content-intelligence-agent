"""Create Phase 6 content intelligence and LLM usage telemetry tables.

Revision ID: 0004_phase6_content_intelligence_tables
Revises: 0003_phase5_transcription_tables
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase6_content_intelligence_tables"
down_revision: Union[str, Sequence[str], None] = "0003_phase5_transcription_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.alter_column(
        "alembic_version",
        "version_num",
        existing_type=sa.String(length=32),
        type_=sa.String(length=128),
        existing_nullable=False,
    )
    op.create_table(
        "content_analyses",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transcript_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("input_transcript_hash", sa.String(length=64), nullable=True),
        sa.Column("overall_summary", sa.Text(), nullable=False),
        sa.Column("topics", _json_type(), nullable=False),
        sa.Column("key_moments", _json_type(), nullable=False),
        sa.Column("repeated_sections", _json_type(), nullable=False),
        sa.Column("unnecessary_sections", _json_type(), nullable=False),
        sa.Column("important_timestamps", _json_type(), nullable=False),
        sa.Column("uncertainty_notes", _json_type(), nullable=False),
        sa.Column("validation_warnings", _json_type(), nullable=False),
        sa.Column("human_review_state", _json_type(), nullable=False),
        sa.Column("overall_confidence", sa.Float(), nullable=True),
        sa.Column("is_complete", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="content_analyses_status_valid",
        ),
        sa.CheckConstraint(
            "overall_confidence IS NULL OR (overall_confidence >= 0.0 AND overall_confidence <= 1.0)",
            name="content_analyses_confidence_range",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transcript_id"], ["transcripts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_content_analyses_workspace_id", "content_analyses", ["workspace_id"], unique=False)
    op.create_index("ix_content_analyses_project_id", "content_analyses", ["project_id"], unique=False)
    op.create_index("ix_content_analyses_video_id", "content_analyses", ["video_id"], unique=False)
    op.create_index("ix_content_analyses_transcript_id", "content_analyses", ["transcript_id"], unique=False)
    op.create_index("ix_content_analyses_status", "content_analyses", ["status"], unique=False)

    op.create_table(
        "llm_usage_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(precision=12, scale=8), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "stage IN ('map', 'reduce', 'repair', 'single_pass')",
            name="llm_usage_stage_valid",
        ),
        sa.CheckConstraint("input_tokens >= 0", name="llm_usage_input_tokens_non_negative"),
        sa.CheckConstraint("output_tokens >= 0", name="llm_usage_output_tokens_non_negative"),
        sa.CheckConstraint("estimated_cost_usd >= 0", name="llm_usage_cost_non_negative"),
        sa.CheckConstraint("latency_ms >= 0", name="llm_usage_latency_non_negative"),
        sa.CheckConstraint("status IN ('succeeded', 'failed')", name="llm_usage_status_valid"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["content_analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["processing_jobs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_llm_usage_records_workspace_id", "llm_usage_records", ["workspace_id"], unique=False)
    op.create_index("ix_llm_usage_records_analysis_id", "llm_usage_records", ["analysis_id"], unique=False)
    op.create_index("ix_llm_usage_records_job_id", "llm_usage_records", ["job_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_llm_usage_records_job_id", table_name="llm_usage_records")
    op.drop_index("ix_llm_usage_records_analysis_id", table_name="llm_usage_records")
    op.drop_index("ix_llm_usage_records_workspace_id", table_name="llm_usage_records")
    op.drop_table("llm_usage_records")
    op.drop_index("ix_content_analyses_status", table_name="content_analyses")
    op.drop_index("ix_content_analyses_transcript_id", table_name="content_analyses")
    op.drop_index("ix_content_analyses_video_id", table_name="content_analyses")
    op.drop_index("ix_content_analyses_project_id", table_name="content_analyses")
    op.drop_index("ix_content_analyses_workspace_id", table_name="content_analyses")
    op.drop_table("content_analyses")
