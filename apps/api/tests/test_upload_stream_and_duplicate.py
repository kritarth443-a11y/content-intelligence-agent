from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import uuid

import pytest

from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, PayloadTooLargeError
from app.domain.ingestion import PipelineJobStatus, VideoStatus
from app.domain.jobs import DispatchedJob, JobDispatcher, JobState, PingJobPayload, ProbeMetadataJobPayload
from app.infrastructure.db.models import ProcessingJob, Project, User, Video, Workspace
from app.infrastructure.storage import LocalStorageBackend
from app.services.upload_service import UploadService


class _ScalarResult:
    def __init__(self, value: object) -> None:
        self._value = value

    def scalar_one_or_none(self) -> object:
        return self._value


class _FakeSession:
    def __init__(self, project: Project, video: Video | None = None, duplicate: Video | None = None) -> None:
        self.project = project
        self.video = video
        self.duplicate = duplicate
        self.added: list[object] = []
        self.commits = 0

    async def execute(self, stmt: object) -> _ScalarResult:
        sql_text = str(stmt)
        if "FROM users" in sql_text:
            return _ScalarResult(User(id=self.project.owner_id, email="dev@local.workspace", display_name="Dev"))
        if "FROM workspaces" in sql_text:
            return _ScalarResult(
                Workspace(id=self.project.workspace_id, owner_id=self.project.owner_id, name="WS", slug="local-dev-workspace")
            )
        if "FROM videos" in sql_text and "videos.sha256 =" in sql_text:
            return _ScalarResult(self.duplicate)
        if "FROM videos" in sql_text:
            return _ScalarResult(self.video)
        if "FROM projects" in sql_text:
            return _ScalarResult(self.project)
        return _ScalarResult(None)

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def add_all(self, objs: list[object]) -> None:
        self.added.extend(objs)

    async def flush(self) -> None:
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                setattr(obj, "id", uuid.uuid4())

    async def commit(self) -> None:
        self.commits += 1


class _FakeDispatcher(JobDispatcher):
    def __init__(self) -> None:
        self.probe_calls: list[ProbeMetadataJobPayload] = []

    async def enqueue_ping(self, payload: PingJobPayload) -> DispatchedJob:
        return DispatchedJob(job_id="ping", job_name="ping_job", state=JobState.PENDING, enqueued_at=datetime.now(timezone.utc))

    async def enqueue_probe_metadata(self, payload: ProbeMetadataJobPayload) -> DispatchedJob:
        self.probe_calls.append(payload)
        return DispatchedJob(
            job_id=f"arq-{payload.job_id}",
            job_name="probe_video_metadata",
            state=JobState.PENDING,
            enqueued_at=datetime.now(timezone.utc),
        )


def _make_project() -> Project:
    return Project(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        title="Test Project",
        description="",
    )


