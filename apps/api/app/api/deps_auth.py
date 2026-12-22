from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
import uuid

from fastapi import Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.domain.ingestion import WorkspaceRole
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    AuthSession,
    User,
    Workspace,
    WorkspaceMember,
)
from app.security.rate_limit import InMemorySlidingWindowRateLimiter, RateLimiter
from app.security.rbac import Permission, has_permission
from app.security.tokens import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    hash_token,
    verify_csrf_double_submit,
    verify_request_origin,
)
from app.services.billing import BillingProvider, NoOpBillingProvider
from app.services.email import (
    ConsoleRedactedEmailProvider,
    EmailProvider,
    InMemoryEmailProvider,
    SMTPEmailProvider,
)

_UNSAFE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_GLOBAL_RATE_LIMITER = InMemorySlidingWindowRateLimiter()


def assert_auth_config_safe_for_env(settings: Settings) -> None:
    """Defense-in-depth runtime startup guard preventing dev auth bypass in production."""
    if settings.env == "production" and (
        settings.auth_mode == "dev_bypass" or settings.allow_dev_auth_bypass
    ):
        raise RuntimeError(
            "FATAL: AUTH_MODE=dev_bypass or ALLOW_DEV_AUTH_BYPASS=true is prohibited in production."
        )
    if settings.auth_mode == "dev_bypass" and (
        settings.env != "development" or not settings.allow_dev_auth_bypass
    ):
        raise RuntimeError(
            "AUTH_MODE=dev_bypass requires ENV=development and explicit ALLOW_DEV_AUTH_BYPASS=true."
        )


def get_rate_limiter() -> RateLimiter:
    return _GLOBAL_RATE_LIMITER


def get_email_provider(settings: Settings = Depends(get_settings)) -> EmailProvider:
    if settings.email_provider == "memory":
        return InMemoryEmailProvider()
    if settings.email_provider == "smtp" and settings.smtp_host:
        return SMTPEmailProvider(
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password,
            from_address=settings.smtp_from_address,
            use_tls=settings.smtp_use_tls,
        )
    return ConsoleRedactedEmailProvider(
        debug_local_outbox=settings.debug_local_outbox,
        env=settings.env,
    )


def get_billing_provider(settings: Settings = Depends(get_settings)) -> BillingProvider:
    # Phase 10 ships with honest NoOpBillingProvider until payment provider credentials are wired.
    return NoOpBillingProvider()


async def _get_db_session_for_auth(request: Request) -> AsyncIterator[AsyncSession]:
    from app.api.deps import get_db_manager

    db_manager = get_db_manager(request)
    async for session in db_manager.session():
        yield session


