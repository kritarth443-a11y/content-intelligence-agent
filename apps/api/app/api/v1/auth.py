from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import get_auth_service
from app.api.deps_auth import get_current_session_record, get_current_user, get_rate_limiter
from app.api.v1.auth_schemas import (
    AuthMeResponse,
    AuthSessionListResponse,
    ForgotPasswordRequest,
    GenericMessageResponse,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyEmailConfirmRequest,
)
from app.core.config import Settings, get_settings
from app.infrastructure.db.models import AuthSession, User
from app.security.rate_limit import RateLimiter
from app.security.tokens import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    build_csrf_cookie_kwargs,
    build_session_cookie_kwargs,
    mask_ip_prefix,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_ip_prefix(request: Request) -> str:
    host = request.client.host if request.client else ""
    return mask_ip_prefix(host)


def _set_auth_cookies(
    response: Response,
    *,
    raw_session: str,
    raw_csrf: str,
    settings: Settings,
) -> None:
    secure = settings.effective_cookie_secure
    ttl = settings.session_ttl_seconds
    response.set_cookie(
        **build_session_cookie_kwargs(raw_token=raw_session, max_age_seconds=ttl, secure=secure)
    )
    response.set_cookie(
        **build_csrf_cookie_kwargs(raw_csrf_token=raw_csrf, max_age_seconds=ttl, secure=secure)
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", secure=settings.effective_cookie_secure, samesite="lax")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", secure=settings.effective_cookie_secure, samesite="lax")


@router.post("/register", response_model=AuthMeResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> AuthMeResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"register:{ip_prefix}", limit=10, window_seconds=3600)
    me, raw_session, raw_csrf = await service.register(
        payload,
        user_agent=request.headers.get("User-Agent", ""),
        ip_prefix=ip_prefix,
    )
    _set_auth_cookies(response, raw_session=raw_session, raw_csrf=raw_csrf, settings=settings)
    return me


@router.post("/login", response_model=AuthMeResponse, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> AuthMeResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"login:{ip_prefix}", limit=20, window_seconds=300)
    me, raw_session, raw_csrf = await service.login(
        payload,
        user_agent=request.headers.get("User-Agent", ""),
        ip_prefix=ip_prefix,
    )
    _set_auth_cookies(response, raw_session=raw_session, raw_csrf=raw_csrf, settings=settings)
    return me


@router.post("/logout", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def logout(
    request: Request,
    response: Response,
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> GenericMessageResponse:
    auth_session, _ = resolved
    await service.logout(auth_session, ip_prefix=_client_ip_prefix(request))
    _clear_auth_cookies(response, settings)
    return GenericMessageResponse(message="Signed out successfully.")


@router.post("/logout-all", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def logout_all(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> GenericMessageResponse:
    await service.logout_all(user.id, ip_prefix=_client_ip_prefix(request))
    _clear_auth_cookies(response, settings)
    return GenericMessageResponse(message="Signed out of all active sessions.")


@router.get("/me", response_model=AuthMeResponse, status_code=status.HTTP_200_OK)
async def get_me(
    request: Request,
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> AuthMeResponse:
    auth_session, _ = resolved
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    return await service.build_me_response(
        user=user,
        active_workspace_id=auth_session.active_workspace_id if auth_session else None,
        csrf_token=csrf_cookie,
    )


@router.get("/sessions", response_model=AuthSessionListResponse, status_code=status.HTTP_200_OK)
async def list_sessions(
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> AuthSessionListResponse:
    auth_session, _ = resolved
    return await service.list_sessions(
        user_id=user.id,
        current_session_id=auth_session.id if auth_session else None,
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    await service.revoke_session(
        user_id=user.id, session_id=session_id, ip_prefix=_client_ip_prefix(request)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/verify-email/request", response_model=GenericMessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_email_verification(
    request: Request,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> GenericMessageResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"verify-req:{user.id}", limit=5, window_seconds=900)
    await service.request_email_verification(user, ip_prefix=ip_prefix)
    return GenericMessageResponse(
        message="If your email is not yet verified, a verification email has been queued."
    )


@router.post("/verify-email/confirm", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def confirm_email_verification(
    payload: VerifyEmailConfirmRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> GenericMessageResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"verify-confirm:{ip_prefix}", limit=20, window_seconds=300)
    await service.confirm_email_verification(payload.token, ip_prefix=ip_prefix)
    return GenericMessageResponse(message="Email verified successfully.")


@router.post("/forgot-password", response_model=GenericMessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> GenericMessageResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"forgot:{ip_prefix}", limit=10, window_seconds=900)
    await service.forgot_password(payload, ip_prefix=ip_prefix)
    return GenericMessageResponse(
        message="If an account matches that email address, password reset instructions have been sent."
    )


@router.post("/reset-password", response_model=GenericMessageResponse, status_code=status.HTTP_200_OK)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    limiter: RateLimiter = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
) -> GenericMessageResponse:
    ip_prefix = _client_ip_prefix(request)
    await limiter.check_and_record(f"reset:{ip_prefix}", limit=10, window_seconds=900)
    await service.reset_password(payload, ip_prefix=ip_prefix)
    _clear_auth_cookies(response, settings)
    return GenericMessageResponse(
        message="Password updated successfully. All active sessions have been signed out."
    )
