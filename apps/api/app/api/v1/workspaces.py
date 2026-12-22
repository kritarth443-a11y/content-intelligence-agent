from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import get_auth_service
from app.api.deps_auth import (
    get_current_session_record,
    get_current_user,
    get_rate_limiter,
    require_permission,
)
from app.api.v1.auth_schemas import (
    AcceptInvitationRequest,
    CreateInvitationRequest,
    CreateWorkspaceRequest,
    DeleteWorkspaceRequest,
    SecurityAuditLogListResponse,
    TransferOwnershipRequest,
    UpdateMemberRoleRequest,
    UpdateWorkspaceRequest,
    WorkspaceInvitationListResponse,
    WorkspaceInvitationResponse,
    WorkspaceMemberListResponse,
    WorkspaceMemberResponse,
    WorkspaceSummaryResponse,
    WorkspaceUsageResponse,
)
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import AuthSession, User
from app.security.rate_limit import RateLimiter
from app.security.rbac import Permission
from app.security.tokens import mask_ip_prefix
from app.services.auth_service import AuthService

router = APIRouter(tags=["workspaces"])


def _ip(request: Request) -> str:
    return mask_ip_prefix(request.client.host if request.client else "")


@router.get("/workspaces", response_model=list[WorkspaceSummaryResponse], status_code=status.HTTP_200_OK)
async def list_my_workspaces(
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> list[WorkspaceSummaryResponse]:
    return await service.list_workspaces(user.id)


@router.post("/workspaces", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: CreateWorkspaceRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceSummaryResponse:
    return await service.create_workspace(
        user_id=user.id, req=payload, ip_prefix=_ip(request)
    )


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_200_OK)
async def get_workspace(
    workspace_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceSummaryResponse:
    return await service.get_workspace_summary(tenant=tenant, workspace_id=workspace_id)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_200_OK)
async def update_workspace(
    workspace_id: uuid.UUID,
    payload: UpdateWorkspaceRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.WORKSPACE_UPDATE)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceSummaryResponse:
    return await service.update_workspace(
        tenant=tenant, workspace_id=workspace_id, req=payload, ip_prefix=_ip(request)
    )


@router.post("/workspaces/{workspace_id}/switch", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_200_OK)
async def switch_workspace(
    workspace_id: uuid.UUID,
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceSummaryResponse:
    auth_session, _ = resolved
    return await service.switch_workspace(
        user_id=user.id, auth_session=auth_session, workspace_id=workspace_id
    )


@router.delete("/workspaces/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: uuid.UUID,
    payload: DeleteWorkspaceRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.WORKSPACE_DELETE)),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.delete_workspace(
        tenant=tenant, workspace_id=workspace_id, req=payload, ip_prefix=_ip(request)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/workspaces/{workspace_id}/members", response_model=WorkspaceMemberListResponse, status_code=status.HTTP_200_OK)
async def list_workspace_members(
    workspace_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_READ)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceMemberListResponse:
    return await service.list_members(tenant=tenant, workspace_id=workspace_id)


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=WorkspaceMemberResponse, status_code=status.HTTP_200_OK)
async def update_workspace_member_role(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_MANAGE_NON_OWNER)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceMemberResponse:
    return await service.update_member_role(
        tenant=tenant,
        workspace_id=workspace_id,
        target_user_id=user_id,
        req=payload,
        ip_prefix=_ip(request),
    )


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_workspace_member(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_READ)),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.remove_member(
        tenant=tenant,
        workspace_id=workspace_id,
        target_user_id=user_id,
        ip_prefix=_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/workspaces/{workspace_id}/transfer-ownership", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_200_OK)
async def transfer_workspace_ownership(
    workspace_id: uuid.UUID,
    payload: TransferOwnershipRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.OWNERSHIP_TRANSFER)),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceSummaryResponse:
    return await service.transfer_ownership(
        tenant=tenant,
        user=user,
        workspace_id=workspace_id,
        req=payload,
        ip_prefix=_ip(request),
    )


@router.get("/workspaces/{workspace_id}/invitations", response_model=WorkspaceInvitationListResponse, status_code=status.HTTP_200_OK)
async def list_workspace_invitations(
    workspace_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_INVITE)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceInvitationListResponse:
    return await service.list_invitations(tenant=tenant, workspace_id=workspace_id)


@router.post("/workspaces/{workspace_id}/invitations", response_model=WorkspaceInvitationResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace_invitation(
    workspace_id: uuid.UUID,
    payload: CreateInvitationRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_INVITE)),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceInvitationResponse:
    return await service.create_invitation(
        tenant=tenant,
        inviter=user,
        workspace_id=workspace_id,
        req=payload,
        ip_prefix=_ip(request),
    )


@router.delete("/workspaces/{workspace_id}/invitations/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_workspace_invitation(
    workspace_id: uuid.UUID,
    invite_id: uuid.UUID,
    request: Request,
    tenant: TenantContext = Depends(require_permission(Permission.MEMBER_INVITE)),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.revoke_invitation(
        tenant=tenant,
        workspace_id=workspace_id,
        invite_id=invite_id,
        ip_prefix=_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invitations/accept", response_model=WorkspaceSummaryResponse, status_code=status.HTTP_200_OK)
async def accept_workspace_invitation(
    payload: AcceptInvitationRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> WorkspaceSummaryResponse:
    await limiter.check_and_record(f"invite-accept:{user.id}", limit=15, window_seconds=900)
    return await service.accept_invitation(
        user=user, raw_token=payload.token, ip_prefix=_ip(request)
    )


@router.get("/workspaces/{workspace_id}/usage", response_model=WorkspaceUsageResponse, status_code=status.HTTP_200_OK)
async def get_workspace_usage(
    workspace_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: AuthService = Depends(get_auth_service),
) -> WorkspaceUsageResponse:
    return await service.get_workspace_usage(tenant=tenant, workspace_id=workspace_id)


@router.get("/workspaces/{workspace_id}/audit-logs", response_model=SecurityAuditLogListResponse, status_code=status.HTTP_200_OK)
async def list_workspace_audit_logs(
    workspace_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: AuthService = Depends(get_auth_service),
) -> SecurityAuditLogListResponse:
    return await service.list_audit_logs(
        tenant=tenant, workspace_id=workspace_id, limit=limit, offset=offset
    )
