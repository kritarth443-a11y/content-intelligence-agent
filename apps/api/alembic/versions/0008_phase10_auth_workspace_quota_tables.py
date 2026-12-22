"""Phase 10 SaaS authentication, multi-tenant RBAC, quotas, billing seam, and security audit logs.

Revision ID: 0008_phase10_auth_workspace_quota_tables
Revises: 0007_phase9_video_editing_export_tables
Create Date: 2026-12-22 12:00:00.000000+00:00
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence, Union
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_phase10_auth_workspace_quota_tables"
down_revision: Union[str, Sequence[str], None] = "0007_phase9_video_editing_export_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    json_type = _json_type()

    # 1. Extend existing users table (backward-compatible nullable/defaulted columns)
    op.add_column("users", sa.Column("full_name", sa.String(length=120), server_default="", nullable=False))
    op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("avatar_url", sa.String(length=512), nullable=True))
    op.add_column("users", sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False))
    op.add_column("users", sa.Column("is_email_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("failed_login_attempts", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("is_dev_placeholder", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.create_check_constraint("users_failed_logins_non_negative", "users", "failed_login_attempts >= 0")
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"], unique=False)

    # Sync existing dev users' full_name from display_name and flag placeholder email safely
    op.execute(sa.text("UPDATE users SET full_name = display_name WHERE full_name = ''"))
    op.execute(sa.text("UPDATE users SET is_dev_placeholder = true WHERE email = 'dev@local.workspace'"))

    # 2. Extend existing workspaces table cleanly
    op.add_column("workspaces", sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("workspaces", sa.Column("plan_code", sa.String(length=32), server_default="free", nullable=False))
    op.add_column("workspaces", sa.Column("storage_prefix", sa.String(length=128), server_default="", nullable=False))
    op.add_column("workspaces", sa.Column("is_personal", sa.Boolean(), server_default=sa.text("true"), nullable=False))
    op.add_column("workspaces", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(
        sa.text(
            "UPDATE workspaces SET owner_user_id = owner_id, "
            "storage_prefix = 'workspaces/' || CAST(id AS TEXT) || '/' "
            "WHERE owner_user_id IS NULL OR storage_prefix = ''"
        )
    )
    op.alter_column("workspaces", "owner_user_id", nullable=False)
    op.create_foreign_key(
        "fk_workspaces_owner_user_id",
        "workspaces",
        "users",
        ["owner_user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "workspaces_plan_code_valid",
        "workspaces",
        "plan_code IN ('free', 'pro', 'team')",
    )
    op.create_index("ix_workspaces_owner_user_id", "workspaces", ["owner_user_id"], unique=False)
    op.create_index("ix_workspaces_slug", "workspaces", ["slug"], unique=False)
    op.create_index("ix_workspaces_deleted_at", "workspaces", ["deleted_at"], unique=False)

    # 3. Create auth_sessions
    op.create_table(
        "auth_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("active_workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_agent", sa.String(length=256), nullable=False),
        sa.Column("ip_prefix", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["active_workspace_id"], ["workspaces.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"], unique=False)
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"], unique=False)
    op.create_index("ix_auth_sessions_revoked_at", "auth_sessions", ["revoked_at"], unique=False)

    # 4. Create auth_tokens
    op.create_table(
        "auth_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_type", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("target_email", sa.String(length=320), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "token_type IN ('email_verification', 'password_reset')",
            name="auth_tokens_type_valid",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_auth_tokens_user_id_type", "auth_tokens", ["user_id", "token_type"], unique=False)
    op.create_index("ix_auth_tokens_expires_at", "auth_tokens", ["expires_at"], unique=False)

    # 5. Create workspace_members
    op.create_table(
        "workspace_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'editor', 'viewer')",
            name="workspace_members_role_valid",
        ),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"], unique=False)
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"], unique=False)

    # 6. Create workspace_invitations
    op.create_table(
        "workspace_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('admin', 'editor', 'viewer')",
            name="workspace_invitations_role_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="workspace_invitations_status_valid",
        ),
        sa.ForeignKeyConstraint(["accepted_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["invited_by_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_workspace_invitations_workspace_id", "workspace_invitations", ["workspace_id"], unique=False)
    op.create_index("ix_workspace_invitations_email", "workspace_invitations", ["email"], unique=False)
    op.create_index("ix_workspace_invitations_status", "workspace_invitations", ["status"], unique=False)

    # 7. Create plan_definitions & seed configurable baseline catalog
    op.create_table(
        "plan_definitions",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=400), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("max_workspaces", sa.Integer(), nullable=False),
        sa.Column("max_members_per_workspace", sa.Integer(), nullable=False),
        sa.Column("max_video_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("max_monthly_videos", sa.Integer(), nullable=False),
        sa.Column("max_storage_bytes", sa.BigInteger(), nullable=False),
        sa.Column("max_monthly_exports", sa.Integer(), nullable=False),
        sa.Column("max_monthly_llm_cost_usd", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("display_price_monthly_cents", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("code IN ('free', 'pro', 'team')", name="plan_definitions_code_valid"),
        sa.CheckConstraint("max_workspaces >= 1", name="plan_definitions_max_workspaces_positive"),
        sa.CheckConstraint("max_members_per_workspace >= 1", name="plan_definitions_max_members_positive"),
        sa.CheckConstraint("max_video_duration_seconds >= 1", name="plan_definitions_max_dur_positive"),
        sa.CheckConstraint("max_monthly_videos >= 0", name="plan_definitions_max_videos_non_neg"),
        sa.CheckConstraint("max_storage_bytes >= 0", name="plan_definitions_max_storage_non_neg"),
        sa.CheckConstraint("max_monthly_exports >= 0", name="plan_definitions_max_exports_non_neg"),
        sa.PrimaryKeyConstraint("code"),
    )

    now = datetime.now(timezone.utc)
    plan_table = sa.table(
        "plan_definitions",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("is_public", sa.Boolean),
        sa.column("max_workspaces", sa.Integer),
        sa.column("max_members_per_workspace", sa.Integer),
        sa.column("max_video_duration_seconds", sa.Integer),
        sa.column("max_monthly_videos", sa.Integer),
        sa.column("max_storage_bytes", sa.BigInteger),
        sa.column("max_monthly_exports", sa.Integer),
        sa.column("max_monthly_llm_cost_usd", sa.Numeric),
        sa.column("display_price_monthly_cents", sa.Integer),
        sa.column("currency", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        plan_table,
        [
            {
                "code": "free",
                "name": "Free Starter (Preview)",
                "description": "Configurable starter limits for individual evaluation (non-binding preview limits).",
                "is_active": True,
                "is_public": True,
                "max_workspaces": 1,
                "max_members_per_workspace": 2,
                "max_video_duration_seconds": 1800,
                "max_monthly_videos": 10,
                "max_storage_bytes": 5 * 1024 * 1024 * 1024,
                "max_monthly_exports": 25,
                "max_monthly_llm_cost_usd": Decimal("2.000000"),
                "display_price_monthly_cents": None,
                "currency": None,
                "created_at": now,
                "updated_at": now,
            },
            {
                "code": "pro",
                "name": "Creator Pro (Preview)",
                "description": "Higher monthly volume & 2-hour video ceiling (pricing pending target market).",
                "is_active": True,
                "is_public": True,
                "max_workspaces": 3,
                "max_members_per_workspace": 5,
                "max_video_duration_seconds": 7200,
                "max_monthly_videos": 100,
                "max_storage_bytes": 100 * 1024 * 1024 * 1024,
                "max_monthly_exports": 400,
                "max_monthly_llm_cost_usd": Decimal("25.000000"),
                "display_price_monthly_cents": None,
                "currency": None,
                "created_at": now,
                "updated_at": now,
            },
            {
                "code": "team",
                "name": "Studio Team (Preview)",
                "description": "Multi-member creator team limits & high storage ceiling (pricing pending launch).",
                "is_active": True,
                "is_public": True,
                "max_workspaces": 10,
                "max_members_per_workspace": 25,
                "max_video_duration_seconds": 14400,
                "max_monthly_videos": 500,
                "max_storage_bytes": 500 * 1024 * 1024 * 1024,
                "max_monthly_exports": 2000,
                "max_monthly_llm_cost_usd": Decimal("100.000000"),
                "display_price_monthly_cents": None,
                "currency": None,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )

    # 8. Create workspace_subscriptions
    op.create_table(
        "workspace_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_code", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("billing_provider", sa.String(length=24), nullable=False),
        sa.Column("external_customer_id", sa.String(length=160), nullable=True),
        sa.Column("external_subscription_id", sa.String(length=160), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('free', 'trialing', 'active', 'past_due', 'canceled', 'incomplete')",
            name="workspace_subscriptions_status_valid",
        ),
        sa.CheckConstraint(
            "billing_provider IN ('none', 'stripe', 'razorpay', 'manual')",
            name="workspace_subscriptions_provider_valid",
        ),
        sa.ForeignKeyConstraint(["plan_code"], ["plan_definitions.code"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id"),
    )
    op.create_index("ix_workspace_subscriptions_external_customer_id", "workspace_subscriptions", ["external_customer_id"], unique=False)
    op.create_index("ix_workspace_subscriptions_external_subscription_id", "workspace_subscriptions", ["external_subscription_id"], unique=False)

    # 9. Create usage_counters
    op.create_table(
        "usage_counters",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_key", sa.String(length=7), nullable=False),
        sa.Column("videos_uploaded", sa.Integer(), nullable=False),
        sa.Column("processing_jobs_started", sa.Integer(), nullable=False),
        sa.Column("exports_rendered", sa.Integer(), nullable=False),
        sa.Column("storage_bytes_used", sa.BigInteger(), nullable=False),
        sa.Column("llm_cost_usd_used", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("videos_uploaded >= 0", name="usage_counters_videos_non_neg"),
        sa.CheckConstraint("processing_jobs_started >= 0", name="usage_counters_jobs_non_neg"),
        sa.CheckConstraint("exports_rendered >= 0", name="usage_counters_exports_non_neg"),
        sa.CheckConstraint("storage_bytes_used >= 0", name="usage_counters_storage_non_neg"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "period_key", name="uq_usage_counters_workspace_period"),
    )
    op.create_index("ix_usage_counters_workspace_period", "usage_counters", ["workspace_id", "period_key"], unique=False)

    # 10. Create billing_webhook_events
    op.create_table(
        "billing_webhook_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("external_event_id", sa.String(length=160), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("payload_sanitized", json_type, nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.CheckConstraint(
            "status IN ('received', 'processed', 'ignored', 'failed')",
            name="billing_webhook_events_status_valid",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "external_event_id", name="uq_billing_webhooks_provider_event"),
    )
    op.create_index("ix_billing_webhook_events_received_at", "billing_webhook_events", ["received_at"], unique=False)

    # 11. Create security_audit_logs
    op.create_table(
        "security_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=128), nullable=False),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column("ip_prefix", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_security_audit_logs_workspace_created", "security_audit_logs", ["workspace_id", "created_at"], unique=False)
    op.create_index("ix_security_audit_logs_actor_user", "security_audit_logs", ["actor_user_id"], unique=False)
    op.create_index("ix_security_audit_logs_action", "security_audit_logs", ["action"], unique=False)

    # 12. Backfill existing pre-Phase-10 workspaces into workspace_members(owner) + workspace_subscriptions(free)
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, owner_id FROM workspaces")).fetchall()
    for ws_id, owner_id in rows:
        conn.execute(
            sa.text(
                """
                INSERT INTO workspace_members (id, workspace_id, user_id, role, invited_by_user_id, joined_at, updated_at)
                VALUES (:mid, :wid, :uid, 'owner', NULL, :ts, :ts)
                ON CONFLICT (workspace_id, user_id) DO NOTHING
                """
            ),
            {"mid": str(uuid.uuid4()), "wid": str(ws_id), "uid": str(owner_id), "ts": now},
        )
        conn.execute(
            sa.text(
                """
                INSERT INTO workspace_subscriptions (
                    id, workspace_id, plan_code, status, billing_provider,
                    external_customer_id, external_subscription_id,
                    current_period_start, current_period_end, cancel_at_period_end, updated_at
                )
                VALUES (:sid, :wid, 'free', 'free', 'none', NULL, NULL, :ts, :ts, false, :ts)
                ON CONFLICT (workspace_id) DO NOTHING
                """
            ),
            {"sid": str(uuid.uuid4()), "wid": str(ws_id), "ts": now},
        )


def downgrade() -> None:
    op.drop_index("ix_security_audit_logs_action", table_name="security_audit_logs")
    op.drop_index("ix_security_audit_logs_actor_user", table_name="security_audit_logs")
    op.drop_index("ix_security_audit_logs_workspace_created", table_name="security_audit_logs")
    op.drop_table("security_audit_logs")

    op.drop_index("ix_billing_webhook_events_received_at", table_name="billing_webhook_events")
    op.drop_table("billing_webhook_events")

    op.drop_index("ix_usage_counters_workspace_period", table_name="usage_counters")
    op.drop_table("usage_counters")

    op.drop_index("ix_workspace_subscriptions_external_subscription_id", table_name="workspace_subscriptions")
    op.drop_index("ix_workspace_subscriptions_external_customer_id", table_name="workspace_subscriptions")
    op.drop_table("workspace_subscriptions")

    op.drop_table("plan_definitions")

    op.drop_index("ix_workspace_invitations_status", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_email", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_workspace_id", table_name="workspace_invitations")
    op.drop_table("workspace_invitations")

    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members")
    op.drop_index("ix_workspace_members_workspace_id", table_name="workspace_members")
    op.drop_table("workspace_members")

    op.drop_index("ix_auth_tokens_expires_at", table_name="auth_tokens")
    op.drop_index("ix_auth_tokens_user_id_type", table_name="auth_tokens")
    op.drop_table("auth_tokens")

    op.drop_index("ix_auth_sessions_revoked_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")

    op.drop_index("ix_workspaces_deleted_at", table_name="workspaces")
    op.drop_index("ix_workspaces_slug", table_name="workspaces")
    op.drop_index("ix_workspaces_owner_user_id", table_name="workspaces")
    op.drop_constraint("workspaces_plan_code_valid", "workspaces", type_="check")
    op.drop_constraint("fk_workspaces_owner_user_id", "workspaces", type_="foreignkey")
    op.drop_column("workspaces", "deleted_at")
    op.drop_column("workspaces", "is_personal")
    op.drop_column("workspaces", "storage_prefix")
    op.drop_column("workspaces", "plan_code")
    op.drop_column("workspaces", "owner_user_id")

    op.drop_index("ix_users_deleted_at", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_constraint("users_failed_logins_non_negative", "users", type_="check")
    op.drop_column("users", "is_dev_placeholder")
    op.drop_column("users", "deleted_at")
    op.drop_column("users", "last_login_at")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_attempts")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "is_email_verified")
    op.drop_column("users", "timezone")
    op.drop_column("users", "avatar_url")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "full_name")
