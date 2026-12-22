from __future__ import annotations

import ast
from collections.abc import AsyncIterator
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.api.v1.schemas import (  # noqa: E402
    CaptionStyleSchema,
    ExportTemplateCreateRequest,
    TriggerExportRequest,
    UpdateSubtitleTrackRequest,
)
from app.core.exceptions import ConflictError, register_exception_handlers  # noqa: E402
from app.domain.editing_rules import (  # noqa: E402
    MAX_LOGO_UPLOAD_BYTES,
    RangeNotSatisfiableError,
    parse_http_range_header,
    rebase_transcript_segments_to_cues,
    render_srt_document,
    sanitize_download_filename,
    validate_brand_asset_upload,
    validate_subtitle_cues,
)
from app.domain.ingestion import (  # noqa: E402
    BrandAssetType,
    ExportAspectRatio,
    ExportOutputFormat,
    ExportQualityPreset,
    ExportResolution,
)
from app.domain.validation import UploadValidationError  # noqa: E402
from app.infrastructure.storage.keys import (  # noqa: E402
    generate_brand_asset_storage_key,
    generate_export_video_storage_key,
    validate_storage_key,
)
from app.infrastructure.storage.local import LocalStorageBackend  # noqa: E402

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


class Phase9ApiRulesAndBoundariesTests(unittest.IsolatedAsyncioTestCase):
    def test_zero_worker_imports_inside_apps_api(self) -> None:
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

    def test_brand_asset_magic_bytes_and_storage_key_rules(self) -> None:
        ext, mime = validate_brand_asset_upload(
            asset_type=BrandAssetType.LOGO,
            filename="logo.png",
            content_type="image/png",
            header_bytes=b"\x89PNG\r\n\x1a\n" + b"\x00" * 16,
            total_size_bytes=2048,
        )
        self.assertEqual(ext, ".png")
        self.assertEqual(mime, "image/png")

        with self.assertRaises(UploadValidationError) as spoof:
            validate_brand_asset_upload(
                asset_type=BrandAssetType.LOGO,
                filename="evil.png",
                content_type="image/png",
                header_bytes=b"MZ\x90\x00disguised_exe",
                total_size_bytes=1024,
            )
        self.assertEqual(spoof.exception.code, "invalid_magic_bytes")

        with self.assertRaises(UploadValidationError) as big:
            validate_brand_asset_upload(
                asset_type=BrandAssetType.LOGO,
                filename="huge.png",
                content_type="image/png",
                header_bytes=b"\x89PNG\r\n\x1a\n",
                total_size_bytes=MAX_LOGO_UPLOAD_BYTES + 1,
            )
        self.assertEqual(big.exception.status_code, 413)

        wid = uuid.uuid4()
        aid = uuid.uuid4()
        eid = uuid.uuid4()
        self.assertTrue(generate_brand_asset_storage_key(wid, aid, ".png").endswith("/asset.png"))
        self.assertTrue(generate_export_video_storage_key(wid, eid, ".mp4").endswith("/export.mp4"))
        self.assertEqual(validate_storage_key("subtitles/a/b/c.srt"), "subtitles/a/b/c.srt")

    def test_subtitle_rebasing_validation_injection_neutralization_and_filenames(self) -> None:
        rebased = rebase_transcript_segments_to_cues(
            [
                {"start_ms": 10000, "end_ms": 13500, "text": "{\\pos(10,10)}Clean line", "speaker": "Host"},
                {"start_ms": 13000, "end_ms": 16000, "text": "Second thought"},
            ],
            clip_start_ms=10000,
            clip_end_ms=20000,
        )
        self.assertEqual(len(rebased), 2)
        self.assertEqual(rebased[0]["start_ms"], 0)
        self.assertEqual(rebased[0]["end_ms"], 3500)
        self.assertEqual(rebased[1]["start_ms"], 3500)
        self.assertNotIn("{", str(rebased[0]["text"]))

        with self.assertRaises(ValueError):
            validate_subtitle_cues(
                [
                    {"id": "c1", "start_ms": 0, "end_ms": 3000, "text": "One"},
                    {"id": "c2", "start_ms": 2500, "end_ms": 4000, "text": "Overlap"},
                ],
                clip_duration_ms=5000,
            )

        srt = render_srt_document(rebased)
        self.assertIn("00:00:00,000 --> 00:00:03,500", srt)

        safe_name = sanitize_download_filename('Evil\r\n"../../clip.exe', fallback_id=uuid.uuid4(), extension=".mp4")
        self.assertNotIn("\r", safe_name)
        self.assertNotIn("\n", safe_name)
        self.assertNotIn('"', safe_name)
        self.assertTrue(safe_name.endswith(".mp4"))

    def test_schema_validation_and_http_range_parsing(self) -> None:
        with self.assertRaises(ValidationError):
            CaptionStyleSchema(font_family="/etc/passwd")
        with self.assertRaises(ValidationError):
            CaptionStyleSchema(primary_color="red")
        req = TriggerExportRequest(
            aspect_ratio=ExportAspectRatio.VERTICAL_9_16,
            resolution=ExportResolution.R1080P,
            output_format=ExportOutputFormat.MP4,
            quality_preset=ExportQualityPreset.HIGH,
        )
        self.assertEqual(req.output_format, ExportOutputFormat.MP4)
        ExportTemplateCreateRequest(name="Studio Dark")
        UpdateSubtitleTrackRequest(cues=[{"id": "1", "start_ms": 0, "end_ms": 500, "text": "Hi"}])

        self.assertEqual(parse_http_range_header("bytes=0-9", 100), (0, 9))
        self.assertEqual(parse_http_range_header("bytes=90-", 100), (90, 99))
        self.assertEqual(parse_http_range_header("bytes=-15", 100), (85, 99))
        with self.assertRaises(RangeNotSatisfiableError):
            parse_http_range_header("bytes=100-120", 100)
        with self.assertRaises(RangeNotSatisfiableError):
            parse_http_range_header("bytes=0-1,2-3", 100)

    async def test_local_storage_open_read_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = LocalStorageBackend(Path(tmp))

            async def _chunks() -> AsyncIterator[bytes]:
                yield b"0123456789"

            await backend.put_stream("exports/ws/job/export.mp4", _chunks(), content_type="video/mp4")
            collected = bytearray()
            async for part in backend.open_read_range("exports/ws/job/export.mp4", 2, 6, chunk_size=2):
                collected.extend(part)
            self.assertEqual(bytes(collected), b"23456")


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings required for router/service HTTP Range tests")
class Phase9HttpRangeDownloadTests(unittest.TestCase):
    def test_download_endpoint_supports_full_partial_and_416_ranges(self) -> None:
        from app.api.deps import get_export_service
        from app.api.deps_auth import get_current_tenant
        from app.api.v1.exports import router as exports_router
        from app.domain.tenant import TenantContext
        from app.services.export_service import DownloadStreamDescriptor

        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(exports_router, prefix="/api/v1")

        data = b"ABCDEFGHIJ"
        export_id = uuid.uuid4()

        class _FakeDownloadService:
            async def prepare_video_download(
                self, eid: uuid.UUID, *, range_header: str | None
            ) -> DownloadStreamDescriptor:
                byte_range = parse_http_range_header(range_header, len(data)) if range_header else None
                return DownloadStreamDescriptor(
                    storage_key="exports/ws/job/export.mp4",
                    total_size=len(data),
                    media_type="video/mp4",
                    filename="clip.mp4",
                    byte_range=byte_range,
                )

            async def stream_descriptor(self, descriptor: DownloadStreamDescriptor) -> AsyncIterator[bytes]:
                if descriptor.byte_range is not None:
                    start, end = descriptor.byte_range
                    yield data[start : end + 1]
                else:
                    yield data

        app.dependency_overrides[get_export_service] = lambda: _FakeDownloadService()
        app.dependency_overrides[get_current_tenant] = lambda: TenantContext(
            user_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            role="owner",
        )
        client = TestClient(app)

        full_res = client.get(f"/api/v1/exports/{export_id}/download")
        self.assertEqual(full_res.status_code, 200)
        self.assertEqual(full_res.headers.get("accept-ranges"), "bytes")
        self.assertEqual(full_res.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(full_res.content, data)

        part_res = client.get(
            f"/api/v1/exports/{export_id}/download",
            headers={"Range": "bytes=2-5"},
        )
        self.assertEqual(part_res.status_code, 206)
        self.assertEqual(part_res.headers.get("content-range"), "bytes 2-5/10")
        self.assertEqual(part_res.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(part_res.content, b"CDEF")

        bad_res = client.get(
            f"/api/v1/exports/{export_id}/download",
            headers={"Range": "bytes=50-60"},
        )
        self.assertEqual(bad_res.status_code, 416)
        self.assertEqual(bad_res.headers.get("content-range"), "bytes */10")
        self.assertEqual(bad_res.headers.get("x-content-type-options"), "nosniff")


class _FakeResult:
    def __init__(self, *, single: object = None, items: list[object] | None = None) -> None:
        self._single = single
        self._items = items or []

    def scalar_one_or_none(self) -> object:
        return self._single

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[object]:
        return self._items


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings required for ExportService tests")
class Phase9ExportServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_service_blocks_unapproved_clip_system_template_edit_and_incomplete_download(self) -> None:
        from app.services.export_service import ExportService

        now = datetime.now(timezone.utc)
        wid = uuid.uuid4()
        pid = uuid.uuid4()
        vid = uuid.uuid4()
        cid = uuid.uuid4()
        eid = uuid.uuid4()

        pending_clip = SimpleNamespace(
            id=cid,
            workspace_id=wid,
            project_id=pid,
            video_id=vid,
            start_ms=0,
            end_ms=15000,
            review_status="pending",
            title_hint="Hook Clip",
        )
        video = SimpleNamespace(id=vid, workspace_id=wid, duration_ms=60000)
        system_tpl = SimpleNamespace(
            id=uuid.UUID("00000000-0000-4000-9000-000000000001"),
            workspace_id=None,
            is_system=True,
        )
        queued_export = SimpleNamespace(
            id=eid,
            workspace_id=wid,
            clip_id=cid,
            status="processing",
            output_storage_key=None,
            srt_storage_key=None,
        )

        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorageBackend(Path(tmp))
            session = AsyncMock()
            session_operations: list[tuple[str, str | None]] = []

            def _record_add(obj: object) -> None:
                session_operations.append(("add", type(obj).__name__))

            async def _record_flush() -> None:
                session_operations.append(("flush", None))

            session.add = _record_add
            session.flush = _record_flush
            session.commit = AsyncMock()
            dispatcher = AsyncMock()
            settings = SimpleNamespace()
            service = ExportService(session=session, storage=storage, dispatcher=dispatcher, settings=settings)  # type: ignore[arg-type]
            service._projects = AsyncMock()
            service._projects.resolve_workspace_ids = AsyncMock(
                return_value=(uuid.uuid4(), wid)
            )
            service._projects.get_or_create_dev_context = AsyncMock(
                return_value=(SimpleNamespace(id=uuid.uuid4()), SimpleNamespace(id=wid))
            )

            # 1) Unapproved clip rejected with ConflictError
            session.execute = AsyncMock(
                side_effect=[
                    _FakeResult(single=pending_clip),
                    _FakeResult(single=video),
                ]
            )
            with self.assertRaises(ConflictError) as unapproved_err:
                await service.trigger_export(cid, TriggerExportRequest())
            self.assertEqual(unapproved_err.exception.code, "clip_not_approved")

            # 2) System template cannot be deleted or modified
            session.execute = AsyncMock(side_effect=[_FakeResult(single=system_tpl)])
            with self.assertRaises(ConflictError) as sys_err:
                await service.delete_template(system_tpl.id)
            self.assertEqual(sys_err.exception.code, "system_template_readonly")

            # 3) Incomplete export cannot be downloaded
            session.execute = AsyncMock(
                side_effect=[
                    _FakeResult(single=queued_export),
                    _FakeResult(single="Hook Clip"),
                ]
            )
            with self.assertRaises(ConflictError) as dl_err:
                await service.prepare_video_download(eid, range_header=None)
            self.assertEqual(dl_err.exception.code, "export_not_ready")

            # 4) Approved clip creates ExportJob + ProcessingJob + enqueues ARQ job
            approved_clip = SimpleNamespace(
                id=cid,
                workspace_id=wid,
                project_id=pid,
                video_id=vid,
                start_ms=0,
                end_ms=15000,
                review_status="approved",
                title_hint="Approved Hook",
            )
            session.execute = AsyncMock(
                side_effect=[
                    _FakeResult(single=approved_clip),
                    _FakeResult(single=video),
                    _FakeResult(single=None),  # no active export
                ]
            )
            res = await service.trigger_export(
                cid,
                TriggerExportRequest(burn_subtitles=False, export_srt_sidecar=False),
            )
            self.assertEqual(res.clip_id, cid)
            self.assertEqual(res.status.value, "queued")
            dispatcher.enqueue_render_export.assert_awaited_once()
            processing_add = session_operations.index(("add", "ProcessingJob"))
            flush_position = session_operations.index(("flush", None))
            export_add = session_operations.index(("add", "ExportJob"))
            self.assertLess(processing_add, flush_position)
            self.assertLess(flush_position, export_add)

            # Subtitle lookup is scoped through the owning project, not a nonexistent transcript workspace column.
            transcript = SimpleNamespace(id=uuid.uuid4(), language="en")
            session.execute = AsyncMock(
                side_effect=[
                    _FakeResult(single=None),
                    _FakeResult(single=transcript),
                    _FakeResult(items=[]),
                ]
            )
            track = await service._get_or_create_track_row(approved_clip, wid)
            self.assertEqual(track.source_transcript_id, transcript.id)
            self.assertEqual(track.project_id, pid)
