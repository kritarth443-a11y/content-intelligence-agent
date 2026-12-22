from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

try:
    import pydantic_settings  # noqa: F401
except ImportError:
    import types
    from pydantic import BaseModel as _PydanticBaseModel

    _stub = types.ModuleType("pydantic_settings")
    _stub.BaseSettings = _PydanticBaseModel  # type: ignore[attr-defined]
    _stub.SettingsConfigDict = dict  # type: ignore[attr-defined]
    sys.modules["pydantic_settings"] = _stub

try:
    import arq  # noqa: F401
except ImportError:
    import types

    _arq_stub = types.ModuleType("arq")
    _arq_stub.create_pool = lambda *a, **kw: None  # type: ignore[attr-defined]
    _arq_conn = types.ModuleType("arq.connections")
    _arq_conn.ArqRedis = object  # type: ignore[attr-defined]
    _arq_conn.RedisSettings = SimpleNamespace  # type: ignore[attr-defined]
    sys.modules["arq"] = _arq_stub
    sys.modules["arq.connections"] = _arq_conn

from app.api.deps import get_app_settings, get_ops_service, get_storage_backend  # noqa: E402
from app.api.deps_auth import get_current_tenant  # noqa: E402
from app.api.v1.ops_cost_feedback import router as ops_router  # noqa: E402
from app.core.exceptions import register_exception_handlers  # noqa: E402
from app.domain.ingestion import (  # noqa: E402
    CostCategory,
    DeadLetterJobStatus,
    FeedbackCategory,
    FeedbackSeverity,
    FeedbackStatus,
    WorkspaceRole,
)
from app.domain.tenant import TenantContext  # noqa: E402
from app.infrastructure.db.models import (  # noqa: E402
    CostLedgerEvent,
    DeadLetterJob,
    FeedbackSubmission,
    WorkspaceCostPolicy,
)
from app.infrastructure.storage import (  # noqa: E402
    InvalidStorageKeyError,
    LocalStorageBackend,
    PresignedUrlUnsupportedError,
    S3StorageBackend,
    S3StorageConfig,
)
from app.observability import InMemoryTTLCache, MetricsCollector  # noqa: E402
from app.services.ops_service import OpsService, sanitize_csv_cell  # noqa: E402


class _FakeResult:
    def __init__(self, *, scalar: object = None, scalars_list: list[object] | None = None, rows: list[tuple[object, ...]] | None = None) -> None:
        self._scalar = scalar
        self._scalars = scalars_list or []
        self._rows = rows or []

    def scalar_one(self) -> object:
        return self._scalar

    def scalar_one_or_none(self) -> object:
        return self._scalar

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[object]:
        return self._rows if self._rows else list(self._scalars)


class _ScriptedSession:
    def __init__(self, responses: list[_FakeResult] | None = None) -> None:
        self._responses = list(responses or [])
        self.added: list[object] = []
        self.commits = 0

    async def execute(self, _stmt: object) -> _FakeResult:
        if not self._responses:
            return _FakeResult(scalar=0)
        return self._responses.pop(0)

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def refresh(self, obj: object) -> None:
        now = datetime.now(timezone.utc)
        if getattr(obj, "id", None) is None:
            setattr(obj, "id", uuid.uuid4())
        if getattr(obj, "created_at", None) is None:
            setattr(obj, "created_at", now)
        if getattr(obj, "updated_at", None) is None:
            setattr(obj, "updated_at", now)


class _FakeDispatcher:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    async def enqueue_probe_metadata(self, payload: object) -> object:
        self.calls.append(("probe_video_metadata", payload))
        return SimpleNamespace(job_id="arq-1")


class Phase12PresignedStorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_s3_presigned_urls_and_local_unsupported(self) -> None:
        ws_id = uuid.uuid4()
        key = f"workspaces/{ws_id}/projects/{uuid.uuid4()}/videos/clip.mp4"
        s3 = S3StorageBackend(
            S3StorageConfig(
                bucket="cia-media",
                region="auto",
                endpoint_url="https://acc123.r2.cloudflarestorage.com",
                access_key_id="AKIA123456",
                secret_access_key="secret7890",
            )
        )
        up = await s3.create_presigned_upload_url(key, content_type="video/mp4", expires_in_seconds=600)
        self.assertEqual(up.method, "PUT")
        self.assertEqual(up.expires_in_seconds, 600)
        self.assertIn("X-Amz-Signature=", up.url)
        self.assertIn(key, up.url)

        down = await s3.create_presigned_download_url(key, expires_in_seconds=900, filename="my clip.mp4")
        self.assertEqual(down.method, "GET")
        self.assertIn("response-content-disposition", down.url)
        self.assertIn("X-Amz-Signature=", down.url)

        with self.assertRaises(InvalidStorageKeyError):
            await s3.create_presigned_upload_url("projects/legacy/clip.mp4", content_type="video/mp4")

        with tempfile.TemporaryDirectory() as tmp:
            local = LocalStorageBackend(tmp)
            with self.assertRaises(PresignedUrlUnsupportedError):
                await local.create_presigned_upload_url(key, content_type="video/mp4")


