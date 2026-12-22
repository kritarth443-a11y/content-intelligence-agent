from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class TenantOwnershipError(RuntimeError):
    """Raised when a worker payload references a missing, deleted, or cross-tenant resource."""


async def verify_video_workspace_ownership(
    session: AsyncSession,
    *,
    video_id: uuid.UUID,
    project_id: uuid.UUID,
    expected_workspace_id: uuid.UUID | None,
) -> uuid.UUID:
    """Verify video belongs to project and non-deleted workspace matching expected_workspace_id."""
    row = (
        await session.execute(
            text(
                """
                SELECT p.workspace_id, w.deleted_at
                FROM videos v
                JOIN projects p ON v.project_id = p.id
                JOIN workspaces w ON p.workspace_id = w.id
                WHERE v.id = :vid AND v.project_id = :pid
                """
            ),
            {"vid": video_id, "pid": project_id},
        )
    ).first()
    if row is None:
        raise TenantOwnershipError(
            f"Video {video_id} / project {project_id} ownership record not found."
        )
    actual_wid = uuid.UUID(str(row[0]))
    if row[1] is not None:
        raise TenantOwnershipError(
            f"Workspace {actual_wid} has been deleted; aborting background task."
        )
    if expected_workspace_id is not None and actual_wid != expected_workspace_id:
        raise TenantOwnershipError(
            f"Workspace mismatch: payload {expected_workspace_id} != DB {actual_wid}."
        )
    return actual_wid
