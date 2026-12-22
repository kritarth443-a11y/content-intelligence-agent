from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel, Field, field_validator

from app.domain.ingestion import InvitationStatus, WorkspaceRole


def _validate_https_avatar_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not cleaned.startswith("https://"):
        raise ValueError("Avatar URL must use https:// scheme.")
    return cleaned


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    workspace_name: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class VerifyEmailConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    avatar_url: str | None = Field(default=None, max_length=512)

    @field_validator("avatar_url")
    @classmethod
    def _check_avatar(cls, value: str | None) -> str | None:
        return _validate_https_avatar_url(value)


class DeleteAccountRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    confirmation_phrase: str = Field(min_length=1, max_length=32)


class AuthSessionResponse(BaseModel):
    id: uuid.UUID
    active_workspace_id: uuid.UUID | None = None
    user_agent: str
    ip_prefix: str
    is_current: bool = False
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime


class AuthSessionListResponse(BaseModel):
    total: int = 0
    items: list[AuthSessionResponse] = Field(default_factory=list)


class WorkspaceSummaryResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: WorkspaceRole
    plan_code: str
    is_personal: bool
    owner_user_id: uuid.UUID
    created_at: datetime


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    timezone: str
    is_active: bool
    is_email_verified: bool
    last_login_at: datetime | None = None
    created_at: datetime


class AuthMeResponse(BaseModel):
    user: UserProfileResponse
    active_workspace: WorkspaceSummaryResponse | None = None
    role: WorkspaceRole | None = None
    permissions: list[str] = Field(default_factory=list)
    workspaces: list[WorkspaceSummaryResponse] = Field(default_factory=list)
    csrf_token: str | None = None


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class UpdateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class DeleteWorkspaceRequest(BaseModel):
    confirmation_name: str = Field(min_length=1, max_length=160)


class WorkspaceMemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: WorkspaceRole
    joined_at: datetime


class WorkspaceMemberListResponse(BaseModel):
    workspace_id: uuid.UUID
    total: int = 0
    items: list[WorkspaceMemberResponse] = Field(default_factory=list)


class UpdateMemberRoleRequest(BaseModel):
    role: WorkspaceRole


class TransferOwnershipRequest(BaseModel):
    new_owner_user_id: uuid.UUID
    current_password: str = Field(min_length=1, max_length=128)


class CreateInvitationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: WorkspaceRole = WorkspaceRole.EDITOR


class WorkspaceInvitationResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    email: str
    role: WorkspaceRole
    status: InvitationStatus
    invited_by_user_id: uuid.UUID
    expires_at: datetime
    created_at: datetime


class WorkspaceInvitationListResponse(BaseModel):
    workspace_id: uuid.UUID
    total: int = 0
    items: list[WorkspaceInvitationResponse] = Field(default_factory=list)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class PlanDefinitionResponse(BaseModel):
    code: str
    name: str
    description: str
    is_public: bool
    max_workspaces: int
    max_members_per_workspace: int
    max_video_duration_seconds: int
    max_monthly_videos: int
    max_storage_bytes: int
    max_monthly_exports: int
    max_monthly_llm_cost_usd: Decimal
    display_price_monthly_cents: int | None = None
    currency: str | None = None


class PlanListResponse(BaseModel):
    pricing_note: str
    items: list[PlanDefinitionResponse] = Field(default_factory=list)


class WorkspaceUsageResponse(BaseModel):
    workspace_id: uuid.UUID
    plan: PlanDefinitionResponse
    subscription_status: str
    billing_provider: str
    billing_configured: bool
    period_key: str
    videos_uploaded: int
    processing_jobs_started: int
    exports_rendered: int
    storage_bytes_used: int
    llm_cost_usd_used: Decimal
    members_count: int
    owned_workspaces_count: int


class BillingSessionRequest(BaseModel):
    plan_code: str | None = Field(default=None, max_length=32)
    return_url: str | None = Field(default=None, max_length=512)


class SecurityAuditLogResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID | None = None
    actor_user_id: uuid.UUID | None = None
    action: str
    target_type: str
    target_id: str
    metadata: dict[str, object] = Field(default_factory=dict)
    ip_prefix: str
    created_at: datetime


class SecurityAuditLogListResponse(BaseModel):
    workspace_id: uuid.UUID
    total: int = 0
    items: list[SecurityAuditLogResponse] = Field(default_factory=list)


class GenericMessageResponse(BaseModel):
    message: str
