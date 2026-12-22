from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
import uuid

from pydantic import ValidationError

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.api.v1.auth_schemas import (  # noqa: E402
    AuthMeResponse,
    ChangePasswordRequest,
    DeleteAccountRequest,
    ForgotPasswordRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.core.exceptions import AppError, ConflictError  # noqa: E402
from app.infrastructure.storage.keys import (  # noqa: E402
    generate_brand_asset_storage_key,
    generate_export_srt_storage_key,
    generate_export_video_storage_key,
    generate_staging_storage_key,
    generate_subtitle_storage_key,
    generate_video_storage_key,
)
from app.security.passwords import hash_password  # noqa: E402
from app.security.rate_limit import (  # noqa: E402
    InMemorySlidingWindowRateLimiter,
    RateLimitExceededError,
)
from app.security.tokens import hash_token  # noqa: E402

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


class Phase10RouteAuditAndContractsTests(unittest.IsolatedAsyncioTestCase):
    async def test_job_events_resolve_the_authenticated_workspace(self) -> None:
        from app.domain.tenant import TenantContext
        from app.services.video_service import VideoService

        user_id = uuid.uuid4()
        workspace_id = uuid.uuid4()
        job_id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        event = SimpleNamespace(
            id=uuid.uuid4(),
            job_id=job_id,
            video_id=uuid.uuid4(),
            status="completed",
            stage="completed",
            message="Metadata extraction completed.",
            detail_json={},
            created_at=now,
        )
        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[
                _FakeResult(single=job_id),
                _FakeResult(items=[event]),
            ]
        )
        service = VideoService(
            session,
            storage=None,  # type: ignore[arg-type]
            tenant=TenantContext(user_id=user_id, workspace_id=workspace_id, role="owner"),
        )

        result = await service.list_job_events(job_id)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].job_id, job_id)
        self.assertEqual(session.execute.await_count, 2)

    def test_zero_worker_imports_and_all_phase3_to_9_routers_enforce_rbac(self) -> None:
        app_dir = API_ROOT / "app"
        for py_file in app_dir.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith("apps.worker"),
                            f"Forbidden worker import in {py_file}: {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith("apps.worker"),
                        f"Forbidden worker import in {py_file}: {node.module}",
                    )

        protected_router_files = (
            "projects.py",
            "uploads.py",
            "videos.py",
            "jobs.py",
            "transcripts.py",
            "intelligence.py",
            "clips.py",
            "publishing.py",
            "exports.py",
        )
        routers_dir = app_dir / "api" / "v1"
        for filename in protected_router_files:
            src = (routers_dir / filename).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=filename)
            endpoint_funcs = [
                n
                for n in tree.body
                if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef))
                and any(
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and isinstance(dec.func.value, ast.Name)
                    and dec.func.value.id == "router"
                    for dec in n.decorator_list
                )
            ]
            self.assertGreater(len(endpoint_funcs), 0, f"Expected routes in {filename}")
            for fn in endpoint_funcs:
                fn_src = ast.get_source_segment(src, fn) or ""
                self.assertIn(
                    "require_permission",
                    fn_src,
                    f"Route {filename}:{fn.name} is missing require_permission RBAC guard!",
                )

    def test_storage_key_generators_scope_to_workspace_prefix(self) -> None:
        wid = uuid.uuid4()
        pid = uuid.uuid4()
        vid = uuid.uuid4()
        cid = uuid.uuid4()
        eid = uuid.uuid4()
        aid = uuid.uuid4()
        tid = uuid.uuid4()
        prefix = f"workspaces/{wid}/"

        self.assertTrue(generate_staging_storage_key(pid, vid, ".mp4", workspace_id=wid).startswith(prefix))
        self.assertTrue(generate_video_storage_key(pid, vid, ".mp4", workspace_id=wid).startswith(prefix))
        self.assertTrue(generate_brand_asset_storage_key(wid, aid, ".png").startswith(prefix))
        self.assertTrue(generate_subtitle_storage_key(wid, cid, tid).startswith(prefix))
        self.assertTrue(generate_export_video_storage_key(wid, eid, ".mp4").startswith(prefix))
        self.assertTrue(generate_export_srt_storage_key(wid, eid).startswith(prefix))

    def test_auth_schemas_never_expose_secret_fields_and_validate_avatar_https(self) -> None:
        self.assertNotIn("password_hash", UserProfileResponse.model_fields)
        self.assertNotIn("token_hash", AuthMeResponse.model_fields)

        with self.assertRaises(ValidationError):
            UpdateProfileRequest(avatar_url="javascript:alert(1)")
        with self.assertRaises(ValidationError):
            UpdateProfileRequest(avatar_url="http://insecure.example/avatar.png")
        req = UpdateProfileRequest(avatar_url="https://cdn.example.com/avatar.png")
        self.assertEqual(req.avatar_url, "https://cdn.example.com/avatar.png")

    async def test_sliding_window_rate_limiter_blocks_bursts(self) -> None:
        limiter = InMemorySlidingWindowRateLimiter(max_keys=100)
        await limiter.check_and_record("login:10.0.0.0/24", limit=2, window_seconds=60)
        await limiter.check_and_record("login:10.0.0.0/24", limit=2, window_seconds=60)
        with self.assertRaises(RateLimitExceededError) as err:
            await limiter.check_and_record("login:10.0.0.0/24", limit=2, window_seconds=60)
        self.assertEqual(err.exception.status_code, 429)


