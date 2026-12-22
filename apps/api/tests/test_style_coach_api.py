from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient

try:
    import pydantic_settings  # noqa: F401
    HAS_PYDANTIC_SETTINGS = True
except ImportError:
    HAS_PYDANTIC_SETTINGS = False

from app.api.v1.style_coach_schemas import (
    StyleBlueprintCreateRequest,
    StyleCoachingActionUpdateRequest,
)
from app.core.exceptions import AppError, ConflictError, NotFoundError, register_exception_handlers
from app.domain.ingestion import (
    StyleActionStatus,
    StyleBlueprintStatus,
    StyleCoachingStatus,
    WorkspaceRole,
)
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    ExportTemplate,
    Project,
    StyleBlueprint,
    StyleCoachingReport,
    StyleReferenceVideo,
    Transcript,
    Video,
)
from app.domain.jobs import ExtractStyleBlueprintJobPayload
from app.infrastructure.queue.arq_client import ArqJobDispatcher
from app.infrastructure.storage.base import StorageBackend
from app.services.style_coach_service import StyleCoachService


class _MemoryStorage(StorageBackend):
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.deleted_keys: list[str] = []

    async def put_bytes(self, key: str, data: bytes, *, content_type: str | None = None) -> None:
        self.files[key] = data

    async def put_stream(self, key: str, chunks, *, content_type: str | None = None) -> int:
        buf = bytearray()
        async for chunk in chunks:
            buf.extend(chunk)
        self.files[key] = bytes(buf)
        return len(buf)

    async def exists(self, key: str) -> bool:
        return key in self.files

    async def get_size(self, key: str) -> int:
        return len(self.files[key])

    async def open_read_range(self, key: str, start: int, end: int):
        yield self.files[key][start : end + 1]

    async def open_read(self, key: str):
        yield self.files[key]

    async def get_metadata(self, key: str):
        return SimpleNamespace(key=key, size_bytes=len(self.files[key]), content_type="video/mp4")

    async def stage_to_local_file(self, key: str, dest_path: Path):
        dest_path.write_bytes(self.files[key])
        return dest_path

    async def delete(self, key: str) -> None:
        self.deleted_keys.append(key)
        self.files.pop(key, None)


class _FakeDispatcher:
    def __init__(self) -> None:
        self.blueprint_jobs: list[object] = []
        self.coaching_jobs: list[object] = []

    async def enqueue_extract_style_blueprint(self, payload):
        self.blueprint_jobs.append(payload)
        return SimpleNamespace(job_id=f"style-bp-{payload.blueprint_id}")

    async def enqueue_generate_style_coaching(self, payload):
        self.coaching_jobs.append(payload)
        return SimpleNamespace(job_id=str(payload.job_id))


class ArqStyleBlueprintDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_each_allowed_extraction_retry_gets_a_fresh_arq_job_id(self) -> None:
        class _Pool:
            def __init__(self) -> None:
                self.job_ids: list[str] = []

            async def enqueue_job(self, _name, _payload, *, _job_id):
                self.job_ids.append(_job_id)
                return SimpleNamespace(job_id=_job_id)

        pool = _Pool()

        class _QueueManager:
            async def get_pool(self):
                return pool

        dispatcher = ArqJobDispatcher(_QueueManager())  # type: ignore[arg-type]
        payload = ExtractStyleBlueprintJobPayload(
            blueprint_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            use_heuristic_fallback=True,
        )

        first = await dispatcher.enqueue_extract_style_blueprint(payload)
        second = await dispatcher.enqueue_extract_style_blueprint(payload)

        self.assertNotEqual(first.job_id, second.job_id)
        self.assertEqual(pool.job_ids, [first.job_id, second.job_id])


class _ScalarResult:
    def __init__(self, value=None, items=None) -> None:
        self._value = value
        self._items = items or []

    def scalar_one_or_none(self):
        return self._value

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def first(self):
        return self._value


