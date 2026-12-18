from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
import uuid

import pytest

from app.infrastructure.db.base import Base
import app.infrastructure.db.models  # noqa: F401
from app.infrastructure.storage import (
    InvalidStorageKeyError,
    LocalStorageBackend,
    S3StorageBackend,
    S3StorageConfig,
    StorageConfigurationError,
    StorageNotFoundError,
    generate_video_storage_key,
    validate_storage_key,
)


def test_phase3_models_registered_in_metadata() -> None:
    expected_tables = {
        "users",
        "workspaces",
        "projects",
        "videos",
        "video_assets",
        "processing_jobs",
        "job_events",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))

    videos = Base.metadata.tables["videos"]
    fk_targets = {fk.column.table.name for fk in videos.foreign_keys}
    assert "projects" in fk_targets
    assert "uq_videos_project_sha256" in {c.name for c in videos.constraints}


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "../secret.mp4",
        "videos/../secret.mp4",
        "/etc/passwd.mp4",
        "videos\\abc\\source.mp4",
        "C:videos/source.mp4",
        "videos/bad\x00name.mp4",
        "videos/proj/vid/source.exe",
    ],
)
def test_storage_key_rejects_traversal_and_invalid_extensions(bad_key: str) -> None:
    with pytest.raises(InvalidStorageKeyError):
        validate_storage_key(bad_key)


def test_generate_video_storage_key_is_uuid_scoped() -> None:
    project_id = uuid.uuid4()
    video_id = uuid.uuid4()
    key = generate_video_storage_key(project_id, video_id, "MOV")
    assert key == f"videos/{project_id}/{video_id}/source.mov"


@pytest.mark.asyncio
async def test_local_storage_crud_lifecycle_and_temp_cleanup(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path / "storage")
    key = generate_video_storage_key(uuid.uuid4(), uuid.uuid4(), ".mp4")

    async def _chunks() -> AsyncIterator[bytes]:
        yield b"\x00\x00\x00\x18ftyp"
        yield b"mp42payload"

    meta = await backend.put_stream(key, _chunks(), content_type="video/mp4")
    assert meta.size_bytes == 19
    assert meta.sha256 is not None
    assert await backend.exists(key) is True

    fetched = await backend.get_metadata(key)
    assert fetched.size_bytes == 19

    collected = bytearray()
    async for chunk in backend.open_read(key, chunk_size=5):
        collected.extend(chunk)
    assert bytes(collected) == b"\x00\x00\x00\x18ftypmp42payload"

    staged = await backend.stage_to_local_file(key, tmp_path / "work" / "copy.mp4")
    assert staged.read_bytes() == bytes(collected)

    await backend.delete(key)
    assert await backend.exists(key) is False

    with pytest.raises(StorageNotFoundError):
        await backend.get_metadata(key)

    assert list((backend.root / ".tmp").iterdir()) == []


@pytest.mark.asyncio
async def test_local_storage_cleans_part_file_on_stream_failure(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path / "storage")
    key = generate_video_storage_key(uuid.uuid4(), uuid.uuid4(), ".webm")

    async def _failing_stream() -> AsyncIterator[bytes]:
        yield b"\x1a\x45\xdf\xa3"
        raise RuntimeError("client disconnected")

    with pytest.raises(RuntimeError, match="client disconnected"):
        await backend.put_stream(key, _failing_stream())

    assert await backend.exists(key) is False
    assert list((backend.root / ".tmp").iterdir()) == []


def test_s3_storage_config_requires_credentials() -> None:
    with pytest.raises(StorageConfigurationError):
        S3StorageBackend(S3StorageConfig(bucket="", access_key_id=None, secret_access_key=None))

    backend = S3StorageBackend(
        S3StorageConfig(
            bucket="cia-media",
            endpoint_url="https://example.r2.cloudflarestorage.com",
            access_key_id="placeholder_id",
            secret_access_key="placeholder_secret",
        )
    )
    assert backend.config.bucket == "cia-media"
