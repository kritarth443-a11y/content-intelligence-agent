from __future__ import annotations

import logging
from pathlib import Path
import shutil
from typing import Any
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.security.tenant_storage import workspace_storage_prefix

logger = logging.getLogger(__name__)


class CleanupWorkspaceStoragePayload(BaseModel):
    workspace_id: uuid.UUID
    storage_prefix: str = Field(min_length=1, max_length=128)
    actor_user_id: uuid.UUID | None = None


async def cleanup_deleted_workspace_storage(
    ctx: dict[str, Any], raw_payload: dict[str, Any]
) -> dict[str, Any]:
    """Idempotently delete confined `workspaces/{workspace_id}/` files for a soft-deleted workspace."""
    payload = CleanupWorkspaceStoragePayload.model_validate(raw_payload)
    expected_prefix = workspace_storage_prefix(payload.workspace_id)
    if payload.storage_prefix != expected_prefix:
        raise ValueError(
            f"Refusing workspace cleanup for mismatched prefix {payload.storage_prefix!r}."
        )

    session_factory: async_sessionmaker[AsyncSession] = ctx["db_session_factory"]
    async with session_factory() as session:
        row = (
            await session.execute(
                text("SELECT deleted_at FROM workspaces WHERE id = :wid"),
                {"wid": payload.workspace_id},
            )
        ).first()
        if row is None or row[0] is None:
            return {
                "status": "skipped_active_or_missing",
                "workspace_id": str(payload.workspace_id),
            }

    storage_root = Path(str(ctx.get("storage_root", "./storage"))).resolve()
    target_dir = (storage_root / "workspaces" / str(payload.workspace_id)).resolve()
    if not target_dir.is_relative_to(storage_root) or target_dir == storage_root:
        raise ValueError("Resolved workspace cleanup directory escapes storage root.")

    removed = False
    if target_dir.exists() and target_dir.is_dir():
        shutil.rmtree(target_dir, ignore_errors=False)
        removed = True

    logger.info(
        "Workspace storage cleanup completed",
        extra={
            "extra_fields": {
                "workspace_id": str(payload.workspace_id),
                "removed": removed,
            }
        },
    )
    return {"status": "cleaned", "workspace_id": str(payload.workspace_id), "removed": removed}