class _FakeDbSession:
    def __init__(self) -> None:
        self.blueprints: dict[uuid.UUID, StyleBlueprint] = {}
        self.references: dict[uuid.UUID, StyleReferenceVideo] = {}
        self.reports: dict[uuid.UUID, StyleCoachingReport] = {}
        self.projects: dict[uuid.UUID, Project] = {}
        self.videos: dict[uuid.UUID, Video] = {}
        self.transcripts: dict[uuid.UUID, Transcript] = {}
        self.templates: dict[uuid.UUID, ExportTemplate] = {}
        self.added: list[object] = []
        self.committed = False

    def add(self, obj: object) -> None:
        now = datetime.now(timezone.utc)
        if getattr(obj, "id", None) is None:
            setattr(obj, "id", uuid.uuid4())
        if hasattr(obj, "created_at") and getattr(obj, "created_at", None) is None:
            setattr(obj, "created_at", now)
        if hasattr(obj, "updated_at") and getattr(obj, "updated_at", None) is None:
            setattr(obj, "updated_at", now)
        self.added.append(obj)
        if isinstance(obj, StyleBlueprint):
            obj.references = getattr(obj, "references", []) or []
            self.blueprints[obj.id] = obj
        elif isinstance(obj, StyleReferenceVideo):
            self.references[obj.id] = obj
            bp = self.blueprints.get(obj.blueprint_id)
            if bp is not None:
                bp.references.append(obj)
        elif isinstance(obj, StyleCoachingReport):
            self.reports[obj.id] = obj
        elif isinstance(obj, ExportTemplate):
            self.templates[obj.id] = obj

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.committed = True

    async def refresh(self, obj: object) -> None:
        return None

    async def delete(self, obj: object) -> None:
        if isinstance(obj, StyleBlueprint):
            self.blueprints.pop(obj.id, None)
        elif isinstance(obj, StyleReferenceVideo):
            self.references.pop(obj.id, None)
            bp = self.blueprints.get(obj.blueprint_id)
            if bp is not None:
                bp.references = [r for r in bp.references if r.id != obj.id]

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        if "FROM plan_definitions" in sql or "FROM workspace_subscriptions" in sql or "FROM workspaces" in sql:
            return _ScalarResult(None)
        if "INSERT INTO usage_counters" in sql or "UPDATE usage_counters" in sql:
            return _ScalarResult((1,))
        if "SELECT COALESCE(SUM" in sql:
            return _ScalarResult((0,))
        if "SELECT llm_cost_usd_used" in sql:
            return _ScalarResult((Decimal("0.00"),))
        return _ScalarResult(None)


async def _chunk_iter(data: bytes):
    yield data[:64]
    if len(data) > 64:
        yield data[64:]


