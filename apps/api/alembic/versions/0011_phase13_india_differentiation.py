"""Phase 13 India-first differentiation columns for projects, transcripts, subtitles, uploads, and INR cost display.

Revision ID: 0011_phase13_india_differentiation
Revises: 0010_phase12_cost_dlq_feedback_and_perf_indexes
Create Date: 2026-12-24 00:30:00.000000+00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_phase13_india_differentiation"
down_revision: Union[str, Sequence[str], None] = "0010_phase12_cost_dlq_feedback_and_perf_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    op.add_column(
        "projects",
        sa.Column("creator_mode", sa.String(length=32), server_default="general", nullable=False),
    )
    op.create_check_constraint(
        "projects_creator_mode_valid",
        "projects",
        "creator_mode IN ('general', 'education', 'podcast', 'local_business')",
    )
    op.create_index("ix_projects_creator_mode", "projects", ["creator_mode"])

    op.add_column(
        "transcripts",
        sa.Column("language_mode", sa.String(length=32), server_default="auto", nullable=False),
    )
    op.add_column(
        "transcripts",
        sa.Column("script_style", sa.String(length=24), server_default="native", nullable=False),
    )
    op.create_check_constraint(
        "transcripts_language_mode_valid",
        "transcripts",
        "language_mode IN ('auto', 'english', 'hindi', 'hinglish', 'tamil', 'telugu', 'bengali', 'marathi', 'kannada', 'malayalam', 'gujarati')",
    )
    op.create_check_constraint(
        "transcripts_script_style_valid",
        "transcripts",
        "script_style IN ('native', 'romanized', 'bilingual')",
    )

    op.add_column(
        "subtitle_tracks",
        sa.Column("script_style", sa.String(length=24), server_default="native", nullable=False),
    )
    op.add_column(
        "subtitle_tracks",
        sa.Column("romanized_cues", json_type, nullable=True),
    )
    op.create_check_constraint(
        "subtitle_tracks_script_style_valid",
        "subtitle_tracks",
        "script_style IN ('native', 'romanized', 'bilingual')",
    )

    op.add_column(
        "videos",
        sa.Column("upload_mode", sa.String(length=32), server_default="api_stream", nullable=False),
    )
    op.add_column(
        "videos",
        sa.Column("upload_part_etags", json_type, nullable=True),
    )
    op.create_check_constraint(
        "videos_upload_mode_valid",
        "videos",
        "upload_mode IN ('api_stream', 'direct_r2_presigned')",
    )

    op.add_column(
        "workspace_cost_policies",
        sa.Column("display_currency", sa.String(length=8), server_default="INR", nullable=False),
    )
    op.add_column(
        "workspace_cost_policies",
        sa.Column(
            "fx_rate_inr_per_usd",
            sa.Numeric(10, 4),
            server_default="84.0000",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "workspace_cost_policies_display_currency_valid",
        "workspace_cost_policies",
        "display_currency IN ('USD', 'INR')",
    )
    op.create_check_constraint(
        "workspace_cost_policies_fx_rate_positive",
        "workspace_cost_policies",
        "fx_rate_inr_per_usd > 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "workspace_cost_policies_fx_rate_positive", "workspace_cost_policies", type_="check"
    )
    op.drop_constraint(
        "workspace_cost_policies_display_currency_valid", "workspace_cost_policies", type_="check"
    )
    op.drop_column("workspace_cost_policies", "fx_rate_inr_per_usd")
    op.drop_column("workspace_cost_policies", "display_currency")

    op.drop_constraint("videos_upload_mode_valid", "videos", type_="check")
    op.drop_column("videos", "upload_part_etags")
    op.drop_column("videos", "upload_mode")

    op.drop_constraint("subtitle_tracks_script_style_valid", "subtitle_tracks", type_="check")
    op.drop_column("subtitle_tracks", "romanized_cues")
    op.drop_column("subtitle_tracks", "script_style")

    op.drop_constraint("transcripts_script_style_valid", "transcripts", type_="check")
    op.drop_constraint("transcripts_language_mode_valid", "transcripts", type_="check")
    op.drop_column("transcripts", "script_style")
    op.drop_column("transcripts", "language_mode")

    op.drop_index("ix_projects_creator_mode", table_name="projects")
    op.drop_constraint("projects_creator_mode_valid", "projects", type_="check")
    op.drop_column("projects", "creator_mode")