class Phase12OpsCostFeedbackAPITests(unittest.TestCase):
    def _build_app(
        self,
        *,
        role: WorkspaceRole = WorkspaceRole.OWNER,
        session: _ScriptedSession | None = None,
        dispatcher: _FakeDispatcher | None = None,
        storage: object | None = None,
        ops_token: str | None = "ops-secret-token-value-12345678901234567890",
    ) -> tuple[FastAPI, TenantContext]:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        tenant = TenantContext(
            user_id=user_id,
            workspace_id=ws_id,
            role=role.value,
            email="owner@example.com",
            full_name="Owner User",
            is_email_verified=True,
        )
        settings = SimpleNamespace(
            env="development",
            api_version="0.1.0",
            ops_metrics_token=ops_token,
            presigned_url_ttl_seconds=900,
            storage_backend="local",
            malware_scanner_mode="noop",
            error_tracker_backend="null",
        )
        app = FastAPI()
        app.state.metrics_collector = MetricsCollector()
        app.state.metrics_collector.inc_counter("cia_jobs_dispatched_total", 2, {"job_type": "probe"})
        register_exception_handlers(app)
        app.include_router(ops_router, prefix="/api/v1")

        sess = session or _ScriptedSession()
        cache = InMemoryTTLCache()
        app.dependency_overrides[get_app_settings] = lambda: settings
        app.dependency_overrides[get_current_tenant] = lambda: tenant
        if storage is not None:
            app.dependency_overrides[get_storage_backend] = lambda: storage
        app.dependency_overrides[get_ops_service] = lambda: OpsService(
            session=sess,  # type: ignore[arg-type]
            settings=settings,  # type: ignore[arg-type]
            dispatcher=dispatcher,  # type: ignore[arg-type]
            cache=cache,
        )
        return app, tenant

    def test_metrics_bearer_token_enforcement(self) -> None:
        app, _ = self._build_app()
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/v1/ops/metrics").status_code, 401)
            self.assertEqual(
                client.get(
                    "/api/v1/ops/metrics",
                    headers={"Authorization": "Bearer wrong-token"},
                ).status_code,
                401,
            )
            ok = client.get(
                "/api/v1/ops/metrics",
                headers={
                    "Authorization": "Bearer ops-secret-token-value-12345678901234567890"
                },
            )
            self.assertEqual(ok.status_code, 200)
            self.assertIn("cia_jobs_dispatched_total", ok.text)

    def test_cost_policy_owner_only_and_csv_formula_neutralization(self) -> None:
        self.assertEqual(sanitize_csv_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-2+3"), "'-2+3")
        self.assertEqual(sanitize_csv_cell("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(sanitize_csv_cell("normal_op"), "normal_op")

        # Non-owner admin rejected with 403
        admin_app, admin_tenant = self._build_app(role=WorkspaceRole.ADMIN)
        with TestClient(admin_app) as client:
            res = client.put(
                f"/api/v1/workspaces/{admin_tenant.workspace_id}/cost-policy",
                json={"monthly_soft_cap_usd": "5.00", "monthly_hard_cap_usd": "10.00"},
            )
            self.assertEqual(res.status_code, 403)

        # Owner succeeds and invalid soft>hard cap returns 422
        owner_session = _ScriptedSession([_FakeResult(scalar=None)])
        owner_app, owner_tenant = self._build_app(role=WorkspaceRole.OWNER, session=owner_session)
        with TestClient(owner_app) as client:
            bad = client.put(
                f"/api/v1/workspaces/{owner_tenant.workspace_id}/cost-policy",
                json={"monthly_soft_cap_usd": "20.00", "monthly_hard_cap_usd": "10.00"},
            )
            self.assertEqual(bad.status_code, 422)

            ok = client.put(
                f"/api/v1/workspaces/{owner_tenant.workspace_id}/cost-policy",
                json={
                    "monthly_soft_cap_usd": "8.00",
                    "monthly_hard_cap_usd": "15.00",
                    "daily_hard_cap_usd": "5.00",
                    "per_job_max_cost_usd": "1.2500",
                    "max_concurrent_jobs": 4,
                    "enforce_hard_caps": True,
                    "alert_threshold_pct": 85,
                },
            )
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json()["monthly_hard_cap_usd"], "15.00")

        # CSV export neutralizes dangerous operation names
        now = datetime.now(timezone.utc)
        ws_id = uuid.uuid4()
        danger_event = CostLedgerEvent(
            id=uuid.uuid4(),
            workspace_id=ws_id,
            category=CostCategory.LLM_ANALYSIS.value,
            provider="gemini",
            operation="=1+1",
            units=Decimal("1000"),
            unit_kind="tokens",
            estimated_cost_usd=Decimal("0.001200"),
            billing_period="2026-12",
            metadata_json={},
            created_at=now,
        )
        csv_session = _ScriptedSession([_FakeResult(scalars_list=[danger_event])])
        csv_app, csv_tenant = self._build_app(role=WorkspaceRole.OWNER, session=csv_session)
        with TestClient(csv_app) as client:
            resp = client.get(f"/api/v1/workspaces/{csv_tenant.workspace_id}/cost-summary/export")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("'=1+1", resp.text)

    def test_dlq_replay_and_feedback_triage_and_presigned_501(self) -> None:
        now = datetime.now(timezone.utc)
        dlq_id = uuid.uuid4()
        dispatcher = _FakeDispatcher()
        with tempfile.TemporaryDirectory() as tmp:
            local_storage = LocalStorageBackend(tmp)
            probe_payload = {
                "job_id": str(uuid.uuid4()),
                "video_id": str(uuid.uuid4()),
                "project_id": str(uuid.uuid4()),
                "storage_key": "workspaces/demo/clip.mp4",
            }
            dlq_row = DeadLetterJob(
                id=dlq_id,
                workspace_id=uuid.uuid4(),
                task_name="probe_video_metadata",
                payload_sanitized=probe_payload,
                error_code="ffprobe_timeout",
                error_message="Timed out",
                attempts=3,
                max_attempts=3,
                status=DeadLetterJobStatus.PENDING_REVIEW.value,
                first_failed_at=now,
                last_failed_at=now,
            )
            fb_row = FeedbackSubmission(
                id=uuid.uuid4(),
                workspace_id=dlq_row.workspace_id,
                user_id=uuid.uuid4(),
                category=FeedbackCategory.BUG.value,
                severity=FeedbackSeverity.HIGH.value,
                title="Export audio lag",
                description="Audio lags slightly on 60fps clip.",
                status=FeedbackStatus.OPEN.value,
                created_at=now,
                updated_at=now,
            )
            sess = _ScriptedSession(
                [
                    _FakeResult(scalar=dlq_row),
                    _FakeResult(scalar=fb_row),
                ]
            )
            app, tenant = self._build_app(
                role=WorkspaceRole.OWNER,
                session=sess,
                dispatcher=dispatcher,
                storage=local_storage,
            )
            with TestClient(app) as client:
                rep = client.post(
                    f"/api/v1/ops/dead-letter-jobs/{dlq_id}/replay",
                    json={"note": "Retrying after transient timeout"},
                )
                self.assertEqual(rep.status_code, 200)
                self.assertEqual(rep.json()["status"], "replayed")
                self.assertEqual(len(dispatcher.calls), 1)

                created_fb = client.post(
                    "/api/v1/feedback",
                    json={
                        "category": "bug",
                        "severity": "medium",
                        "title": "Minor UI clipping",
                        "description": "Long title wraps on mobile viewport.",
                        "page_route": "/clips",
                    },
                )
                self.assertEqual(created_fb.status_code, 201)
                self.assertEqual(created_fb.json()["status"], "open")

                # LocalStorageBackend presigned upload returns clean 501 + rejects foreign workspace key with 403
                bad_ws = client.post(
                    "/api/v1/storage/presigned-upload",
                    json={
                        "storage_key": f"workspaces/{uuid.uuid4()}/projects/p1/videos/v1.mp4",
                        "content_type": "video/mp4",
                    },
                )
                self.assertEqual(bad_ws.status_code, 403)

                local_501 = client.post(
                    "/api/v1/storage/presigned-upload",
                    json={
                        "storage_key": f"workspaces/{tenant.workspace_id}/projects/p1/videos/v1.mp4",
                        "content_type": "video/mp4",
                    },
                )
                self.assertEqual(local_501.status_code, 501)


if __name__ == "__main__":
    unittest.main()