class _FakeResult:
    def __init__(self, *, single: object = None, items: list[object] | None = None) -> None:
        self._single = single
        self._items = items or []

    def scalar_one_or_none(self) -> object:
        return self._single

    def scalar_one(self) -> object:
        return self._single

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[object]:
        return self._items

    def first(self) -> object:
        return self._single


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings required for Settings & AuthService tests")
class Phase10AuthServiceAndProductionGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_registration_flushes_user_before_audit_log(self) -> None:
        from app.core.config import Settings
        from app.services.auth_service import AuthService
        from app.services.billing import NoOpBillingProvider
        from app.services.email import InMemoryEmailProvider

        events: list[str] = []
        session = AsyncMock()
        session.add = lambda obj: events.append(type(obj).__name__)
        session.add_all = lambda objects: events.extend(
            type(obj).__name__ for obj in objects
        )
        session.execute = AsyncMock(return_value=_FakeResult(items=[]))
        session.flush = AsyncMock(side_effect=lambda: events.append("flush"))
        session.commit = AsyncMock()

        service = AuthService(
            session=session,
            settings=Settings(env="test", auth_mode="strict"),
            email_provider=InMemoryEmailProvider(),
            billing_provider=NoOpBillingProvider(),
        )
        service.build_me_response = AsyncMock(return_value=SimpleNamespace())  # type: ignore[method-assign]

        await service.register(
            RegisterRequest(
                email="new-creator@example.com",
                password="SecureCreator#5482Growth",
                full_name="New Creator",
            ),
            user_agent="test",
            ip_prefix="127.0.0.0/24",
        )

        self.assertLess(events.index("flush"), events.index("SecurityAuditLog"))

    def test_production_blocks_dev_bypass_at_settings_and_runtime_guard(self) -> None:
        from app.api.deps_auth import assert_auth_config_safe_for_env
        from app.core.config import Settings

        with self.assertRaises(ValidationError):
            Settings(
                env="production",
                database_url="postgresql+asyncpg://prod:strongpass@db:5432/cia",
                auth_mode="dev_bypass",
                allow_dev_auth_bypass=True,
            )

        with self.assertRaises(ValidationError):
            Settings(
                env="production",
                database_url="postgresql+asyncpg://prod:strongpass@db:5432/cia",
                allow_dev_auth_bypass=True,
            )

        unsafe_stub = SimpleNamespace(
            env="production", auth_mode="dev_bypass", allow_dev_auth_bypass=True
        )
        with self.assertRaises(RuntimeError):
            assert_auth_config_safe_for_env(unsafe_stub)  # type: ignore[arg-type]

    async def test_auth_lifecycle_lockout_enumeration_reset_invite_and_account_delete_guards(self) -> None:
        from app.core.config import Settings
        from app.domain.tenant import TenantContext
        from app.services.auth_service import AuthService
        from app.services.billing import NoOpBillingProvider
        from app.services.email import InMemoryEmailProvider

        settings = Settings(env="test", auth_mode="strict")
        email_provider = InMemoryEmailProvider()
        billing = NoOpBillingProvider()
        dispatcher = AsyncMock()

        now = datetime.now(timezone.utc)
        uid_a = uuid.uuid4()
        uid_b = uuid.uuid4()
        ws_a = uuid.uuid4()
        pw_hash = hash_password("CreatorPass#2026")

        user_a = SimpleNamespace(
            id=uid_a,
            email="alice@example.com",
            display_name="Alice",
            full_name="Alice",
            password_hash=pw_hash,
            avatar_url=None,
            timezone="UTC",
            is_active=True,
            is_email_verified=False,
            email_verified_at=None,
            password_changed_at=now,
            failed_login_attempts=0,
            locked_until=None,
            last_login_at=None,
            deleted_at=None,
            created_at=now,
        )

        # 1) Forgot password for non-existent email returns silently (identical generic API 202)
        session = AsyncMock()
        session.add = lambda obj: None
        session.add_all = lambda objs: None
        session.flush = AsyncMock()
        session.commit = AsyncMock()
        session.refresh = AsyncMock()
        session.execute = AsyncMock(return_value=_FakeResult(single=None))
        svc = AuthService(
            session=session,
            settings=settings,
            email_provider=email_provider,
            billing_provider=billing,
            dispatcher=dispatcher,
        )
        await svc.forgot_password(ForgotPasswordRequest(email="nobody@example.com"), ip_prefix="127.0.0.0/24")
        self.assertEqual(len(email_provider.sent), 0)

        # 2) Reset password revokes existing sessions and updates hash
        reset_raw = "ResetTokenValueSecure123456"
        token_row = SimpleNamespace(
            id=uuid.uuid4(),
            user_id=uid_a,
            token_type="password_reset",
            token_hash=hash_token(reset_raw),
            target_email="alice@example.com",
            expires_at=now + timedelta(minutes=20),
            used_at=None,
        )
        session.execute = AsyncMock(
            side_effect=[
                _FakeResult(single=token_row),
                _FakeResult(single=user_a),
                _FakeResult(single=None),  # session revoke UPDATE
            ]
        )
        await svc.reset_password(
            ResetPasswordRequest(token=reset_raw, new_password="NewCreatorPass#2026"),
            ip_prefix="127.0.0.0/24",
        )
        self.assertIsNotNone(token_row.used_at)

        # 3) Invitation wrong-email hijack blocked with 403
        inv_raw = "InviteTokenSecure1234567890"
        inv_row = SimpleNamespace(
            id=uuid.uuid4(),
            workspace_id=ws_a,
            email="bob@example.com",
            role="editor",
            token_hash=hash_token(inv_raw),
            invited_by_user_id=uid_a,
            status="pending",
            expires_at=now + timedelta(days=3),
            accepted_at=None,
            accepted_by_user_id=None,
        )
        session.execute = AsyncMock(return_value=_FakeResult(single=inv_row))
        with self.assertRaises(AppError) as hijacked:
            await svc.accept_invitation(user=user_a, raw_token=inv_raw, ip_prefix="127.0.0.0/24")
        self.assertEqual(hijacked.exception.status_code, 403)
        self.assertEqual(hijacked.exception.code, "invitation_email_mismatch")

        # 4) Account deletion blocked (409) when sole owner of a multi-member workspace
        user_a.password_hash = hash_password("NewCreatorPass#2026")
        multi_ws = SimpleNamespace(id=ws_a, name="Team Studio", storage_prefix=f"workspaces/{ws_a}/")
        m1 = SimpleNamespace(user_id=uid_a, role="owner")
        m2 = SimpleNamespace(user_id=uid_b, role="editor")
        session.execute = AsyncMock(
            side_effect=[
                _FakeResult(items=[multi_ws]),
                _FakeResult(items=[m1, m2]),
            ]
        )
        with self.assertRaises(ConflictError) as del_block:
            await svc.delete_account(
                user=user_a,
                req=DeleteAccountRequest(
                    current_password="NewCreatorPass#2026",
                    confirmation_phrase="DELETE",
                ),
                ip_prefix="127.0.0.0/24",
            )
        self.assertEqual(del_block.exception.code, "ownership_transfer_required")

        # 5) Admin cannot modify owner role (403)
        tenant_admin = TenantContext(user_id=uid_b, workspace_id=ws_a, role="admin")
        owner_member = SimpleNamespace(user_id=uid_a, role="owner", joined_at=now)
        session.execute = AsyncMock(return_value=_FakeResult(items=[(owner_member, user_a)]))
        from app.api.v1.auth_schemas import UpdateMemberRoleRequest
        from app.domain.ingestion import WorkspaceRole

        with self.assertRaises(AppError) as mod_err:
            await svc.update_member_role(
                tenant=tenant_admin,
                workspace_id=ws_a,
                target_user_id=uid_a,
                req=UpdateMemberRoleRequest(role=WorkspaceRole.VIEWER),
                ip_prefix="127.0.0.0/24",
            )
        self.assertEqual(mod_err.exception.status_code, 403)

    async def test_cross_tenant_project_and_export_isolation_returns_404(self) -> None:
        from app.core.config import Settings
        from app.core.exceptions import NotFoundError
        from app.domain.tenant import TenantContext
        from app.services.export_service import ExportService
        from app.services.project_service import ProjectService

        tenant_b = TenantContext(
            user_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            role="owner",
        )
        session = AsyncMock()
        session.execute = AsyncMock(return_value=_FakeResult(single=None))
        storage = AsyncMock()
        dispatcher = AsyncMock()
        settings = Settings(env="test")

        proj_svc = ProjectService(session=session, storage=storage, tenant=tenant_b)
        with self.assertRaises(NotFoundError):
            await proj_svc.get_project(uuid.uuid4())

        exp_svc = ExportService(
            session=session,
            storage=storage,
            dispatcher=dispatcher,
            settings=settings,
            tenant=tenant_b,
        )
        with self.assertRaises(NotFoundError):
            await exp_svc.get_export(uuid.uuid4())