async def get_current_session_record(
    request: Request,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(_get_db_session_for_auth),
) -> tuple[AuthSession | None, User | None]:
    """Validate opaque session cookie against hashed DB AuthSession + CSRF checks."""
    assert_auth_config_safe_for_env(settings)

    raw_session = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_session:
        if (
            settings.auth_mode == "dev_bypass"
            and settings.env == "development"
            and settings.allow_dev_auth_bypass
        ):
            return None, None
        raise AppError(
            code="unauthorized",
            message="Authentication is required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    token_digest = hash_token(raw_session)
    now = datetime.now(timezone.utc)
    auth_session = (
        await session.execute(
            select(AuthSession).where(
                AuthSession.token_hash == token_digest,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
        )
    ).scalar_one_or_none()
    if auth_session is None:
        raise AppError(
            code="unauthorized",
            message="Session expired or invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if request.method.upper() in _UNSAFE_HTTP_METHODS:
        if not verify_request_origin(
            origin_header=request.headers.get("Origin"),
            referer_header=request.headers.get("Referer"),
            allowed_origins=settings.cors_origins,
        ):
            raise AppError(
                code="csrf_origin_rejected",
                message="Request origin is not permitted.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
        header_csrf = request.headers.get("X-CSRF-Token")
        if not verify_csrf_double_submit(
            cookie_csrf=cookie_csrf,
            header_csrf=header_csrf,
            session_csrf_hash=auth_session.csrf_token_hash,
        ):
            raise AppError(
                code="csrf_validation_failed",
                message="Missing or invalid CSRF token.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    user = (
        await session.execute(
            select(User).where(
                User.id == auth_session.user_id,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise AppError(
            code="unauthorized",
            message="Account is inactive or unavailable.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    return auth_session, user


async def get_current_user(
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    session: AsyncSession = Depends(_get_db_session_for_auth),
    settings: Settings = Depends(get_settings),
) -> User:
    _, user = resolved
    if user is not None:
        return user
    if (
        settings.auth_mode == "dev_bypass"
        and settings.env == "development"
        and settings.allow_dev_auth_bypass
    ):
        from app.services.project_service import ProjectService

        dev_user, _ = await ProjectService(session, None).get_or_create_dev_context()  # type: ignore[arg-type]
        return dev_user
    raise AppError(
        code="unauthorized",
        message="Authentication is required.",
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


async def get_current_tenant(
    resolved: tuple[AuthSession | None, User | None] = Depends(get_current_session_record),
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-Id"),
    session: AsyncSession = Depends(_get_db_session_for_auth),
    settings: Settings = Depends(get_settings),
) -> TenantContext:
    """Resolve verified workspace membership strictly from authenticated session user."""
    auth_session, user = resolved

    if (
        auth_session is None
        and user is None
        and settings.auth_mode == "dev_bypass"
        and settings.env == "development"
        and settings.allow_dev_auth_bypass
    ):
        from app.services.project_service import ProjectService

        dev_user, dev_ws = await ProjectService(session, None).get_or_create_dev_context()  # type: ignore[arg-type]
        return TenantContext(
            user_id=dev_user.id,
            workspace_id=dev_ws.id,
            role=WorkspaceRole.OWNER.value,
            session_id=None,
            email=dev_user.email,
            full_name=dev_user.full_name or dev_user.display_name,
            is_email_verified=dev_user.is_email_verified,
            is_dev_bypass=True,
            workspace_name=dev_ws.name,
            workspace_slug=dev_ws.slug,
        )

    assert user is not None
    requested_wid: uuid.UUID | None = None
    if x_workspace_id:
        try:
            requested_wid = uuid.UUID(x_workspace_id.strip())
        except ValueError as exc:
            raise AppError(
                code="invalid_workspace_header",
                message="Invalid X-Workspace-Id header.",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
    elif auth_session is not None and auth_session.active_workspace_id is not None:
        requested_wid = auth_session.active_workspace_id

    if requested_wid is not None:
        row = (
            await session.execute(
                select(WorkspaceMember, Workspace)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .where(
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.workspace_id == requested_wid,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise AppError(
                code="workspace_not_found",
                message="Workspace not found or access denied.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        member, workspace = row
    else:
        row = (
            await session.execute(
                select(WorkspaceMember, Workspace)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .where(
                    WorkspaceMember.user_id == user.id,
                    Workspace.deleted_at.is_(None),
                )
                .order_by(Workspace.is_personal.desc(), Workspace.created_at.asc())
                .limit(1)
            )
        ).first()
        if row is None:
            raise AppError(
                code="workspace_not_found",
                message="No active workspace membership found for user.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        member, workspace = row

    return TenantContext(
        user_id=user.id,
        workspace_id=workspace.id,
        role=member.role,
        session_id=auth_session.id if auth_session else None,
        email=user.email,
        full_name=user.full_name or user.display_name,
        is_email_verified=user.is_email_verified,
        is_dev_bypass=False,
        workspace_name=workspace.name,
        workspace_slug=workspace.slug,
    )


def require_permission(permission: Permission) -> Callable[..., TenantContext]:
    """Dependency enforcing fail-closed workspace role permission."""

    async def _guard(
        tenant: TenantContext = Depends(get_current_tenant),
    ) -> TenantContext:
        if not has_permission(tenant.role, permission):
            raise AppError(
                code="forbidden",
                message=f"Insufficient workspace permissions ({permission.value} required).",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return tenant

    return _guard
