from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import get_auth_service
from app.api.deps_auth import get_current_session_record, get_current_user
from app.api.v1.auth_schemas import (
    ChangePasswordRequest,
    DeleteAccountRequest,
    GenericMessageResponse,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.core.config import Settings, get_settings
from app.infrastructure.db.models import AuthSession, User
from app.security.tokens import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, mask_ip_prefix
from app.services.auth_service import AuthService

router = APIRouter(prefix="/users", tags=["users"])


@router.patch("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
async def update_my_profile(
    payload: UpdateProfileRequest,
    request: Request,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> UserProfileResponse:
    ip_prefix = mask_ip_prefix(request.client.host if request.client else "")
    return await service.update_profile(user, payload, ip_prefix=ip_prefix)


@router.post("/me/change-password", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def change_my_password(
    payload: ChangePasswordRequest,
    request: Request,
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> GenericMessageResponse:
    auth_session, _ = resolved
    ip_prefix = mask_ip_prefix(request.client.host if request.client else "")
    await service.change_password(
        user=user,
        current_session_id=auth_session.id if auth_session else None,
        req=payload,
        ip_prefix=ip_prefix,
    )
    return GenericMessageResponse(
        message="Password changed successfully. Other sessions have been signed out."
    )


@router.delete("/me", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def delete_my_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> GenericMessageResponse:
    ip_prefix = mask_ip_prefix(request.client.host if request.client else "")
    await service.delete_account(user=user, req=payload, ip_prefix=ip_prefix)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", secure=settings.effective_cookie_secure, samesite="lax")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", secure=settings.effective_cookie_secure, samesite="lax")
    return GenericMessageResponse(message="Account deleted and active sessions revoked.")