class Phase115ApiStaticAndRbacTests(unittest.TestCase):
    def test_zero_worker_imports_and_all_style_coach_routes_enforce_rbac(self) -> None:
        api_root = Path(__file__).resolve().parents[1] / "app"
        for py_file in api_root.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("apps.worker"):
                    self.fail(f"Disallowed apps.worker import in {py_file}")
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith("apps.worker"):
                            self.fail(f"Disallowed apps.worker import in {py_file}")

        router_file = api_root / "api" / "v1" / "style_coach.py"
        router_src = router_file.read_text(encoding="utf-8")
        tree = ast.parse(router_src, filename=str(router_file))
        route_fns = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef)
        ]
        self.assertGreaterEqual(len(route_fns), 12)
        for fn in route_fns:
            fn_src = ast.get_source_segment(router_src, fn) or ""
            self.assertIn("require_permission", fn_src, f"Route {fn.name} missing RBAC guard!")

    def test_rbac_matrix_blocks_viewer_and_allows_editor_on_style_coach(self) -> None:
        from app.security.rbac import Permission, has_permission

        for perm in (
            Permission.PROJECT_WRITE,
            Permission.UPLOAD_WRITE,
            Permission.JOB_TRIGGER,
            Permission.TEMPLATE_MANAGE,
        ):
            self.assertFalse(has_permission(WorkspaceRole.VIEWER.value, perm))
        self.assertTrue(has_permission(WorkspaceRole.VIEWER.value, Permission.PROJECT_READ))
        self.assertTrue(has_permission(WorkspaceRole.EDITOR.value, Permission.PROJECT_WRITE))
        self.assertTrue(has_permission(WorkspaceRole.EDITOR.value, Permission.UPLOAD_WRITE))
        self.assertTrue(has_permission(WorkspaceRole.EDITOR.value, Permission.JOB_TRIGGER))
        self.assertTrue(has_permission(WorkspaceRole.ADMIN.value, Permission.TEMPLATE_MANAGE))

    @unittest.skipUnless(HAS_PYDANTIC_SETTINGS, "pydantic_settings required for FastAPI HTTP router DI tests")
    def test_viewer_blocked_from_style_coach_mutations_via_http(self) -> None:
        from app.api.deps import get_style_coach_service
        from app.api.deps_auth import get_current_tenant
        from app.api.v1.router import api_v1_router

        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(api_v1_router)

        viewer_tenant = TenantContext(
            user_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            role=WorkspaceRole.VIEWER,
            email="viewer@studio.example",
            is_email_verified=True,
            is_dev_bypass=False,
        )
        app.dependency_overrides[get_current_tenant] = lambda: viewer_tenant
        app.dependency_overrides[get_style_coach_service] = lambda: object()

        client = TestClient(app)
        bp_id = uuid.uuid4()
        proj_id = uuid.uuid4()
        report_id = uuid.uuid4()

        for method, path, kwargs in (
            (
                "POST",
                "/api/v1/style-blueprints",
                {
                    "json": {
                        "name": "Test",
                        "inspiration_attestation_accepted": True,
                    }
                },
            ),
            (
                "POST",
                f"/api/v1/style-blueprints/{bp_id}/references",
                {"headers": {"X-Filename": "ref.mp4"}, "content": b"\x00\x00\x00\x18ftypmp42"},
            ),
            ("POST", f"/api/v1/style-blueprints/{bp_id}/extract", {"json": {}}),
            ("POST", f"/api/v1/style-blueprints/{bp_id}/generate-export-template", {}),
            (
                "POST",
                f"/api/v1/projects/{proj_id}/style-coaching",
                {"json": {"video_id": str(uuid.uuid4()), "blueprint_id": str(bp_id)}},
            ),
            (
                "PATCH",
                f"/api/v1/style-coaching/{report_id}/actions/act-1",
                {"json": {"status": "applied"}},
            ),
        ):
            res = client.request(method, path, **kwargs)
            self.assertEqual(res.status_code, 403, f"Expected 403 for viewer on {method} {path}, got {res.status_code}")


