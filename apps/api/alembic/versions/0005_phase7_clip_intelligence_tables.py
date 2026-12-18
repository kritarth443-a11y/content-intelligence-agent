"""Phase 7 short-form clip intelligence tables and LLM telemetry extension.

Revision ID: 0005_phase7_clip_intelligence_tables
Revises: 0004_phase6_content_intelligence_tables
Create Date: 2026-12-18 12:00:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase7_clip_intelligence_tables"
down_revision: Union[str, Sequence[str], None] = "0004_phase6_content_intelligence_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.create_table(
        "clip_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("transcript_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analysis_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("source_mode", sa.String(length=48), nullable=False),
        sa.Column("target_min_duration_ms", sa.Integer(), nullable=False),
        sa.Column("target_max_duration_ms", sa.Integer(), nullable=False),
        sa.Column("max_candidates", sa.Integer(), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("suppressed_count", sa.Integer(), nullable=False),
        sa.Column("rubric_weights_json", json_type, nullable=False),
        sa.Column("warnings_json", json_type, nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'completed', 'failed', 'cancelled', 'retrying')",
            name="clip_runs_status_valid",
        ),
        sa.CheckConstraint(
            "source_mode IN ('analysis_plus_transcript', 'transcript_fallback')",
            name="clip_runs_source_mode_valid",
        ),
        sa.CheckConstraint(
            "target_min_duration_ms > 0 AND target_max_duration_ms >= target_min_duration_ms",
            name="clip_runs_target_duration_valid",
        ),
        sa.CheckConstraint(
            "max_candidates >= 1 AND max_candidates <= 50",
            name="clip_runs_max_candidates_range",
        ),
        sa.CheckConstraint("candidate_count >= 0", name="clip_runs_candidate_count_non_negative"),
        sa.CheckConstraint("suppressed_count >= 0", name="clip_runs_suppressed_count_non_negative"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transcript_id"], ["transcripts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["content_analyses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_clip_runs_workspace_id", "clip_runs", ["workspace_id"], unique=False)
    op.create_index("ix_clip_runs_project_id", "clip_runs", ["project_id"], unique=False)
    op.create_index("ix_clip_runs_video_id", "clip_runs", ["video_id"], unique=False)
    op.create_index("ix_clip_runs_status", "clip_runs", ["status"], unique=False)

    op.create_table(
        "clip_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("clip_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rank_order", sa.Integer(), nullable=False),
        sa.Column("candidate_index", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("original_start_ms", sa.Integer(), nullable=False),
        sa.Column("original_end_ms", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("title_hint", sa.String(length=200), nullable=False),
        sa.Column("opening_hook_excerpt", sa.Text(), nullable=False),
        sa.Column("transcript_excerpt", sa.Text(), nullable=False),
        sa.Column("segment_ids", json_type, nullable=False),
        sa.Column("structure_markers", json_type, nullable=False),
        sa.Column("scores_json", json_type, nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False),
        sa.Column("strengths", json_type, nullable=False),
        sa.Column("weaknesses", json_type, nullable=False),
        sa.Column("boundary_warnings", json_type, nullable=False),
        sa.Column("overlap_warnings", json_type, nullable=False),
        sa.Column("is_suppressed", sa.Boolean(), nullable=False),
        sa.Column("suppressed_by_candidate_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("suppression_reason", sa.String(length=255), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("boundary_adjusted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('analysis_moment', 'topic_segment', 'transcript_fallback')",
            name="clip_candidates_source_type_valid",
        ),
        sa.CheckConstraint("start_ms >= 0 AND end_ms > start_ms", name="clip_candidates_bounds_valid"),
        sa.CheckConstraint(
            "original_start_ms >= 0 AND original_end_ms > original_start_ms",
            name="clip_candidates_original_bounds_valid",
        ),
        sa.CheckConstraint("duration_ms > 0", name="clip_candidates_duration_positive"),
        sa.CheckConstraint(
            "overall_score >= 0.0 AND overall_score <= 100.0",
            name="clip_candidates_score_range",
        ),
        sa.CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="clip_candidates_review_status_valid",
        ),
        sa.ForeignKeyConstraint(["clip_run_id"], ["clip_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["suppressed_by_candidate_id"], ["clip_candidates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_clip_candidates_clip_run_id_rank_order",
        "clip_candidates",
        ["clip_run_id", "rank_order"],
        unique=False,
    )
    op.create_index(
        "ix_clip_candidates_video_id_overall_score",
        "clip_candidates",
        ["video_id", "overall_score"],
        unique=False,
    )
    op.create_index(
        "ix_clip_candidates_review_status",
        "clip_candidates",
        ["review_status"],
        unique=False,
    )

    op.add_column(
        "llm_usage_records",
        sa.Column("clip_run_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_llm_usage_records_clip_run_id",
        "llm_usage_records",
        "clip_runs",
        ["clip_run_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_llm_usage_records_clip_run_id",
        "llm_usage_records",
        ["clip_run_id"],
        unique=False,
    )
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass', 'clip_scoring', 'clip_repair')",
    )


def downgrade() -> None:
    op.drop_constraint("llm_usage_stage_valid", "llm_usage_records", type_="check")
    op.create_check_constraint(
        "llm_usage_stage_valid",
        "llm_usage_records",
        "stage IN ('map', 'reduce', 'repair', 'single_pass')",
    )
    op.drop_index("ix_llm_usage_records_clip_run_id", table_name="llm_usage_records")
    op.drop_constraint("fk_llm_usage_records_clip_run_id", "llm_usage_records", type_="foreignkey")
    op.drop_column("llm_usage_records", "clip_run_id")

    op.drop_index("ix_clip_candidates_review_status", table_name="clip_candidates")
    op.drop_index("ix_clip_candidates_video_id_overall_score", table_name="clip_candidates")
    op.drop_index("ix_clip_candidates_clip_run_id_rank_order", table_name="clip_candidates")
    op.drop_table("clip_candidates")

    op.drop_index("ix_clip_runs_status", table_name="clip_runs")
    op.drop_index("ix_clip_runs_video_id", table_name="clip_runs")
    op.drop_index("ix_clip_runs_project_id", table_name="clip_runs")
    op.drop_index("ix_clip_runs_workspace_id", table_name="clip_runs")
    op.drop_table("clip_runs")