@pytest.mark.asyncio
async def test_stream_upload_rejects_spoofed_magic_bytes_and_cleans_staging(tmp_path: Path) -> None:
    proj = _make_project()
    video = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="spoof.mp4",
        content_type="video/mp4",
        extension=".mp4",
        status=VideoStatus.UPLOADED.value,
        storage_key=f"staging/{proj.id}/{uuid.uuid4()}/upload.mp4",
    )
    storage = LocalStorageBackend(tmp_path / "storage")
    service = UploadService(
        session=_FakeSession(proj, video=video),  # type: ignore[arg-type]
        storage=storage,
        dispatcher=_FakeDispatcher(),
        settings=Settings(env="test", max_upload_bytes=4096),
    )

    async def _bad_chunks() -> AsyncIterator[bytes]:
        yield b"NOT_AN_MP4_HEADER_BYTES"

    with pytest.raises(AppError) as exc_info:
        await service.stream_upload(video.id, _bad_chunks())

    assert exc_info.value.code == "invalid_magic_bytes"
    assert await storage.exists(video.storage_key) is False  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_stream_upload_rejects_oversize_stream(tmp_path: Path) -> None:
    proj = _make_project()
    video = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="big.mp4",
        content_type="video/mp4",
        extension=".mp4",
        status=VideoStatus.UPLOADED.value,
        storage_key=f"staging/{proj.id}/{uuid.uuid4()}/upload.mp4",
    )
    storage = LocalStorageBackend(tmp_path / "storage")
    service = UploadService(
        session=_FakeSession(proj, video=video),  # type: ignore[arg-type]
        storage=storage,
        dispatcher=_FakeDispatcher(),
        settings=Settings(env="test", max_upload_bytes=1024),
    )

    async def _huge_chunks() -> AsyncIterator[bytes]:
        yield b"\x00\x00\x00\x18ftypisom" + b"a" * 2048

    with pytest.raises(PayloadTooLargeError):
        await service.stream_upload(video.id, _huge_chunks())

    assert await storage.exists(video.storage_key) is False  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_stream_upload_rejects_duplicate_sha256_before_unique_constraint(
    tmp_path: Path,
) -> None:
    proj = _make_project()
    staging_key = f"staging/{proj.id}/{uuid.uuid4()}/upload.mp4"
    content = b"\x00\x00\x00\x18ftypisom"
    duplicate = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="existing.mp4",
        content_type="video/mp4",
        extension=".mp4",
        sha256=hashlib.sha256(content).hexdigest(),
        status=VideoStatus.COMPLETED.value,
    )
    video = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="duplicate.mp4",
        content_type="video/mp4",
        extension=".mp4",
        status=VideoStatus.UPLOADED.value,
        storage_key=staging_key,
    )
    storage = LocalStorageBackend(tmp_path / "storage")
    service = UploadService(
        session=_FakeSession(proj, video=video, duplicate=duplicate),  # type: ignore[arg-type]
        storage=storage,
        dispatcher=_FakeDispatcher(),
        settings=Settings(env="test"),
    )

    async def _duplicate_chunks() -> AsyncIterator[bytes]:
        yield content

    with pytest.raises(ConflictError) as conflict_exc:
        await service.stream_upload(video.id, _duplicate_chunks())

    assert conflict_exc.value.code == "duplicate_video"
    assert video.status == VideoStatus.FAILED.value
    assert video.storage_key is None
    assert await storage.exists(staging_key) is False


@pytest.mark.asyncio
async def test_complete_upload_rejects_duplicate_sha256_and_enqueues_valid_video(tmp_path: Path) -> None:
    proj = _make_project()
    storage = LocalStorageBackend(tmp_path / "storage")
    staging_key = f"staging/{proj.id}/{uuid.uuid4()}/upload.mp4"

    async def _valid_chunks() -> AsyncIterator[bytes]:
        yield b"\x00\x00\x00\x18ftypisom"

    meta = await storage.put_stream(staging_key, _valid_chunks(), content_type="video/mp4")

    video = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="valid.mp4",
        content_type="video/mp4",
        extension=".mp4",
        file_size_bytes=meta.size_bytes,
        sha256=meta.sha256,
        status=VideoStatus.UPLOADED.value,
        storage_key=staging_key,
    )
    dup = Video(
        id=uuid.uuid4(),
        project_id=proj.id,
        original_filename="existing.mp4",
        content_type="video/mp4",
        extension=".mp4",
        file_size_bytes=meta.size_bytes,
        sha256=meta.sha256,
        status=VideoStatus.COMPLETED.value,
    )

    dup_service = UploadService(
        session=_FakeSession(proj, video=video, duplicate=dup),  # type: ignore[arg-type]
        storage=storage,
        dispatcher=_FakeDispatcher(),
        settings=Settings(env="test"),
    )
    with pytest.raises(ConflictError) as conflict_exc:
        await dup_service.complete_upload(video.id)
    assert conflict_exc.value.code == "duplicate_video"
    assert await storage.exists(staging_key) is False

    # Now re-stage and complete cleanly with no duplicate
    await storage.put_stream(staging_key, _valid_chunks(), content_type="video/mp4")
    video.status = VideoStatus.UPLOADED.value
    video.storage_key = staging_key
    dispatcher = _FakeDispatcher()
    ok_service = UploadService(
        session=_FakeSession(proj, video=video, duplicate=None),  # type: ignore[arg-type]
        storage=storage,
        dispatcher=dispatcher,
        settings=Settings(env="test"),
    )
    res = await ok_service.complete_upload(video.id)
    assert res.status == PipelineJobStatus.QUEUED
    assert len(dispatcher.probe_calls) == 1
    assert await storage.exists(res.storage_key) is True
    assert await storage.exists(staging_key) is False
