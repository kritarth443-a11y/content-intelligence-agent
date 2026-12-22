from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
import uuid

from app.api.v1.schemas import (
    JobRetryRequest,
    ProcessingJobResponse,
    VideoAssetResponse,
    VideoAssetsSummaryResponse,
    VideoMetadataResponse,
    VideoResponse,
)
from app.core.exceptions import ConflictError
from app.domain.ingestion import PipelineJobStatus, VideoAssetKind, VideoStatus
from app.domain.validation import is_retryable_job_error
from app.infrastructure.storage.base import StorageBackend
from app.services.video_service import VideoService

_HAS_PYDANTIC_SETTINGS = importlib.util.find_spec("pydantic_settings") is not None


def test_job_event_lookup_preserves_authenticated_tenant_context() -> None:
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "services"
        / "video_service.py"
    ).read_text(encoding="utf-8")
    method = source[source.index("async def list_job_events("):]
    assert "tenant=self._tenant" in method
    assert "resolve_workspace_ids()" in method


def test_processing_job_schema_supports_worker_error_message_column() -> None:
    from pathlib import Path

    api_root = Path(__file__).resolve().parents[1]
    migration = (api_root / "alembic" / "versions" / "0002_phase3_ingestion_tables.py").read_text(
        encoding="utf-8"
    )
    model = (
        api_root / "app" / "infrastructure" / "db" / "models.py"
    ).read_text(encoding="utf-8")
    assert 'sa.Column("error_message", sa.Text(), nullable=True)' in migration
    assert "error_message: Mapped[str | None]" in model


class _FakeScalarResult:
    def __init__(self, items: list[object], single: object = None) -> None:
        self._items = items
        self._single = single

    def scalar_one_or_none(self) -> object:
        return self._single

    def scalars(self) -> _FakeScalarResult:
        return self

    def all(self) -> list[object]:
        return self._items


class Phase4ApiSchemaAndAssetTests(unittest.IsolatedAsyncioTestCase):
    def test_is_retryable_job_error_classifies_permanent_vs_transient_codes(self) -> None:
        self.assertTrue(is_retryable_job_error(None))
        self.assertTrue(is_retryable_job_error("ffmpeg_timeout"))
        self.assertTrue(is_retryable_job_error("insufficient_disk_space"))
        self.assertFalse(is_retryable_job_error("corrupt_media"))
        self.assertFalse(is_retryable_job_error("unsupported_codec"))
        self.assertFalse(is_retryable_job_error("duration_exceeded"))
        self.assertFalse(is_retryable_job_error("missing_audio_stream"))

    def test_pydantic_v2_asset_and_retry_schemas(self) -> None:
        now = datetime.now(timezone.utc)
        vid_id = uuid.uuid4()
        meta = VideoMetadataResponse(
            duration_ms=15000,
            width=1920,
            height=1080,
            fps=30.0,
            aspect_ratio="16:9",
            video_codec="h264",
            audio_codec="aac",
            bitrate_kbps=1800,
            has_audio=True,
            audio_channels=2,
            audio_sample_rate=48000,
        )
        asset = VideoAssetResponse(
            id=uuid.uuid4(),
            asset_kind=VideoAssetKind.AUDIO,
            storage_key=f"videos/{uuid.uuid4()}/{vid_id}/audio.wav",
            mime_type="audio/wav",
            file_size_bytes=480000,
            sha256="a" * 64,
            created_at=now,
        )
        summary = VideoAssetsSummaryResponse(
            video_id=vid_id,
            video_status=VideoStatus.COMPLETED,
            has_audio=True,
            missing_audio=False,
            audio_asset_ready=True,
            metadata=meta,
            assets=[asset],
        )
        self.assertTrue(summary.audio_asset_ready)
        self.assertFalse(summary.missing_audio)

        video_res = VideoResponse(
            id=vid_id,
            project_id=uuid.uuid4(),
            original_filename="demo.mp4",
            content_type="video/mp4",
            extension=".mp4",
            file_size_bytes=1024,
            sha256="b" * 64,
            status=VideoStatus.COMPLETED,
            storage_key="videos/p/v/source.mp4",
            metadata=meta,
            assets=[asset],
            has_audio_asset=True,
            audio_asset_ready=True,
            missing_audio=False,
            created_at=now,
            updated_at=now,
        )
        self.assertTrue(video_res.has_audio_asset)

        req_default = JobRetryRequest()
        self.assertFalse(req_default.force)
        req_forced = JobRetryRequest(force=True)
        self.assertTrue(req_forced.force)

        job_res = ProcessingJobResponse(
            id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            video_id=vid_id,
            job_type="probe_metadata",
            arq_job_id=None,
            status=PipelineJobStatus.FAILED,
            stage="failed",
            percent=35,
            attempt=1,
            max_attempts=3,
            error_code="corrupt_media",
            error_detail="moov atom missing",
            retryable=False,
            started_at=now,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )
        self.assertFalse(job_res.retryable)

    async def test_video_service_get_video_assets_handles_ready_and_missing_audio(self) -> None:
        now = datetime.now(timezone.utc)
        proj_id = uuid.uuid4()
        vid_id = uuid.uuid4()
        ws = SimpleNamespace(id=uuid.uuid4())
        silent_video = SimpleNamespace(
            id=vid_id,
            project_id=proj_id,
            original_filename="silent.mp4",
            content_type="video/mp4",
            extension=".mp4",
            file_size_bytes=2048,
            sha256="c" * 64,
            status="completed",
            storage_key=f"videos/{proj_id}/{vid_id}/source.mp4",
            duration_ms=8000,
            width=1280,
            height=720,
            fps=30.0,
            aspect_ratio="16:9",
            video_codec="h264",
            audio_codec=None,
            bitrate_kbps=900,
            has_audio=False,
            audio_channels=0,
            audio_sample_rate=None,
            error_message=None,
            created_at=now,
            updated_at=now,
        )

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult([], single=silent_video),
                _FakeScalarResult([], single=None),
            ]
        )
        mock_storage = AsyncMock(spec=StorageBackend)

        service = VideoService(mock_session, mock_storage)
        with patch(
            "app.services.video_service.ProjectService.get_or_create_dev_context",
            new=AsyncMock(return_value=(SimpleNamespace(id=uuid.uuid4()), ws)),
        ):
            summary = await service.get_video_assets(vid_id)

        self.assertEqual(summary.video_id, vid_id)
        self.assertFalse(summary.has_audio)
        self.assertTrue(summary.missing_audio)
        self.assertFalse(summary.audio_asset_ready)
        self.assertEqual(summary.assets, [])


