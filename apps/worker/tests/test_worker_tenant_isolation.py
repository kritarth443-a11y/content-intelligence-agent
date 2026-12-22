from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock
import uuid

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from app.jobs.cleanup_workspace_storage import cleanup_deleted_workspace_storage  # noqa: E402
from app.security.tenant_guard import (  # noqa: E402
    TenantOwnershipError,
    verify_video_workspace_ownership,
)
from app.security.tenant_storage import (  # noqa: E402
    TenantStorageError,
    assert_storage_key_belongs_to_workspace,
)

_HAS_ARQ = importlib.util.find_spec("arq") is not None


class _ScalarResult:
    def __init__(self, row: tuple[object, ...] | None) -> None:
        self._row = row

    def first(self) -> tuple[object, ...] | None:
        return self._row


class Phase10WorkerTenantIsolationTests(unittest.IsolatedAsyncioTestCase):
    def test_all_worker_jobs_verify_tenant_ownership_and_cleanup_registered(self) -> None:
        jobs_dir = WORKER_ROOT / "app" / "jobs"
        guarded = (
            "probe_metadata.py",
            "transcribe_audio.py",
            "analyze_content.py",
            "discover_clips.py",
            "generate_publishing.py",
        )
        for fname in guarded:
            src = (jobs_dir / fname).read_text(encoding="utf-8")
            self.assertIn(
                "verify_video_workspace_ownership",
                src,
                f"Worker job {fname} missing verify_video_workspace_ownership guard",
            )

        render_src = (jobs_dir / "render_export.py").read_text(encoding="utf-8")
        self.assertIn("assert_storage_key_belongs_to_workspace", render_src)
        self.assertIn("payload.workspace_id", render_src)

        main_src = (WORKER_ROOT / "app" / "main.py").read_text(encoding="utf-8")
        self.assertIn("cleanup_deleted_workspace_storage", main_src)

    async def test_verify_video_workspace_ownership_rejects_mismatch_and_deleted_workspace(self) -> None:
        vid = uuid.uuid4()
        pid = uuid.uuid4()
        ws_real = uuid.uuid4()
        ws_other = uuid.uuid4()

        session = AsyncMock()
        # Matching active workspace succeeds
        session.execute = AsyncMock(return_value=_ScalarResult((ws_real, None)))
        resolved = await verify_video_workspace_ownership(
            session,
            video_id=vid,
            project_id=pid,
            expected_workspace_id=ws_real,
        )
        self.assertEqual(resolved, ws_real)

        # Foreign workspace rejected
        session.execute = AsyncMock(return_value=_ScalarResult((ws_real, None)))
        with self.assertRaises(TenantOwnershipError):
            await verify_video_workspace_ownership(
                session,
                video_id=vid,
                project_id=pid,
                expected_workspace_id=ws_other,
            )

        # Soft-deleted workspace rejected
        session.execute = AsyncMock(return_value=_ScalarResult((ws_real, "2026-12-22T00:00:00Z")))
        with self.assertRaises(TenantOwnershipError):
            await verify_video_workspace_ownership(
                session,
                video_id=vid,
                project_id=pid,
                expected_workspace_id=ws_real,
            )

        # Cross-tenant storage key check rejected
        with self.assertRaises(TenantStorageError):
            assert_storage_key_belongs_to_workspace(
                f"workspaces/{ws_other}/videos/{pid}/{vid}/source.mp4",
                ws_real,
            )

    async def test_cleanup_deleted_workspace_storage_deletes_only_target_prefix(self) -> None:
        ws_deleted = uuid.uuid4()
        ws_active = uuid.uuid4()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_file = root / "workspaces" / str(ws_deleted) / "videos" / "clip.mp4"
            other_file = root / "workspaces" / str(ws_active) / "videos" / "keep.mp4"
            target_file.parent.mkdir(parents=True, exist_ok=True)
            other_file.parent.mkdir(parents=True, exist_ok=True)
            target_file.write_bytes(b"delete-me")
            other_file.write_bytes(b"keep-me")

            class _FakeCtxSession:
                def __init__(self, row: tuple[object, ...] | None) -> None:
                    self._row = row

                async def __aenter__(self):
                    return self

                async def __aexit__(self, exc_type, exc, tb):
                    return False

                async def execute(self, *args, **kwargs):
                    return _ScalarResult(self._row)

            # Prefix mismatch refused
            with self.assertRaises(ValueError):
                await cleanup_deleted_workspace_storage(
                    {"storage_root": str(root), "db_session_factory": lambda: _FakeCtxSession(("deleted",))},
                    {
                        "workspace_id": str(ws_deleted),
                        "storage_prefix": f"workspaces/{ws_active}/",
                    },
                )
            self.assertTrue(other_file.exists())

            # Deleted workspace prefix cleans target only and preserves other workspace
            res = await cleanup_deleted_workspace_storage(
                {"storage_root": str(root), "db_session_factory": lambda: _FakeCtxSession(("deleted",))},
                {
                    "workspace_id": str(ws_deleted),
                    "storage_prefix": f"workspaces/{ws_deleted}/",
                },
            )
            self.assertEqual(res["status"], "cleaned")
            self.assertFalse(target_file.exists())
            self.assertTrue(other_file.exists())


@unittest.skipUnless(_HAS_ARQ, "arq required for WorkerSettings registration check")
class Phase10WorkerSettingsTests(unittest.TestCase):
    def test_cleanup_task_registered_in_worker_settings(self) -> None:
        from app.jobs.cleanup_workspace_storage import cleanup_deleted_workspace_storage
        from app.main import WorkerSettings

        self.assertIn(cleanup_deleted_workspace_storage, WorkerSettings.functions)
