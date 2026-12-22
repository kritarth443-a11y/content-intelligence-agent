from __future__ import annotations

from pathlib import PurePosixPath
import re
import uuid


class TenantStorageError(ValueError):
    """Raised when a worker job encounters a traversal or cross-tenant storage key."""


_SAFE_PART_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_LEGACY_SHARED_ROOTS = frozenset({"videos", "staging", "exports", "subtitles", "brand-assets"})


def workspace_storage_prefix(workspace_id: uuid.UUID | str) -> str:
    ws_uuid = uuid.UUID(str(workspace_id))
    return f"workspaces/{ws_uuid}/"


def assert_storage_key_belongs_to_workspace(
    key: str,
    workspace_id: uuid.UUID | str,
    *,
    allow_legacy_prefixes: bool = False,
) -> str:
    ws_uuid = uuid.UUID(str(workspace_id))
    if not key or "\x00" in key:
        raise TenantStorageError("Storage key must be non-empty and free of null bytes.")
    if "\\" in key or key.startswith("/"):
        raise TenantStorageError("Storage key must use relative POSIX paths without leading slashes.")
    if re.match(r"^[A-Za-z]:", key) or "://" in key:
        raise TenantStorageError("Storage key must not include drive letters or URL schemes.")

    posix = PurePosixPath(key)
    parts = list(posix.parts)
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise TenantStorageError(f"Unsafe path segment in storage key: {key!r}")
    for part in parts:
        if not _SAFE_PART_RE.match(part):
            raise TenantStorageError(f"Disallowed characters in storage key segment: {part!r}")

    normalized = posix.as_posix()
    if parts[0] == "workspaces":
        if len(parts) < 3 or parts[1] != str(ws_uuid):
            raise TenantStorageError(
                f"Storage key {key!r} belongs to another workspace (expected {ws_uuid})."
            )
        return normalized

    if allow_legacy_prefixes and parts[0] in _LEGACY_SHARED_ROOTS:
        return normalized

    raise TenantStorageError(
        f"Storage key must reside under 'workspaces/{ws_uuid}/'; got {key!r}."
    )
