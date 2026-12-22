from __future__ import annotations

from dataclasses import dataclass
import uuid


@dataclass(frozen=True, slots=True)
class TenantContext:
    """Resolved authenticated user + verified workspace membership context."""

    user_id: uuid.UUID
    workspace_id: uuid.UUID
    role: str
    session_id: uuid.UUID | None = None
    email: str = ""
    full_name: str = ""
    is_email_verified: bool = False
    is_dev_bypass: bool = False
    workspace_name: str = ""
    workspace_slug: str = ""
