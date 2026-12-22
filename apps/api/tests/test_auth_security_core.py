from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import hmac
import importlib.util
import json
from pathlib import Path
import sys
import time
import unittest
import uuid

from sqlalchemy.orm import configure_mappers

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.domain.ingestion import PlanCode, WorkspaceRole  # noqa: E402
from app.infrastructure.db import models  # noqa: F401, E402
from app.security.passwords import (  # noqa: E402
    PasswordPolicyError,
    dummy_verify_password,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.security.rbac import (  # noqa: E402
    Permission,
    can_modify_member,
    ensure_not_last_owner,
    has_permission,
    sanitize_next_redirect,
)
from app.security.tenant_storage import (  # noqa: E402
    TenantStorageError,
    assert_storage_key_belongs_to_workspace,
    workspace_storage_prefix,
)
from app.security.tokens import (  # noqa: E402
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    build_csrf_cookie_kwargs,
    build_session_cookie_kwargs,
    generate_opaque_token,
    hash_token,
    mask_ip_prefix,
    verify_csrf_double_submit,
    verify_request_origin,
)
from app.services.billing import (  # noqa: E402
    BillingProviderNotConfiguredError,
    NoOpBillingProvider,
    WebhookSignatureError,
    verify_hmac_sha256_webhook_signature,
)
from app.services.email import (  # noqa: E402
    ConsoleRedactedEmailProvider,
    InMemoryEmailProvider,
    build_password_reset_message,
    build_workspace_invitation_message,
)
from app.services.quotas import (  # noqa: E402
    QuotaExceededError,
    evaluate_decimal_quota,
    evaluate_integer_quota,
)

_HAS_ALEMBIC = importlib.util.find_spec("alembic") is not None


def test_registration_flushes_parent_entities_before_audit_insert() -> None:
    source = (API_ROOT / "app" / "services" / "auth_service.py").read_text(encoding="utf-8")
    register_source = source[source.index("async def register("):]
    assert "await self._session.flush()" in register_source


class Phase10SecurityCoreTests(unittest.IsolatedAsyncioTestCase):
    def test_orm_mappers_configure_cleanly_and_migration_0008_chains_from_0007(self) -> None:
        # Fails immediately if any User/Workspace/WorkspaceMember multi-FK relationship is ambiguous.
        configure_mappers()
        mig_path = (
            API_ROOT
            / "alembic"
            / "versions"
            / "0008_phase10_auth_workspace_quota_tables.py"
        )
        src = mig_path.read_text(encoding="utf-8")
        self.assertIn('down_revision: Union[str, Sequence[str], None] = "0007_phase9_video_editing_export_tables"', src)
        self.assertIn("def upgrade()", src)
        self.assertIn("def downgrade()", src)
        self.assertIn("auth_sessions", src)
        self.assertIn("plan_definitions", src)
        self.assertIn("security_audit_logs", src)

    def test_scrypt_password_hashing_policy_and_timing_dummy(self) -> None:
        validate_password_strength("Creator#2026!", email="alice@example.com")
        with self.assertRaises(PasswordPolicyError):
            validate_password_strength("short1!", email="alice@example.com")
        with self.assertRaises(PasswordPolicyError):
            validate_password_strength("alice12345!", email="alice@example.com")
        with self.assertRaises(PasswordPolicyError):
            validate_password_strength("NoDigitsOrSymbolsOnly", email="alice@example.com")
        with self.assertRaises(PasswordPolicyError):
            validate_password_strength("A" * 129, email="alice@example.com")

        h1 = hash_password("Creator#2026!")
        h2 = hash_password("Creator#2026!")
        self.assertTrue(h1.startswith("$scrypt$n=16384,r=8,p=1$"))
        self.assertNotEqual(h1, h2)  # unique CSPRNG salt
        self.assertTrue(verify_password("Creator#2026!", h1))
        self.assertFalse(verify_password("Wrong#2026!", h1))
        self.assertFalse(verify_password("Creator#2026!", None))
        self.assertFalse(dummy_verify_password("Creator#2026!"))

    def test_opaque_tokens_cookie_flags_and_csrf_verification(self) -> None:
        raw = generate_opaque_token()
        csrf = generate_opaque_token()
        self.assertGreaterEqual(len(raw), 32)
        digest = hash_token(raw)
        self.assertNotEqual(raw, digest)
        self.assertEqual(len(digest), 64)

        prod_cookie = build_session_cookie_kwargs(raw_token=raw, max_age_seconds=3600, secure=True)
        self.assertEqual(prod_cookie["key"], SESSION_COOKIE_NAME)
        self.assertTrue(prod_cookie["httponly"])
        self.assertEqual(prod_cookie["samesite"], "lax")
        self.assertTrue(prod_cookie["secure"])

        csrf_cookie = build_csrf_cookie_kwargs(raw_csrf_token=csrf, max_age_seconds=3600, secure=True)
        self.assertEqual(csrf_cookie["key"], CSRF_COOKIE_NAME)
        self.assertFalse(csrf_cookie["httponly"])

        session_csrf_hash = hash_token(csrf)
        self.assertTrue(
            verify_csrf_double_submit(
                cookie_csrf=csrf, header_csrf=csrf, session_csrf_hash=session_csrf_hash
            )
        )
        self.assertFalse(
            verify_csrf_double_submit(
                cookie_csrf=csrf, header_csrf="tampered", session_csrf_hash=session_csrf_hash
            )
        )
        self.assertTrue(
            verify_request_origin(
                origin_header="http://localhost:3000",
                referer_header=None,
                allowed_origins=["http://localhost:3000"],
            )
        )
        self.assertFalse(
            verify_request_origin(
                origin_header="https://evil.example",
                referer_header=None,
                allowed_origins=["http://localhost:3000"],
            )
        )
        self.assertEqual(mask_ip_prefix("203.0.113.42"), "203.0.113.0/24")

    def test_rbac_fail_closed_last_owner_and_open_redirect_guards(self) -> None:
        self.assertFalse(has_permission("unknown_role", Permission.PROJECT_READ))
        self.assertFalse(has_permission(None, Permission.PROJECT_READ))
        self.assertTrue(has_permission(WorkspaceRole.VIEWER.value, Permission.PROJECT_READ))
        self.assertFalse(has_permission(WorkspaceRole.VIEWER.value, Permission.PROJECT_WRITE))
        self.assertTrue(has_permission(WorkspaceRole.EDITOR.value, Permission.CLIP_REVIEW))
        self.assertFalse(has_permission(WorkspaceRole.EDITOR.value, Permission.MEMBER_INVITE))
        self.assertTrue(has_permission(WorkspaceRole.ADMIN.value, Permission.MEMBER_INVITE))
        self.assertFalse(has_permission(WorkspaceRole.ADMIN.value, Permission.BILLING_MANAGE))
        self.assertTrue(has_permission(WorkspaceRole.OWNER.value, Permission.BILLING_MANAGE))

        with self.assertRaises(ValueError):
            ensure_not_last_owner(
                target_current_role="owner",
                target_new_role="admin",
                owner_count=1,
            )
        ensure_not_last_owner(
            target_current_role="owner",
            target_new_role="admin",
            owner_count=2,
        )

        ok, _ = can_modify_member(
            actor_role="admin",
            target_current_role="owner",
            target_new_role="viewer",
            is_self=False,
        )
        self.assertFalse(ok)

        self.assertEqual(sanitize_next_redirect("/clips?tab=approved"), "/clips?tab=approved")
        self.assertEqual(sanitize_next_redirect("//evil.com/phish"), "/dashboard")
        self.assertEqual(sanitize_next_redirect("https://evil.com"), "/dashboard")
        self.assertEqual(sanitize_next_redirect("/\\evil.com"), "/dashboard")
        self.assertEqual(sanitize_next_redirect("/dashboard\r\nSet-Cookie: x=1"), "/dashboard")

    def test_tenant_storage_key_isolation_blocks_foreign_and_traversal_keys(self) -> None:
        ws_a = uuid.uuid4()
        ws_b = uuid.uuid4()
        prefix = workspace_storage_prefix(ws_a)
        key = f"{prefix}videos/proj/vid/source.mp4"
        self.assertEqual(assert_storage_key_belongs_to_workspace(key, ws_a), key)

        with self.assertRaises(TenantStorageError):
            assert_storage_key_belongs_to_workspace(f"workspaces/{ws_b}/videos/v.mp4", ws_a)
        with self.assertRaises(TenantStorageError):
            assert_storage_key_belongs_to_workspace(f"{prefix}../other/secret.mp4", ws_a)
        with self.assertRaises(TenantStorageError):
            assert_storage_key_belongs_to_workspace("C:\\evil.mp4", ws_a)
        with self.assertRaises(TenantStorageError):
            assert_storage_key_belongs_to_workspace("file:///etc/passwd", ws_a)

    async def test_email_escaping_and_console_redaction(self) -> None:
        msg = build_password_reset_message(
            to_email="alice@example.com",
            recipient_name='<script>alert(1)</script>',
            reset_url="https://app.example/reset-password?token=SECRET_RESET_TOKEN_123",
        )
        self.assertNotIn("<script>", msg.html_body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", msg.html_body)

        invite_msg = build_workspace_invitation_message(
            to_email="bob@example.com",
            workspace_name='Studio <One>\r\nBcc: evil@attacker.com',
            inviter_name="Alice",
            role="editor",
            accept_url="https://app.example/accept-invite?token=SECRET_INVITE_123",
        )
        self.assertNotIn("\n", invite_msg.subject)
        self.assertNotIn("\r", invite_msg.subject)

        mem = InMemoryEmailProvider()
        await mem.send(msg)
        self.assertEqual(len(mem.sent), 1)

        redacted = ConsoleRedactedEmailProvider(debug_local_outbox=False, env="production")
        with self.assertLogs("app.services.email", level="INFO") as logs:
            await redacted.send(msg)
        joined = "\n".join(logs.output)
        self.assertNotIn("SECRET_RESET_TOKEN_123", joined)
        self.assertNotIn("alice@example.com", joined)

    def test_quota_boundaries_and_billing_webhook_security(self) -> None:
        self.assertEqual(
            evaluate_integer_quota(
                metric="monthly_videos",
                used=9,
                delta=1,
                limit=10,
                plan_code=PlanCode.FREE.value,
                period_key="2026-12",
            ),
            10,
        )
        with self.assertRaises(QuotaExceededError) as q_err:
            evaluate_integer_quota(
                metric="monthly_videos",
                used=10,
                delta=1,
                limit=10,
                plan_code=PlanCode.FREE.value,
                period_key="2026-12",
            )
        self.assertEqual(q_err.exception.details["metric"], "monthly_videos")

        with self.assertRaises(QuotaExceededError):
            evaluate_decimal_quota(
                metric="monthly_llm_cost_usd",
                used=Decimal("1.990000"),
                delta=Decimal("0.020000"),
                limit=Decimal("2.000000"),
                plan_code=PlanCode.FREE.value,
                period_key="2026-12",
            )

        secret = "whsec_test_secret_12345"
        body = json.dumps({"id": "evt_1", "type": "invoice.paid"}).encode("utf-8")
        ts = 1766400000
        digest = hmac.new(
            secret.encode("utf-8"),
            f"{ts}.".encode("utf-8") + body,
            hashlib.sha256,
        ).hexdigest()
        header = f"t={ts},v1={digest}"

        verify_hmac_sha256_webhook_signature(
            payload_bytes=body,
            signature_header=header,
            secret=secret,
            tolerance_seconds=300,
            now_epoch=ts + 10,
        )
        with self.assertRaises(WebhookSignatureError):
            verify_hmac_sha256_webhook_signature(
                payload_bytes=body + b"tamper",
                signature_header=header,
                secret=secret,
                tolerance_seconds=300,
                now_epoch=ts + 10,
            )
        with self.assertRaises(WebhookSignatureError):
            verify_hmac_sha256_webhook_signature(
                payload_bytes=body,
                signature_header=header,
                secret=secret,
                tolerance_seconds=300,
                now_epoch=ts + 600,
            )

    async def test_noop_billing_provider_fails_honestly(self) -> None:
        provider = NoOpBillingProvider()
        self.assertFalse(provider.is_configured)
        with self.assertRaises(BillingProviderNotConfiguredError) as err:
            await provider.create_checkout_session(
                workspace_id=uuid.uuid4(),
                plan_code="pro",
                success_url="https://app.example/ok",
                cancel_url="https://app.example/cancel",
            )
        self.assertEqual(err.exception.code, "BILLING_PROVIDER_NOT_CONFIGURED")
        self.assertEqual(err.exception.status_code, 501)