class Phase115StyleCoachServiceTests(unittest.TestCase):
    def _make_service(self, *, tenant: TenantContext, session=None, storage=None, dispatcher=None):
        settings = SimpleNamespace(max_upload_bytes=1024 * 1024 * 1024)
        return StyleCoachService(
            session=session or _FakeDbSession(),
            storage=storage or _MemoryStorage(),
            dispatcher=dispatcher or _FakeDispatcher(),
            settings=settings,  # type: ignore[arg-type]
            tenant=tenant,
        )

    def test_attestation_required_and_upload_validation_rules(self) -> None:
        ws_id = uuid.uuid4()
        user_id = uuid.uuid4()
        tenant = TenantContext(
            user_id=user_id,
            workspace_id=ws_id,
            role=WorkspaceRole.EDITOR,
            email="editor@studio.example",
            is_email_verified=True,
            is_dev_bypass=False,
        )
        db = _FakeDbSession()
        storage = _MemoryStorage()
        service = self._make_service(tenant=tenant, session=db, storage=storage)

        # 1. Attestation False -> 422
        with self.assertRaises(AppError) as exc_att:
            asyncio.run(
                service.create_blueprint(
                    StyleBlueprintCreateRequest(
                        name="Bad Blueprint",
                        inspiration_attestation_accepted=False,
                    )
                )
            )
        self.assertEqual(exc_att.exception.status_code, 422)
        self.assertEqual(exc_att.exception.code, "attestation_required")

        # 2. Valid create
        bp_res = asyncio.run(
            service.create_blueprint(
                StyleBlueprintCreateRequest(
                    name="Fast Cut Coach",
                    inspiration_attestation_accepted=True,
                    auto_delete_references_after_extract=True,
                )
            )
        )
        self.assertEqual(bp_res.status, StyleBlueprintStatus.DRAFT)
        bp = db.blueprints[bp_res.id]

        # Stub _require_blueprint & duplicate/quota lookups on _FakeDbSession cleanly
        async def _require(bid):
            item = db.blueprints.get(bid)
            if item is None or item.workspace_id != ws_id:
                raise NotFoundError(code="style_blueprint_not_found", message="Not found")
            return item

        service._require_blueprint = _require  # type: ignore[method-assign]

        # 3. Spoofed magic bytes rejected cleanly (422)
        with self.assertRaises(AppError) as exc_magic:
            asyncio.run(
                service.upload_reference_video(
                    bp.id,
                    filename="fake.mp4",
                    content_type="video/mp4",
                    declared_size_bytes=128,
                    chunks=_chunk_iter(b"NOT_AN_MP4_PAYLOAD" * 10),
                )
            )
        self.assertEqual(exc_magic.exception.status_code, 422)

        # 4. Valid upload stores under workspaces/{ws_id}/style-references/{bp.id}/...
        valid_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"A" * 100
        ref_res = asyncio.run(
            service.upload_reference_video(
                bp.id,
                filename="ref1.mp4",
                content_type="video/mp4",
                declared_size_bytes=len(valid_mp4),
                chunks=_chunk_iter(valid_mp4),
            )
        )
        self.assertTrue(
            str(ref_res.storage_key).startswith(f"workspaces/{ws_id}/style-references/{bp.id}/")
        )

        # 5. Enforces max 5 references per blueprint
        while len(bp.references) < 5:
            bp.references.append(
                StyleReferenceVideo(
                    id=uuid.uuid4(),
                    workspace_id=ws_id,
                    blueprint_id=bp.id,
                    original_filename="extra.mp4",
                    storage_key=f"workspaces/{ws_id}/style-references/{bp.id}/{uuid.uuid4()}.mp4",
                    is_source_deleted=False,
                    sha256=uuid.uuid4().hex + "0" * 32,
                    file_size_bytes=100,
                    status="uploaded",
                )
            )
        with self.assertRaises(AppError) as exc_max:
            asyncio.run(
                service.upload_reference_video(
                    bp.id,
                    filename="sixth.mp4",
                    content_type="video/mp4",
                    declared_size_bytes=len(valid_mp4),
                    chunks=_chunk_iter(valid_mp4),
                )
            )
        self.assertEqual(exc_max.exception.code, "max_references_exceeded")

    def test_cross_tenant_isolation_template_generation_and_action_toggle(self) -> None:
        ws_a = uuid.uuid4()
        ws_b = uuid.uuid4()
        user_a = uuid.uuid4()
        user_b = uuid.uuid4()

        tenant_a = TenantContext(
            user_id=user_a,
            workspace_id=ws_a,
            role=WorkspaceRole.ADMIN,
            email="a@studio.example",
            is_email_verified=True,
            is_dev_bypass=False,
        )
        tenant_b = TenantContext(
            user_id=user_b,
            workspace_id=ws_b,
            role=WorkspaceRole.ADMIN,
            email="b@studio.example",
            is_email_verified=True,
            is_dev_bypass=False,
        )

        db = _FakeDbSession()
        bp_b = StyleBlueprint(
            id=uuid.uuid4(),
            workspace_id=ws_b,
            created_by_user_id=user_b,
            name="Workspace B Style",
            status=StyleBlueprintStatus.READY.value,
            inspiration_attestation_accepted=True,
            auto_delete_references_after_extract=True,
            quantitative_profile={
                "dominant_aspect_ratio": "9:16",
                "integrated_lufs": {"min": -15.0, "median": -14.0, "max": -13.0},
            },
            narrative_profile={
                "caption_style_hints": {
                    "suggested_font_family": "MaliciousFont",
                    "suggested_primary_color": "javascript:bad",
                    "suggested_outline_color": "#112233",
                    "density": "punchy",
                }
            },
        )
        bp_b.references = []
        db.blueprints[bp_b.id] = bp_b

        report_b = StyleCoachingReport(
            id=uuid.uuid4(),
            workspace_id=ws_b,
            project_id=uuid.uuid4(),
            video_id=uuid.uuid4(),
            transcript_id=uuid.uuid4(),
            blueprint_id=bp_b.id,
            created_by_user_id=user_b,
            status=StyleCoachingStatus.COMPLETED.value,
            timestamped_actions=[{"id": "act-1", "status": "open"}],
            limitations_disclosure="Scope disclosure (v1)",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        db.reports[report_b.id] = report_b

        async def _scoped_execute(stmt, params=None):
            # Minimal query router for _require_blueprint and get_coaching_report
            sql = str(stmt)
            if "FROM style_blueprints" in sql:
                # Extract workspace_id from compiled params if possible
                matched = [
                    b
                    for b in db.blueprints.values()
                    if b.id == bp_b.id and str(b.workspace_id) in repr(stmt.compile().params)
                ]
                return _ScalarResult(matched[0] if matched else None, matched)
            if "FROM style_coaching_reports" in sql:
                matched = [
                    r
                    for r in db.reports.values()
                    if r.id == report_b.id and str(r.workspace_id) in repr(stmt.compile().params)
                ]
                return _ScalarResult(matched[0] if matched else None, matched)
            return _ScalarResult(None)

        db.execute = _scoped_execute  # type: ignore[method-assign]

        svc_a = self._make_service(tenant=tenant_a, session=db)
        svc_b = self._make_service(tenant=tenant_b, session=db)

        # Tenant A blocked (404) from Tenant B's blueprint, template generation, and action update
        with self.assertRaises(NotFoundError):
            asyncio.run(svc_a.get_blueprint(bp_b.id))
        with self.assertRaises(NotFoundError):
            asyncio.run(svc_a.generate_export_template(bp_b.id))
        with self.assertRaises(NotFoundError):
            asyncio.run(
                svc_a.update_coaching_action_status(
                    report_b.id,
                    "act-1",
                    StyleCoachingActionUpdateRequest(status=StyleActionStatus.APPLIED),
                )
            )

        # Tenant B generates allowlisted Phase 9 ExportTemplate and toggles coaching action reversibly
        tpl_res = asyncio.run(svc_b.generate_export_template(bp_b.id))
        self.assertEqual(tpl_res.aspect_ratio, "9:16")
        self.assertTrue(tpl_res.audio_normalize)
        created_tpl = db.templates[tpl_res.export_template_id]
        self.assertEqual(created_tpl.caption_style["font_family"], "DejaVu Sans")
        self.assertEqual(created_tpl.caption_style["primary_color"], "#FFFFFF")
        self.assertEqual(created_tpl.caption_style["outline_color"], "#112233")

        updated_rep = asyncio.run(
            svc_b.update_coaching_action_status(
                report_b.id,
                "act-1",
                StyleCoachingActionUpdateRequest(status=StyleActionStatus.APPLIED),
            )
        )
        self.assertEqual(updated_rep.timestamped_actions[0]["status"], "applied")

        reverted_rep = asyncio.run(
            svc_b.update_coaching_action_status(
                report_b.id,
                "act-1",
                StyleCoachingActionUpdateRequest(status=StyleActionStatus.OPEN),
            )
        )
        self.assertEqual(reverted_rep.timestamped_actions[0]["status"], "open")

        with self.assertRaises(NotFoundError):
            asyncio.run(
                svc_b.update_coaching_action_status(
                    report_b.id,
                    "missing-action-id",
                    StyleCoachingActionUpdateRequest(status=StyleActionStatus.DISMISSED),
                )
            )


if __name__ == "__main__":
    unittest.main()
