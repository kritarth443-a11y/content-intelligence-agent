from __future__ import annotations

import ast
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import AsyncMock
import uuid

from app.api.v1.schemas import (
    TranscribeRequest,
    TranscriptDetailResponse,
    TranscriptSegmentResponse,
    TranscriptTriggerResponse,
)
from app.domain.ingestion import PipelineJobStatus, TranscriptStatus
from app.domain.jobs import TranscribeAudioJobPayload
from app.domain.transcript_export import (
    ExportableSegment,
    escape_like_pattern,
    format_srt_timestamp,
    sanitize_download_filename,
    serialize_transcript_json,
    serialize_transcript_srt,
    serialize_transcript_txt,
)

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


class Phase5ApiUnitAndRouteTests(unittest.TestCase):
    def test_no_worker_imports_anywhere_in_apps_api(self) -> None:
        api_root = Path(__file__).resolve().parents[1] / "app"
        for py_file in api_root.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith("apps.worker"),
                        f"Forbidden apps.worker import in {py_file}: {node.module}",
                    )
                    self.assertFalse(
                        node.module.startswith("app.transcription"),
                        f"Forbidden worker transcription import in {py_file}: {node.module}",
                    )

    def test_escape_like_pattern_and_filename_sanitization(self) -> None:
        self.assertEqual(escape_like_pattern("100%_test\\path"), "100\\%\\_test\\\\path")

        vid = uuid.UUID("11111111-2222-3333-4444-555555555555")
        unsafe_name = 'evil\r\nContent-Type: text/html; ../../"bad file" (final).mp4'
        safe = sanitize_download_filename(unsafe_name, vid, "srt")
        self.assertNotIn("\r", safe)
        self.assertNotIn("\n", safe)
        self.assertNotIn('"', safe)
        self.assertNotIn("/", safe)
        self.assertTrue(safe.endswith("-11111111.srt"))

        blank_safe = sanitize_download_filename("   ", vid, "txt")
        self.assertEqual(blank_safe, "transcript-11111111.txt")

    def test_export_serializers_support_multihour_and_utf8(self) -> None:
        self.assertEqual(format_srt_timestamp(3_661_500), "01:01:01,500")
        segments = [
            ExportableSegment(
                segment_index=0,
                start_ms=1_500,
                end_ms=4_000,
                text="Café lighting — 日本語テスト 🎥",
                language="en",
                confidence=0.92,
                speaker_label="Host",
            ),
            ExportableSegment(
                segment_index=1,
                start_ms=3_661_500,
                end_ms=3_664_000,
                text="Second hour conclusion.",
                language="en",
            ),
        ]
        srt = serialize_transcript_srt(segments)
        self.assertIn("1\n00:00:01,500 --> 00:00:04,000\nCafé lighting — 日本語テスト 🎥", srt)
        self.assertIn("2\n01:01:01,500 --> 01:01:04,000\nSecond hour conclusion.", srt)

        txt = serialize_transcript_txt(segments)
        self.assertIn("[00:00:01,500] Host: Café lighting — 日本語テスト 🎥", txt)

        raw_json = serialize_transcript_json(
            transcript_id=uuid.uuid4(),
            video_id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            provider="faster_whisper",
            model_name="base",
            language="en",
            language_probability=0.95,
            status="completed",
            duration_ms=3_664_000,
            segment_count=2,
            word_count=8,
            warnings=[],
            limitation_note="Single-track audio.",
            segments=segments,
        )
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["segments"][0]["text"], "Café lighting — 日本語テスト 🎥")

    def test_transcript_schemas_and_payload_validation(self) -> None:
        payload = TranscribeAudioJobPayload(
            job_id=uuid.uuid4(),
            transcript_id=uuid.uuid4(),
            video_id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            audio_storage_key="videos/p/v/audio.wav",
            language_hint="en",
        )
        self.assertEqual(payload.language_hint, "en")
        req = TranscribeRequest(language_hint="es", vad_filter=False)
        self.assertFalse(req.vad_filter)

    @unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings not installed on host; runs in Docker API container")
    def test_transcript_routes_trigger_query_pagination_and_export(self) -> None:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from app.api.deps import get_transcript_service
        from app.api.deps_auth import get_current_tenant
        from app.api.v1.router import api_v1_router
        from app.core.exceptions import register_exception_handlers
        from app.domain.ingestion import WorkspaceRole
        from app.domain.tenant import TenantContext

        now = datetime.now(timezone.utc)
        proj_id = uuid.uuid4()
        vid_id = uuid.uuid4()
        tr_id = uuid.uuid4()
        job_id = uuid.uuid4()

        mock_service = AsyncMock()
        mock_service.trigger_transcription = AsyncMock(
            return_value=TranscriptTriggerResponse(
                transcript_id=tr_id,
                video_id=vid_id,
                project_id=proj_id,
                job_id=job_id,
                arq_job_id=str(job_id),
                status=TranscriptStatus.QUEUED,
                job_status=PipelineJobStatus.QUEUED,
                already_active=False,
            )
        )
        mock_service.get_transcript = AsyncMock(
            return_value=TranscriptDetailResponse(
                id=tr_id,
                project_id=proj_id,
                video_id=vid_id,
                audio_asset_id=uuid.uuid4(),
                provider="faster_whisper",
                model_name="base",
                language="en",
                language_probability=0.96,
                status=TranscriptStatus.COMPLETED,
                duration_ms=10_000,
                segment_count=1,
                word_count=5,
                warnings=[],
                limitation_note="Single audio track.",
                created_at=now,
                updated_at=now,
                segments=[
                    TranscriptSegmentResponse(
                        id=uuid.uuid4(),
                        segment_index=0,
                        start_ms=500,
                        end_ms=3500,
                        text="Testing escape 100%_match",
                        language="en",
                        confidence=0.91,
                    )
                ],
                total_segments=1,
                limit=25,
                offset=0,
            )
        )
        mock_service.export_transcript = AsyncMock(
            return_value=(
                "1\n00:00:00,500 --> 00:00:03,500\nTesting UTF-8 café\n",
                "application/x-subrip; charset=utf-8",
                "studio-take-11111111.srt",
            )
        )

        test_app = FastAPI()
        register_exception_handlers(test_app)
        test_app.include_router(api_v1_router)
        test_app.dependency_overrides[get_transcript_service] = lambda: mock_service
        test_app.dependency_overrides[get_current_tenant] = lambda: TenantContext(
            user_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
            role=WorkspaceRole.OWNER.value,
            email="owner@example.com",
            full_name="Owner User",
            is_email_verified=True,
        )

        client = TestClient(test_app)

        post_res = client.post(f"/api/v1/videos/{vid_id}/transcribe", json={"language_hint": "en"})
        self.assertEqual(post_res.status_code, 202)
        self.assertEqual(post_res.json()["job_id"], str(job_id))

        get_res = client.get(f"/api/v1/videos/{vid_id}/transcript?q=100%25_match&limit=25&offset=0")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["language"], "en")
        self.assertEqual(get_res.json()["total_segments"], 1)

        bad_page = client.get(f"/api/v1/videos/{vid_id}/transcript?limit=999")
        self.assertEqual(bad_page.status_code, 422)

        exp_res = client.get(f"/api/v1/videos/{vid_id}/transcript/export?format=srt")
        self.assertEqual(exp_res.status_code, 200)
        self.assertEqual(exp_res.headers["content-type"], "application/x-subrip; charset=utf-8")
        self.assertEqual(
            exp_res.headers["content-disposition"],
            'attachment; filename="studio-take-11111111.srt"',
        )
        self.assertIn("café", exp_res.content.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