@unittest.skipUnless(_HAS_PYDANTIC_SETTINGS, "pydantic_settings not installed on host")
class UploadRetrySafeguardTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_job_blocks_permanent_error_without_force(self) -> None:
        from app.core.config import Settings
        from app.services.upload_service import UploadService

        job = SimpleNamespace(
            id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            video_id=uuid.uuid4(),
            job_type="probe_metadata",
            arq_job_id=None,
            status="failed",
            stage="failed",
            percent=35,
            attempt=1,
            max_attempts=3,
            error_code="corrupt_media",
            error_detail="moov atom missing",
        )
        mock_session = AsyncMock()
        mock_storage = AsyncMock(spec=StorageBackend)
        mock_dispatcher = AsyncMock()
        settings = Settings(env="test")
        service = UploadService(mock_session, mock_storage, mock_dispatcher, settings)

        with patch.object(service, "_require_owned_job", new=AsyncMock(return_value=job)):
            with self.assertRaises(ConflictError) as ctx:
                await service.retry_job(job.id, force=False)
        self.assertEqual(ctx.exception.code, "non_retryable_job_error")

    async def test_retry_job_dispatches_clip_discovery_with_fresh_arq_id(self) -> None:
        from app.core.config import Settings
        from app.domain.jobs import DiscoverClipsJobPayload
        from app.infrastructure.db.models import ClipRun
        from app.services.upload_service import UploadService

        now = datetime.now(timezone.utc)
        job_id = uuid.uuid4()
        video_id = uuid.uuid4()
        project_id = uuid.uuid4()
        workspace_id = uuid.uuid4()
        clip_run_id = uuid.uuid4()
        transcript_id = uuid.uuid4()
        analysis_id = uuid.uuid4()
        job = SimpleNamespace(
            id=job_id,
            project_id=project_id,
            video_id=video_id,
            job_type="discover_clips",
            arq_job_id=str(job_id),
            status="failed",
            stage="failed",
            percent=55,
            attempt=2,
            max_attempts=3,
            error_code="transient_provider_error",
            error_detail="provider temporarily unavailable",
            error_message="provider temporarily unavailable",
            started_at=now,
            completed_at=now,
            created_at=now,
            updated_at=now,
        )
        video = SimpleNamespace(
            id=video_id,
            project_id=project_id,
            storage_key="videos/project/video/source.mp4",
            status="completed",
            error_message=None,
        )
        clip_run = ClipRun(
            id=clip_run_id,
            workspace_id=workspace_id,
            project_id=project_id,
            video_id=video_id,
            transcript_id=transcript_id,
            analysis_id=analysis_id,
            target_min_duration_ms=5000,
            target_max_duration_ms=15000,
            max_candidates=7,
            status="failed",
            error_code="transient_provider_error",
            error_message="provider temporarily unavailable",
        )
        project = SimpleNamespace(id=project_id, workspace_id=workspace_id)
        session = AsyncMock()
        session.add = Mock()
        session.execute = AsyncMock(
            side_effect=[
                _FakeScalarResult([], single=project),
                _FakeScalarResult(
                    [
                        {
                            "clip_run_id": str(clip_run_id),
                            "transcript_id": str(transcript_id),
                            "analysis_id": str(analysis_id),
                        }
                    ]
                ),
                _FakeScalarResult([], single=clip_run),
                _FakeScalarResult([]),
            ]
        )
        dispatcher = AsyncMock()
        dispatcher.enqueue_discover_clips.return_value = SimpleNamespace(
            job_id=f"{job_id}-attempt-3"
        )
        service = UploadService(
            session,
            AsyncMock(spec=StorageBackend),
            dispatcher,
            Settings(env="test"),
        )

        with (
            patch.object(service, "_require_owned_job", new=AsyncMock(return_value=job)),
            patch.object(service, "_require_owned_video", new=AsyncMock(return_value=video)),
        ):
            response = await service.retry_job(job_id)

        dispatcher.enqueue_discover_clips.assert_awaited_once()
        dispatcher.enqueue_probe_metadata.assert_not_awaited()
        payload = dispatcher.enqueue_discover_clips.await_args.args[0]
        self.assertIsInstance(payload, DiscoverClipsJobPayload)
        self.assertEqual(payload.clip_run_id, clip_run_id)
        self.assertEqual(payload.target_min_duration_ms, 5000)
        self.assertEqual(payload.target_max_duration_ms, 15000)
        self.assertEqual(payload.max_candidates, 7)
        self.assertEqual(
            dispatcher.enqueue_discover_clips.await_args.kwargs["queue_job_id"],
            f"{job_id}-attempt-3",
        )
        self.assertEqual(response.status, PipelineJobStatus.QUEUED)
        self.assertEqual(job.attempt, 3)
        self.assertEqual(clip_run.status, "queued")
        self.assertIsNone(clip_run.error_code)
        self.assertEqual(video.status, "completed")

    async def test_arq_dispatcher_uses_retry_specific_custom_job_id(self) -> None:
        from app.domain.jobs import DiscoverClipsJobPayload
        from app.infrastructure.queue.arq_client import ArqJobDispatcher

        payload = DiscoverClipsJobPayload(
            job_id=uuid.uuid4(),
            clip_run_id=uuid.uuid4(),
            transcript_id=uuid.uuid4(),
            video_id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            workspace_id=uuid.uuid4(),
        )
        retry_queue_id = f"{payload.job_id}-attempt-2"
        pool = AsyncMock()
        pool.enqueue_job.return_value = SimpleNamespace(job_id=retry_queue_id)
        queue_manager = SimpleNamespace(get_pool=AsyncMock(return_value=pool))
        dispatcher = ArqJobDispatcher(queue_manager)

        dispatched = await dispatcher.enqueue_discover_clips(
            payload, queue_job_id=retry_queue_id
        )

        pool.enqueue_job.assert_awaited_once_with(
            "discover_video_clips",
            payload.model_dump(mode="json"),
            _job_id=retry_queue_id,
        )
        self.assertEqual(dispatched.job_id, retry_queue_id)


if __name__ == "__main__":
    unittest.main()
