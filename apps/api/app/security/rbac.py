from __future__ import annotations

from enum import StrEnum
import re

from app.domain.ingestion import WorkspaceRole


class Permission(StrEnum):
    PROJECT_READ = "project.read"
    PROJECT_WRITE = "project.write"
    PROJECT_DELETE = "project.delete"
    MEDIA_READ = "media.read"
    UPLOAD_WRITE = "upload.write"
    JOB_TRIGGER = "job.trigger"
    CLIP_REVIEW = "clip.review"
    PUBLISHING_EDIT = "publishing.edit"
    SUBTITLE_EDIT = "subtitle.edit"
    EXPORT_READ = "export.read"
    EXPORT_DELETE = "export.delete"
    BRAND_MANAGE = "brand.manage"
    TEMPLATE_MANAGE = "template.manage"
    MEMBER_READ = "member.read"
    MEMBER_INVITE = "member.invite"
    MEMBER_MANAGE_NON_OWNER = "member.manage_non_owner"
    MEMBER_MANAGE_ADMIN = "member.manage_admin"
    AUDIT_READ = "audit.read"
    WORKSPACE_UPDATE = "workspace.update"
    WORKSPACE_DELETE = "workspace.delete"
    OWNERSHIP_TRANSFER = "ownership.transfer"
    BILLING_MANAGE = "billing.manage"
    USAGE_READ = "usage.read"


_VIEWER_PERMS: frozenset[Permission] = frozenset(
    {
        Permission.PROJECT_READ,
        Permission.MEDIA_READ,
        Permission.EXPORT_READ,
        Permission.MEMBER_READ,
        Permission.USAGE_READ,
    }
)

_EDITOR_PERMS: frozenset[Permission] = _VIEWER_PERMS | frozenset(
    {
        Permission.PROJECT_WRITE,
        Permission.UPLOAD_WRITE,
        Permission.JOB_TRIGGER,
        Permission.CLIP_REVIEW,
        Permission.PUBLISHING_EDIT,
        Permission.SUBTITLE_EDIT,
    }
)

_ADMIN_PERMS: frozenset[Permission] = _EDITOR_PERMS | frozenset(
    {
        Permission.PROJECT_DELETE,
        Permission.EXPORT_DELETE,
        Permission.BRAND_MANAGE,
        Permission.TEMPLATE_MANAGE,
        Permission.MEMBER_INVITE,
        Permission.MEMBER_MANAGE_NON_OWNER,
        Permission.AUDIT_READ,
    }
)

_OWNER_PERMS: frozenset[Permission] = _ADMIN_PERMS | frozenset(
    {
        Permission.WORKSPACE_UPDATE,
        Permission.WORKSPACE_DELETE,
        Permission.MEMBER_MANAGE_ADMIN,
        Permission.OWNERSHIP_TRANSFER,
        Permission.BILLING_MANAGE,
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    WorkspaceRole.VIEWER.value: _VIEWER_PERMS,
    WorkspaceRole.EDITOR.value: _EDITOR_PERMS,
    WorkspaceRole.ADMIN.value: _ADMIN_PERMS,
    WorkspaceRole.OWNER.value: _OWNER_PERMS,
}


def has_permission(role: str | None, permission: Permission) -> bool:
    """Fail-closed RBAC lookup: unknown or empty roles always return False."""
    if not role:
        return False
    perms = ROLE_PERMISSIONS.get(role.strip().lower())
    if perms is None:
        return False
    return permission in perms


def list_permissions_for_role(role: str | None) -> list[str]:
    if not role:
        return []
    perms = ROLE_PERMISSIONS.get(role.strip().lower())
    if perms is None:
        return []
    return sorted(p.value for p in perms)


def ensure_not_last_owner(
    *,
    target_current_role: str,
    target_new_role: str | None,
    owner_count: int,
) -> None:
    """Raise ValueError when removing or demoting the sole remaining workspace owner."""
    if target_current_role == WorkspaceRole.OWNER.value and target_new_role != WorkspaceRole.OWNER.value:
        if owner_count <= 1:
            raise ValueError(
                "Cannot remove or demote the sole remaining workspace owner. Transfer ownership first."
            )


def can_modify_member(
    *,
    actor_role: str,
    target_current_role: str,
    target_new_role: str | None,
    is_self: bool,
) -> tuple[bool, str | None]:
    """Enforce role hierarchy checks on role updates and member removals."""
    if is_self and target_new_role is None:
        return True, None
    if actor_role == WorkspaceRole.OWNER.value:
        return True, None
    if actor_role == WorkspaceRole.ADMIN.value:
        if target_current_role in {WorkspaceRole.OWNER.value, WorkspaceRole.ADMIN.value}:
            return False, "Admins cannot modify or remove owners or fellow admins."
        if target_new_role in {WorkspaceRole.OWNER.value, WorkspaceRole.ADMIN.value}:
            return False, "Only workspace owners can promote members to admin or owner."
        return True, None
    return False, "Insufficient permissions to manage workspace members."


_CTL_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_next_redirect(raw_next: str | None, *, default: str = "/dashboard") -> str:
    """Allow ONLY single-leading-slash relative paths to prevent open-redirect attacks."""
    if not raw_next:
        return default
    candidate = raw_next.strip()
    if not candidate or _CTL_RE.search(candidate):
        return default
    if "\\" in candidate:
        return default
    if not candidate.startswith("/") or candidate.startswith("//"):
        return default
    if ":" in candidate.split("?", 1)[0].split("#", 1)[0]:
        return default
    return candidate
