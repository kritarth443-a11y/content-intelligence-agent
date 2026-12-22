"""Phase 12 cost ledger, workspace cost policy, dead-letter jobs, feedback submissions, and hot-path indexes.

Revision ID: 0010_phase12_cost_dlq_feedback_and_perf_indexes
Revises: 0009_phase11_5_style_coach_tables
Create Date: 2026-12-22 16:30:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_phase12_cost_dlq_feedback_and_perf_indexes"
down_revision: Union[str, Sequence[str], None] = "0009_phase11_5_style_coach_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.create_table(
        "cost_ledger_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("operation", sa.String(length=96), nullable=False),
        sa.Column("units", sa.Numeric(18, 6), server_default="0.000000", nullable=False),
        sa.Column("unit_kind", sa.String(length=24), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6), server_default="0.000000", nullable=False),
        sa.Column("billing_period", sa.String(length=7), nullable=False),
        sa.Column("metadata_json", json_type, server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["processing_jobs.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "category IN ('llm_analysis', 'llm_clips', 'llm_publishing', 'llm_style_coach', 'transcription', 'compute_media', 'video_export', 'storage')",
            name="cost_ledger_events_category_valid",
        ),
        sa.CheckConstraint("units >= 0", name="cost_ledger_events_units_non_neg"),
        sa.CheckConstraint("estimated_cost_usd >= 0", name="cost_ledger_events_cost_non_neg"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_cost_ledger_events_ws_period_cat",
        "cost_ledger_events",
        ["workspace_id", "billing_period", "category"],
    )
    op.create_index(
        "ix_cost_ledger_events_ws_created",
        "cost_ledger_events",
        ["workspace_id", "created_at"],
    )
    op.create_index("ix_cost_ledger_events_job_id", "cost_ledger_events", ["job_id"])

    op.create_table(
        "workspace_cost_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("monthly_soft_cap_usd", sa.Numeric(10, 2), nullable=True),
        sa.Column("monthly_hard_cap_usd", sa.Numeric(10, 2), nullable=True),
        sa.Column("daily_hard_cap_usd", sa.Numeric(10, 2), nullable=True),
        sa.Column("per_job_max_cost_usd", sa.Numeric(10, 4), nullable=True),
        sa.Column("max_concurrent_jobs", sa.Integer(), nullable=True),
        sa.Column("enforce_hard_caps", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("alert_threshold_pct", sa.Integer(), server_default="80", nullable=False),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("workspace_id", name="uq_workspace_cost_policies_workspace_id"),
        sa.CheckConstraint(
            "alert_threshold_pct >= 1 AND alert_threshold_pct <= 100",
            name="workspace_cost_policies_alert_pct_range",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "dead_letter_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("processing_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("arq_job_id", sa.String(length=128), nullable=True),
        sa.Column("task_name", sa.String(length=120), nullable=False),
        sa.Column("payload_sanitized", json_type, server_default="{}", nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=False),
        sa.Column("error_message", sa.String(length=500), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="1", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending_review", nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("first_failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replayed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replayed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["processing_job_id"], ["processing_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["replayed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('pending_review', 'replayed', 'discarded')",
            name="dead_letter_jobs_status_valid",
        ),
        sa.CheckConstraint("attempts >= 1", name="dead_letter_jobs_attempts_pos"),
        sa.CheckConstraint("max_attempts >= 1", name="dead_letter_jobs_max_attempts_pos"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dead_letter_jobs_status_failed", "dead_letter_jobs", ["status", "last_failed_at"])
    op.create_index("ix_dead_letter_jobs_ws_status", "dead_letter_jobs", ["workspace_id", "status"])

    op.create_table(
        "feedback_submissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=24), server_default="medium", nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("page_route", sa.String(length=256), nullable=True),
        sa.Column("browser_info", sa.String(length=256), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="open", nullable=False),
        sa.Column("triage_note", sa.Text(), nullable=True),
        sa.Column("triaged_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["triaged_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "category IN ('bug', 'feature_request', 'quality_issue', 'billing_question', 'other')",
            name="feedback_submissions_category_valid",
        ),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="feedback_submissions_severity_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'triaged', 'resolved', 'wont_fix')",
            name="feedback_submissions_status_valid",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_feedback_submissions_ws_created", "feedback_submissions", ["workspace_id", "created_at"])
    op.create_index(
        "ix_feedback_submissions_status_sev_created",
        "feedback_submissions",
        ["status", "severity", "created_at"],
    )

    # Verified Phase 12 composite hot-path performance indexes across existing tables
    op.create_index("ix_projects_workspace_created", "projects", ["workspace_id", "created_at"])
    op.create_index("ix_videos_project_status_created", "videos", ["project_id", "status", "created_at"])
    op.create_index(
        "ix_processing_jobs_project_status_created",
        "processing_jobs",
        ["project_id", "status", "created_at"],
    )
    op.create_index(
        "ix_processing_jobs_video_type_created",
        "processing_jobs",
        ["video_id", "job_type", "created_at"],
    )
    op.create_index(
        "ix_export_jobs_workspace_status_created",
        "export_jobs",
        ["workspace_id", "status", "created_at"],
    )
    op.create_index(
        "ix_auth_sessions_user_revoked_expires",
        "auth_sessions",
        ["user_id", "revoked_at", "expires_at"],
    )
    op.create_index(
        "ix_clip_candidates_run_suppressed_rank",
        "clip_candidates",
        ["clip_run_id", "is_suppressed", "rank_order"],
    )
    op.create_index(
        "ix_llm_usage_records_workspace_created",
        "llm_usage_records",
        ["workspace_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_llm_usage_records_workspace_created", table_name="llm_usage_records")
    op.drop_index("ix_clip_candidates_run_suppressed_rank", table_name="clip_candidates")
    op.drop_index("ix_auth_sessions_user_revoked_expires", table_name="auth_sessions")
    op.drop_index("ix_export_jobs_workspace_status_created", table_name="export_jobs")
    op.drop_index("ix_processing_jobs_video_type_created", table_name="processing_jobs")
    op.drop_index("ix_processing_jobs_project_status_created", table_name="processing_jobs")
    op.drop_index("ix_videos_project_status_created", table_name="videos")
    op.drop_index("ix_projects_workspace_created", table_name="projects")

    op.drop_index("ix_feedback_submissions_status_sev_created", table_name="feedback_submissions")
    op.drop_index("ix_feedback_submissions_ws_created", table_name="feedback_submissions")
    op.drop_table("feedback_submissions")

    op.drop_index("ix_dead_letter_jobs_ws_status", table_name="dead_letter_jobs")
    op.drop_index("ix_dead_letter_jobs_status_failed", table_name="dead_letter_jobs")
    op.drop_table("dead_letter_jobs")

    op.drop_table("workspace_cost_policies")

    op.drop_index("ix_cost_ledger_events_job_id", table_name="cost_ledger_events")
    op.drop_index("ix_cost_ledger_events_ws_created", table_name="cost_ledger_events")
    op.drop_index("ix_cost_ledger_events_ws_period_cat", table_name="cost_ledger_events")
    op.drop_table("cost_ledger_events")
