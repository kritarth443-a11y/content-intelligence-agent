from __future__ import annotations

from pathlib import PurePosixPath
import re
import uuid

from app.infrastructure.storage.base import InvalidStorageKeyError

ALLOWED_VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".mkv", ".webm"})
ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
ALLOWED_STORAGE_EXTENSIONS: frozenset[str] = (
    ALLOWED_VIDEO_EXTENSIONS | ALLOWED_IMAGE_EXTENSIONS | frozenset({".srt", ".wav"})
)
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def normalize_video_extension(extension: str) -> str:
    ext = extension.strip().lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise InvalidStorageKeyError(
            f"Unsupported video extension {extension!r}. Allowed: {sorted(ALLOWED_VIDEO_EXTENSIONS)}"
        )
    return ext


def validate_storage_key(
    key: str,
    *,
    allowed_extensions: frozenset[str] = ALLOWED_STORAGE_EXTENSIONS,
) -> str:
    """Validate that a storage key is strictly relative, POSIX-formatted, and traversal-free."""
    if not key or "\x00" in key:
        raise InvalidStorageKeyError("Storage key must be non-empty and free of null bytes.")
    if "\\" in key or key.startswith("/"):
        raise InvalidStorageKeyError("Storage key must use relative POSIX paths without leading slashes or backslashes.")
    if re.match(r"^[A-Za-z]:", key):
        raise InvalidStorageKeyError("Storage key must not include a Windows drive prefix.")

    posix = PurePosixPath(key)
    parts = posix.parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise InvalidStorageKeyError(f"Unsafe path segment in storage key: {key!r}")
    for part in parts:
        if not _SAFE_SEGMENT_RE.match(part):
            raise InvalidStorageKeyError(f"Disallowed characters in storage key segment: {part!r}")

    ext = posix.suffix.lower()
    if ext not in allowed_extensions:
        raise InvalidStorageKeyError(f"Disallowed file extension in storage key: {ext!r}")
    return posix.as_posix()


def generate_video_storage_key(
    project_id: uuid.UUID,
    video_id: uuid.UUID,
    extension: str,
    *,
    workspace_id: uuid.UUID | None = None,
) -> str:
    ext = normalize_video_extension(extension)
    if workspace_id is not None:
        return validate_storage_key(
            f"workspaces/{workspace_id}/videos/{project_id}/{video_id}/source{ext}",
            allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
        )
    return validate_storage_key(
        f"videos/{project_id}/{video_id}/source{ext}",
        allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
    )


def generate_staging_storage_key(
    project_id: uuid.UUID,
    upload_id: uuid.UUID,
    extension: str,
    *,
    workspace_id: uuid.UUID | None = None,
) -> str:
    ext = normalize_video_extension(extension)
    if workspace_id is not None:
        return validate_storage_key(
            f"workspaces/{workspace_id}/staging/{project_id}/{upload_id}/upload{ext}",
            allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
        )
    return validate_storage_key(
        f"staging/{project_id}/{upload_id}/upload{ext}",
        allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
    )


def generate_brand_asset_storage_key(
    workspace_id: uuid.UUID, asset_id: uuid.UUID, extension: str
) -> str:
    ext = extension.strip().lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    allowed = ALLOWED_VIDEO_EXTENSIONS | ALLOWED_IMAGE_EXTENSIONS
    if ext not in allowed:
        raise InvalidStorageKeyError(
            f"Unsupported brand asset extension {extension!r}. Allowed: {sorted(allowed)}"
        )
    return validate_storage_key(
        f"workspaces/{workspace_id}/brand-assets/{asset_id}/asset{ext}",
        allowed_extensions=allowed,
    )


def generate_subtitle_storage_key(
    workspace_id: uuid.UUID, clip_id: uuid.UUID, track_id: uuid.UUID
) -> str:
    return validate_storage_key(
        f"workspaces/{workspace_id}/subtitles/{clip_id}/{track_id}.srt",
        allowed_extensions=ALLOWED_STORAGE_EXTENSIONS,
    )


def generate_export_video_storage_key(
    workspace_id: uuid.UUID, export_job_id: uuid.UUID, extension: str
) -> str:
    ext = normalize_video_extension(extension)
    return validate_storage_key(
        f"workspaces/{workspace_id}/exports/{export_job_id}/export{ext}",
        allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
    )


def generate_export_srt_storage_key(workspace_id: uuid.UUID, export_job_id: uuid.UUID) -> str:
    return validate_storage_key(
        f"workspaces/{workspace_id}/exports/{export_job_id}/subtitles.srt",
        allowed_extensions=ALLOWED_STORAGE_EXTENSIONS,
    )


def generate_style_reference_storage_key(
    workspace_id: uuid.UUID,
    blueprint_id: uuid.UUID,
    reference_id: uuid.UUID,
    extension: str,
) -> str:
    ext = normalize_video_extension(extension)
    return validate_storage_key(
        f"workspaces/{workspace_id}/style-references/{blueprint_id}/{reference_id}{ext}",
        allowed_extensions=ALLOWED_VIDEO_EXTENSIONS,
    )
