from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
import uuid

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth_schemas import (
    AuthMeResponse,
    AuthSessionListResponse,
    AuthSessionResponse,
    ChangePasswordRequest,
    CreateInvitationRequest,
    CreateWorkspaceRequest,
    DeleteAccountRequest,
    DeleteWorkspaceRequest,
    ForgotPasswordRequest,
    LoginRequest,
    PlanDefinitionResponse,
    PlanListResponse,
    RegisterRequest,
    ResetPasswordRequest,
    SecurityAuditLogListResponse,
    SecurityAuditLogResponse,
    TransferOwnershipRequest,
    UpdateMemberRoleRequest,
    UpdateProfileRequest,
    UpdateWorkspaceRequest,
    UserProfileResponse,
    WorkspaceInvitationListResponse,
    WorkspaceInvitationResponse,
    WorkspaceMemberListResponse,
    WorkspaceMemberResponse,
    WorkspaceSummaryResponse,
    WorkspaceUsageResponse,
)
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.domain.ingestion import (
    AuthTokenType,
    BillingProviderType,
    InvitationStatus,
    PlanCode,
    SubscriptionStatus,
    WorkspaceRole,
)
from app.domain.jobs import CleanupWorkspaceStorageJobPayload, JobDispatcher
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    AuthSession,
    AuthToken,
    PlanDefinition,
    SecurityAuditLog,
    UsageCounter,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
    WorkspaceSubscription,
)
from app.security.passwords import (
    PasswordPolicyError,
    dummy_verify_password,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.security.rbac import (
    can_modify_member,
    ensure_not_last_owner,
    list_permissions_for_role,
)
from app.security.tenant_storage import workspace_storage_prefix
from app.security.tokens import (
    generate_opaque_token,
    hash_token,
    normalize_email,
)
from app.services.billing import BillingProvider
from app.services.email import (
    EmailProvider,
    build_email_verification_message,
    build_password_reset_message,
    build_workspace_invitation_message,
)
from app.services.quotas import (
    DEFAULT_PLAN_CATALOG,
    QuotaService,
    current_period_key,
    resolve_plan_limits,
)

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")
_MAX_FAILED_LOGINS = 5
_LOCKOUT_MINUTES = 15


def _slugify(raw_name: str) -> str:
    base = _SLUG_CLEAN_RE.sub("-", raw_name.strip().lower()).strip("-")[:48] or "workspace"
    suffix = uuid.uuid4().hex[:6]
    return f"{base}-{suffix}"


class AuthService:
    """Orchestrates Phase 10 authentication, sessions, users, workspaces, RBAC, quotas & audits."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        email_provider: EmailProvider,
        billing_provider: BillingProvider,
        dispatcher: JobDispatcher | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._email = email_provider
        self._billing = billing_provider
        self._dispatcher = dispatcher
        self._quotas = QuotaService(session)

    async def _log_audit(
        self,
        *,
        action: str,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        target_type: str = "",
        target_id: str = "",
        metadata: dict[str, object] | None = None,
        ip_prefix: str = "",
    ) -> None:
        self._session.add(
            SecurityAuditLog(
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                action=action,
                target_type=target_type,
                target_id=target_id,
                metadata_json=metadata or {},
                ip_prefix=ip_prefix[:64],
            )
        )

    async def _ensure_plan_definitions(self) -> None:
        existing = set(
            (await self._session.execute(select(PlanDefinition.code))).scalars().all()
        )
        added = False
        for code, spec in DEFAULT_PLAN_CATALOG.items():
            if code in existing:
                continue
            self._session.add(
                PlanDefinition(
                    code=spec.code,
                    name=spec.name,
                    description=spec.description,
                    is_active=True,
                    is_public=True,
                    max_workspaces=spec.max_workspaces,
                    max_members_per_workspace=spec.max_members_per_workspace,
                    max_video_duration_seconds=spec.max_video_duration_seconds,
                    max_monthly_videos=spec.max_monthly_videos,
                    max_storage_bytes=spec.max_storage_bytes,
                    max_monthly_exports=spec.max_monthly_exports,
                    max_monthly_llm_cost_usd=spec.max_monthly_llm_cost_usd,
                    display_price_monthly_cents=spec.display_price_monthly_cents,
                    currency=spec.currency,
                )
            )
            added = True
        if added:
            await self._session.flush()

    async def _load_user_workspaces(self, user_id: uuid.UUID) -> list[WorkspaceSummaryResponse]:
        rows = (
            await self._session.execute(
                select(Workspace, WorkspaceMember.role)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .where(
                    WorkspaceMember.user_id == user_id,
                    Workspace.deleted_at.is_(None),
                )
                .order_by(Workspace.is_personal.desc(), Workspace.created_at.asc())
            )
        ).all()
        return [
            WorkspaceSummaryResponse(
                id=ws.id,
                name=ws.name,
                slug=ws.slug,
                role=WorkspaceRole(role),
                plan_code=ws.plan_code,
                is_personal=ws.is_personal,
                owner_user_id=ws.owner_user_id,
                created_at=ws.created_at,
            )
            for ws, role in rows
        ]

    @staticmethod
    def _to_user_profile(user: User) -> UserProfileResponse:
        return UserProfileResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name or user.display_name,
            avatar_url=user.avatar_url,
            timezone=user.timezone,
            is_active=user.is_active,
            is_email_verified=user.is_email_verified,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )

    async def build_me_response(
        self,
        *,
        user: User,
        active_workspace_id: uuid.UUID | None,
        csrf_token: str | None = None,
    ) -> AuthMeResponse:
        workspaces = await self._load_user_workspaces(user.id)
        active_ws = next(
            (w for w in workspaces if w.id == active_workspace_id),
            workspaces[0] if workspaces else None,
        )
        role = active_ws.role if active_ws else None
        perms = list_permissions_for_role(role.value if role else None)
        return AuthMeResponse(
            user=self._to_user_profile(user),
            active_workspace=active_ws,
            role=role,
            permissions=perms,
            workspaces=workspaces,
            csrf_token=csrf_token,
        )

    async def _create_session(
        self,
        *,
        user_id: uuid.UUID,
        active_workspace_id: uuid.UUID | None,
        user_agent: str,
        ip_prefix: str,
    ) -> tuple[AuthSession, str, str]:
        now = datetime.now(timezone.utc)
        raw_session = generate_opaque_token()
        raw_csrf = generate_opaque_token()
        row = AuthSession(
            user_id=user_id,
            active_workspace_id=active_workspace_id,
            token_hash=hash_token(raw_session),
            csrf_token_hash=hash_token(raw_csrf),
            user_agent=(user_agent or "")[:256],
            ip_prefix=(ip_prefix or "")[:64],
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(seconds=self._settings.session_ttl_seconds),
        )
        self._session.add(row)
        return row, raw_session, raw_csrf

    # ------------------------------------------------------------------
    # Authentication Endpoints
    # ------------------------------------------------------------------

    async def register(
        self,
        req: RegisterRequest,
        *,
        user_agent: str,
        ip_prefix: str,
    ) -> tuple[AuthMeResponse, str, str]:
        email = normalize_email(req.email)
        if "@" not in email or "." not in email.split("@", 1)[-1]:
            raise AppError(
                code="invalid_email",
                message="Provide a valid email address.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        try:
            validate_password_strength(req.password, email=email)
        except PasswordPolicyError as exc:
            raise AppError(
                code="weak_password",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        existing = (
            await self._session.execute(select(User.id).where(User.email == email))
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(
                code="email_already_registered",
                message="Unable to complete registration with that email address.",
            )

        await self._ensure_plan_definitions()
        now = datetime.now(timezone.utc)
        user_id = uuid.uuid4()
        ws_id = uuid.uuid4()
        clean_name = " ".join(req.full_name.strip().split())[:120]
        ws_name = (
            " ".join((req.workspace_name or "").strip().split())[:120]
            or f"{clean_name}'s Workspace"
        )

        user = User(
            id=user_id,
            email=email,
            display_name=clean_name,
            full_name=clean_name,
            password_hash=hash_password(req.password),
            timezone="UTC",
            is_active=True,
            is_email_verified=False,
            is_dev_placeholder=False,
            password_changed_at=now,
            last_login_at=now,
        )
        workspace = Workspace(
            id=ws_id,
            owner_id=user_id,
            owner_user_id=user_id,
            name=ws_name,
            slug=_slugify(ws_name),
            plan_code=PlanCode.FREE.value,
            storage_prefix=workspace_storage_prefix(ws_id),
            is_personal=True,
        )
        membership = WorkspaceMember(
            workspace_id=ws_id,
            user_id=user_id,
            role=WorkspaceRole.OWNER.value,
            joined_at=now,
        )
        subscription = WorkspaceSubscription(
            workspace_id=ws_id,
            plan_code=PlanCode.FREE.value,
            status=SubscriptionStatus.FREE.value,
            billing_provider=BillingProviderType.NONE.value,
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
        )

        raw_verify = generate_opaque_token()
        verify_token = AuthToken(
            user_id=user_id,
            token_type=AuthTokenType.EMAIL_VERIFICATION.value,
            token_hash=hash_token(raw_verify),
            target_email=email,
            expires_at=now + timedelta(minutes=60),
        )

        self._session.add(user)
        await self._session.flush()
        self._session.add(workspace)
        await self._session.flush()
        self._session.add_all([membership, subscription, verify_token])
        _, raw_session, raw_csrf = await self._create_session(
            user_id=user_id,
            active_workspace_id=ws_id,
            user_agent=user_agent,
            ip_prefix=ip_prefix,
        )
        await self._session.flush()
        await self._log_audit(
            action="auth.register",
            workspace_id=ws_id,
            actor_user_id=user_id,
            target_type="user",
            target_id=str(user_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        verify_url = f"{self._settings.app_base_url.rstrip('/')}/verify-email?token={raw_verify}"
        try:
            await self._email.send(
                build_email_verification_message(
                    to_email=email,
                    recipient_name=clean_name,
                    verification_url=verify_url,
                    ttl_minutes=60,
                )
            )
        except Exception:
            # Registration succeeds gracefully; user can trigger verification resend later.
            pass

        me = await self.build_me_response(
            user=user,
            active_workspace_id=ws_id,
            csrf_token=raw_csrf,
        )
        return me, raw_session, raw_csrf

    async def login(
        self,
        req: LoginRequest,
        *,
        user_agent: str,
        ip_prefix: str,
    ) -> tuple[AuthMeResponse, str, str]:
        email = normalize_email(req.email)
        now = datetime.now(timezone.utc)
        user = (
            await self._session.execute(
                select(User).where(
                    User.email == email,
                    User.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()

        if user is None or not user.is_active:
            dummy_verify_password(req.password)
            raise AppError(
                code="invalid_credentials",
                message="Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if user.locked_until is not None and user.locked_until > now:
            raise AppError(
                code="account_locked",
                message="Account temporarily locked after multiple failed sign-in attempts. Try again later.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        if not verify_password(req.password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= _MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=_LOCKOUT_MINUTES)
            await self._log_audit(
                action="auth.login_failed",
                actor_user_id=user.id,
                target_type="user",
                target_id=str(user.id),
                metadata={"attempts": user.failed_login_attempts},
                ip_prefix=ip_prefix,
            )
            await self._session.commit()
            raise AppError(
                code="invalid_credentials",
                message="Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now

        workspaces = await self._load_user_workspaces(user.id)
        default_ws_id = workspaces[0].id if workspaces else None
        _, raw_session, raw_csrf = await self._create_session(
            user_id=user.id,
            active_workspace_id=default_ws_id,
            user_agent=user_agent,
            ip_prefix=ip_prefix,
        )
        await self._log_audit(
            action="auth.login",
            workspace_id=default_ws_id,
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        me = await self.build_me_response(
            user=user,
            active_workspace_id=default_ws_id,
            csrf_token=raw_csrf,
        )
        return me, raw_session, raw_csrf

    async def logout(self, auth_session: AuthSession | None, *, ip_prefix: str) -> None:
        if auth_session is None:
            return
        now = datetime.now(timezone.utc)
        auth_session.revoked_at = now
        auth_session.revoked_reason = "user_logout"
        await self._log_audit(
            action="auth.logout",
            workspace_id=auth_session.active_workspace_id,
            actor_user_id=auth_session.user_id,
            target_type="auth_session",
            target_id=str(auth_session.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def logout_all(self, user_id: uuid.UUID, *, ip_prefix: str) -> None:
        now = datetime.now(timezone.utc)
        await self._session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="logout_all")
        )
        await self._log_audit(
            action="auth.logout_all",
            actor_user_id=user_id,
            target_type="user",
            target_id=str(user_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def list_sessions(
        self, *, user_id: uuid.UUID, current_session_id: uuid.UUID | None
    ) -> AuthSessionListResponse:
        now = datetime.now(timezone.utc)
        rows = (
            await self._session.execute(
                select(AuthSession)
                .where(
                    AuthSession.user_id == user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > now,
                )
                .order_by(AuthSession.last_seen_at.desc())
            )
        ).scalars().all()
        items = [
            AuthSessionResponse(
                id=s.id,
                active_workspace_id=s.active_workspace_id,
                user_agent=s.user_agent,
                ip_prefix=s.ip_prefix,
                is_current=bool(current_session_id and s.id == current_session_id),
                created_at=s.created_at,
                last_seen_at=s.last_seen_at,
                expires_at=s.expires_at,
            )
            for s in rows
        ]
        return AuthSessionListResponse(total=len(items), items=items)

    async def revoke_session(
        self, *, user_id: uuid.UUID, session_id: uuid.UUID, ip_prefix: str
    ) -> None:
        target = (
            await self._session.execute(
                select(AuthSession).where(
                    AuthSession.id == session_id,
                    AuthSession.user_id == user_id,
                    AuthSession.revoked_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if target is None:
            raise NotFoundError(code="session_not_found", message="Session not found.")
        target.revoked_at = datetime.now(timezone.utc)
        target.revoked_reason = "revoked_by_user"
        await self._log_audit(
            action="auth.session_revoked",
            actor_user_id=user_id,
            target_type="auth_session",
            target_id=str(session_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def request_email_verification(self, user: User, *, ip_prefix: str) -> None:
        if user.is_email_verified:
            return
        now = datetime.now(timezone.utc)
        await self._session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.token_type == AuthTokenType.EMAIL_VERIFICATION.value,
                AuthToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_verify = generate_opaque_token()
        self._session.add(
            AuthToken(
                user_id=user.id,
                token_type=AuthTokenType.EMAIL_VERIFICATION.value,
                token_hash=hash_token(raw_verify),
                target_email=user.email,
                expires_at=now + timedelta(minutes=60),
            )
        )
        await self._log_audit(
            action="auth.verification_requested",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        verify_url = f"{self._settings.app_base_url.rstrip('/')}/verify-email?token={raw_verify}"
        await self._email.send(
            build_email_verification_message(
                to_email=user.email,
                recipient_name=user.full_name or user.display_name,
                verification_url=verify_url,
                ttl_minutes=60,
            )
        )

    async def confirm_email_verification(self, raw_token: str, *, ip_prefix: str) -> None:
        now = datetime.now(timezone.utc)
        digest = hash_token(raw_token.strip())
        token_row = (
            await self._session.execute(
                select(AuthToken).where(
                    AuthToken.token_hash == digest,
                    AuthToken.token_type == AuthTokenType.EMAIL_VERIFICATION.value,
                    AuthToken.used_at.is_(None),
                    AuthToken.expires_at > now,
                )
            )
        ).scalar_one_or_none()
        if token_row is None:
            raise AppError(
                code="invalid_or_expired_token",
                message="Verification link is invalid or has expired.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = (
            await self._session.execute(
                select(User).where(
                    User.id == token_row.user_id,
                    User.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if user is None or normalize_email(user.email) != normalize_email(token_row.target_email):
            raise AppError(
                code="invalid_or_expired_token",
                message="Verification link is no longer valid.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        token_row.used_at = now
        user.is_email_verified = True
        user.email_verified_at = now
        await self._log_audit(
            action="auth.email_verified",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def forgot_password(self, req: ForgotPasswordRequest, *, ip_prefix: str) -> None:
        email = normalize_email(req.email)
        now = datetime.now(timezone.utc)
        user = (
            await self._session.execute(
                select(User).where(
                    User.email == email,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if user is None:
            return

        await self._session.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.token_type == AuthTokenType.PASSWORD_RESET.value,
                AuthToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_reset = generate_opaque_token()
        self._session.add(
            AuthToken(
                user_id=user.id,
                token_type=AuthTokenType.PASSWORD_RESET.value,
                token_hash=hash_token(raw_reset),
                target_email=user.email,
                expires_at=now + timedelta(minutes=30),
            )
        )
        await self._log_audit(
            action="auth.password_reset_requested",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        reset_url = f"{self._settings.app_base_url.rstrip('/')}/reset-password?token={raw_reset}"
        await self._email.send(
            build_password_reset_message(
                to_email=user.email,
                recipient_name=user.full_name or user.display_name,
                reset_url=reset_url,
                ttl_minutes=30,
            )
        )

    async def reset_password(self, req: ResetPasswordRequest, *, ip_prefix: str) -> None:
        now = datetime.now(timezone.utc)
        digest = hash_token(req.token.strip())
        token_row = (
            await self._session.execute(
                select(AuthToken).where(
                    AuthToken.token_hash == digest,
                    AuthToken.token_type == AuthTokenType.PASSWORD_RESET.value,
                    AuthToken.used_at.is_(None),
                    AuthToken.expires_at > now,
                )
            )
        ).scalar_one_or_none()
        if token_row is None:
            raise AppError(
                code="invalid_or_expired_token",
                message="Password reset token is invalid or has expired.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = (
            await self._session.execute(
                select(User).where(
                    User.id == token_row.user_id,
                    User.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if user is None:
            raise AppError(
                code="invalid_or_expired_token",
                message="Account is unavailable.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password_strength(req.new_password, email=user.email)
        except PasswordPolicyError as exc:
            raise AppError(
                code="weak_password",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        token_row.used_at = now
        user.password_hash = hash_password(req.new_password)
        user.password_changed_at = now
        user.failed_login_attempts = 0
        user.locked_until = None

        await self._session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="password_reset")
        )
        await self._log_audit(
            action="auth.password_reset",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    # ------------------------------------------------------------------
    # User Profile & Controlled Account Deletion
    # ------------------------------------------------------------------

    async def update_profile(
        self, user: User, req: UpdateProfileRequest, *, ip_prefix: str
    ) -> UserProfileResponse:
        if req.full_name is not None:
            cleaned = " ".join(req.full_name.strip().split())[:120]
            if not cleaned:
                raise AppError(
                    code="invalid_full_name",
                    message="Full name cannot be blank.",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            user.full_name = cleaned
            user.display_name = cleaned
        if req.timezone is not None:
            user.timezone = req.timezone.strip()[:64] or "UTC"
        if "avatar_url" in req.model_fields_set:
            user.avatar_url = req.avatar_url
        await self._log_audit(
            action="user.profile_updated",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        await self._session.refresh(user)
        return self._to_user_profile(user)

    async def change_password(
        self,
        *,
        user: User,
        current_session_id: uuid.UUID | None,
        req: ChangePasswordRequest,
        ip_prefix: str,
    ) -> None:
        if not verify_password(req.current_password, user.password_hash):
            raise AppError(
                code="invalid_current_password",
                message="Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        try:
            validate_password_strength(req.new_password, email=user.email)
        except PasswordPolicyError as exc:
            raise AppError(
                code="weak_password",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc

        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(req.new_password)
        user.password_changed_at = now
        stmt = (
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="password_changed")
        )
        if current_session_id is not None:
            stmt = stmt.where(AuthSession.id != current_session_id)
        await self._session.execute(stmt)
        await self._log_audit(
            action="auth.password_changed",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def delete_account(
        self,
        *,
        user: User,
        req: DeleteAccountRequest,
        ip_prefix: str,
    ) -> None:
        if req.confirmation_phrase.strip() != "DELETE":
            raise AppError(
                code="confirmation_required",
                message="Type DELETE exactly to confirm account deletion.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if not verify_password(req.current_password, user.password_hash):
            raise AppError(
                code="invalid_current_password",
                message="Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        owned_rows = (
            await self._session.execute(
                select(Workspace)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .where(
                    WorkspaceMember.user_id == user.id,
                    WorkspaceMember.role == WorkspaceRole.OWNER.value,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).scalars().all()

        blocking_workspaces: list[dict[str, str]] = []
        solo_owned: list[Workspace] = []
        for ws in owned_rows:
            members = (
                await self._session.execute(
                    select(WorkspaceMember).where(WorkspaceMember.workspace_id == ws.id)
                )
            ).scalars().all()
            owner_count = sum(1 for m in members if m.role == WorkspaceRole.OWNER.value)
            if len(members) > 1 and owner_count <= 1:
                blocking_workspaces.append({"id": str(ws.id), "name": ws.name})
            elif len(members) <= 1:
                solo_owned.append(ws)

        if blocking_workspaces:
            raise ConflictError(
                code="ownership_transfer_required",
                message="Transfer workspace ownership before deleting your account.",
                details={"workspaces": blocking_workspaces},
            )

        now = datetime.now(timezone.utc)
        cleanup_payloads: list[CleanupWorkspaceStorageJobPayload] = []
        for ws in solo_owned:
            sub = (
                await self._session.execute(
                    select(WorkspaceSubscription).where(WorkspaceSubscription.workspace_id == ws.id)
                )
            ).scalar_one_or_none()
            if sub is not None and sub.external_subscription_id:
                await self._billing.cancel_subscription(
                    external_subscription_id=sub.external_subscription_id
                )
                sub.status = SubscriptionStatus.CANCELED.value
            ws.deleted_at = now
            prefix = ws.storage_prefix or workspace_storage_prefix(ws.id)
            cleanup_payloads.append(
                CleanupWorkspaceStorageJobPayload(
                    workspace_id=ws.id,
                    storage_prefix=prefix,
                    actor_user_id=user.id,
                )
            )

        await self._session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="account_deleted")
        )
        user.deleted_at = now
        user.is_active = False
        user.password_hash = None
        user.email = f"deleted-{user.id}@redacted.invalid"
        user.full_name = "Deleted User"
        user.display_name = "Deleted User"
        user.avatar_url = None
        await self._log_audit(
            action="account.deleted",
            actor_user_id=user.id,
            target_type="user",
            target_id=str(user.id),
            metadata={"solo_workspaces_soft_deleted": [str(ws.id) for ws in solo_owned]},
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        if self._dispatcher is not None:
            for payload in cleanup_payloads:
                try:
                    await self._dispatcher.enqueue_cleanup_workspace_storage(payload)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Workspaces, Membership, Ownership Transfer & Invitations
    # ------------------------------------------------------------------

    async def list_workspaces(self, user_id: uuid.UUID) -> list[WorkspaceSummaryResponse]:
        return await self._load_user_workspaces(user_id)

    async def create_workspace(
        self,
        *,
        user_id: uuid.UUID,
        req: CreateWorkspaceRequest,
        ip_prefix: str,
    ) -> WorkspaceSummaryResponse:
        await self._ensure_plan_definitions()
        owned_count = (
            await self._session.execute(
                select(func.count(Workspace.id)).where(
                    Workspace.owner_user_id == user_id,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).scalar_one()
        await self._quotas.check_workspace_limit(
            user_id, current_owned_workspaces=int(owned_count or 0)
        )

        now = datetime.now(timezone.utc)
        ws_id = uuid.uuid4()
        clean_name = " ".join(req.name.strip().split())[:120]
        ws = Workspace(
            id=ws_id,
            owner_id=user_id,
            owner_user_id=user_id,
            name=clean_name,
            slug=_slugify(clean_name),
            plan_code=PlanCode.FREE.value,
            storage_prefix=workspace_storage_prefix(ws_id),
            is_personal=False,
        )
        member = WorkspaceMember(
            workspace_id=ws_id,
            user_id=user_id,
            role=WorkspaceRole.OWNER.value,
            joined_at=now,
        )
        sub = WorkspaceSubscription(
            workspace_id=ws_id,
            plan_code=PlanCode.FREE.value,
            status=SubscriptionStatus.FREE.value,
            billing_provider=BillingProviderType.NONE.value,
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
        )
        self._session.add_all([ws, member, sub])
        await self._log_audit(
            action="workspace.created",
            workspace_id=ws_id,
            actor_user_id=user_id,
            target_type="workspace",
            target_id=str(ws_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole.OWNER,
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    async def get_workspace_summary(
        self, *, tenant: TenantContext, workspace_id: uuid.UUID
    ) -> WorkspaceSummaryResponse:
        if workspace_id != tenant.workspace_id:
            # Also confirm explicit membership if querying any owned/joined workspace by ID
            pass
        row = (
            await self._session.execute(
                select(Workspace, WorkspaceMember.role)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .where(
                    Workspace.id == workspace_id,
                    WorkspaceMember.user_id == tenant.user_id,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        ws, role = row
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole(role),
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    async def update_workspace(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        req: UpdateWorkspaceRequest,
        ip_prefix: str,
    ) -> WorkspaceSummaryResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        ws = (
            await self._session.execute(
                select(Workspace).where(Workspace.id == workspace_id, Workspace.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if ws is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        ws.name = " ".join(req.name.strip().split())[:120]
        await self._log_audit(
            action="workspace.updated",
            workspace_id=ws.id,
            actor_user_id=tenant.user_id,
            target_type="workspace",
            target_id=str(ws.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole(tenant.role),
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    async def switch_workspace(
        self,
        *,
        user_id: uuid.UUID,
        auth_session: AuthSession | None,
        workspace_id: uuid.UUID,
    ) -> WorkspaceSummaryResponse:
        row = (
            await self._session.execute(
                select(Workspace, WorkspaceMember.role)
                .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
                .where(
                    Workspace.id == workspace_id,
                    WorkspaceMember.user_id == user_id,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        ws, role = row
        if auth_session is not None:
            auth_session.active_workspace_id = ws.id
            await self._session.commit()
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole(role),
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    async def delete_workspace(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        req: DeleteWorkspaceRequest,
        ip_prefix: str,
    ) -> None:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        ws = (
            await self._session.execute(
                select(Workspace).where(Workspace.id == workspace_id, Workspace.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if ws is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        if ws.is_personal:
            raise ConflictError(
                code="cannot_delete_personal_workspace",
                message="Your primary personal workspace cannot be deleted directly; use account deletion instead.",
            )
        if req.confirmation_name.strip() != ws.name:
            raise AppError(
                code="confirmation_mismatch",
                message="Workspace name confirmation does not match.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        now = datetime.now(timezone.utc)
        ws.deleted_at = now
        prefix = ws.storage_prefix or workspace_storage_prefix(ws.id)
        await self._log_audit(
            action="workspace.deleted",
            workspace_id=ws.id,
            actor_user_id=tenant.user_id,
            target_type="workspace",
            target_id=str(ws.id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

        if self._dispatcher is not None:
            try:
                await self._dispatcher.enqueue_cleanup_workspace_storage(
                    CleanupWorkspaceStorageJobPayload(
                        workspace_id=ws.id,
                        storage_prefix=prefix,
                        actor_user_id=tenant.user_id,
                    )
                )
            except Exception:
                pass

    async def list_members(self, *, tenant: TenantContext, workspace_id: uuid.UUID) -> WorkspaceMemberListResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        rows = (
            await self._session.execute(
                select(WorkspaceMember, User)
                .join(User, User.id == WorkspaceMember.user_id)
                .where(
                    WorkspaceMember.workspace_id == workspace_id,
                    User.deleted_at.is_(None),
                )
                .order_by(WorkspaceMember.joined_at.asc())
            )
        ).all()
        items = [
            WorkspaceMemberResponse(
                user_id=u.id,
                email=u.email,
                full_name=u.full_name or u.display_name,
                role=WorkspaceRole(m.role),
                joined_at=m.joined_at,
            )
            for m, u in rows
        ]
        return WorkspaceMemberListResponse(workspace_id=workspace_id, total=len(items), items=items)

    async def update_member_role(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        target_user_id: uuid.UUID,
        req: UpdateMemberRoleRequest,
        ip_prefix: str,
    ) -> WorkspaceMemberResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        rows = (
            await self._session.execute(
                select(WorkspaceMember, User)
                .join(User, User.id == WorkspaceMember.user_id)
                .where(WorkspaceMember.workspace_id == workspace_id)
            )
        ).all()
        target_pair = next(((m, u) for m, u in rows if m.user_id == target_user_id), None)
        if target_pair is None:
            raise NotFoundError(code="member_not_found", message="Workspace member not found.")
        target_member, target_user = target_pair

        allowed, reason = can_modify_member(
            actor_role=tenant.role,
            target_current_role=target_member.role,
            target_new_role=req.role.value,
            is_self=(target_user_id == tenant.user_id),
        )
        if not allowed:
            raise AppError(
                code="forbidden",
                message=reason or "Insufficient permissions to update member role.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        owner_count = sum(1 for m, _ in rows if m.role == WorkspaceRole.OWNER.value)
        try:
            ensure_not_last_owner(
                target_current_role=target_member.role,
                target_new_role=req.role.value,
                owner_count=owner_count,
            )
        except ValueError as exc:
            raise ConflictError(code="last_owner_protected", message=str(exc)) from exc

        old_role = target_member.role
        target_member.role = req.role.value
        await self._log_audit(
            action="workspace.role_changed",
            workspace_id=workspace_id,
            actor_user_id=tenant.user_id,
            target_type="user",
            target_id=str(target_user_id),
            metadata={"old_role": old_role, "new_role": req.role.value},
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        return WorkspaceMemberResponse(
            user_id=target_user.id,
            email=target_user.email,
            full_name=target_user.full_name or target_user.display_name,
            role=WorkspaceRole(target_member.role),
            joined_at=target_member.joined_at,
        )

    async def remove_member(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        target_user_id: uuid.UUID,
        ip_prefix: str,
    ) -> None:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        members = (
            await self._session.execute(
                select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
            )
        ).scalars().all()
        target = next((m for m in members if m.user_id == target_user_id), None)
        if target is None:
            raise NotFoundError(code="member_not_found", message="Workspace member not found.")

        is_self = target_user_id == tenant.user_id
        allowed, reason = can_modify_member(
            actor_role=tenant.role,
            target_current_role=target.role,
            target_new_role=None,
            is_self=is_self,
        )
        if not allowed:
            raise AppError(
                code="forbidden",
                message=reason or "Insufficient permissions to remove member.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        owner_count = sum(1 for m in members if m.role == WorkspaceRole.OWNER.value)
        try:
            ensure_not_last_owner(
                target_current_role=target.role,
                target_new_role=None,
                owner_count=owner_count,
            )
        except ValueError as exc:
            raise ConflictError(code="last_owner_protected", message=str(exc)) from exc

        await self._session.delete(target)
        await self._log_audit(
            action="workspace.member_removed",
            workspace_id=workspace_id,
            actor_user_id=tenant.user_id,
            target_type="user",
            target_id=str(target_user_id),
            metadata={"self_leave": is_self},
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def transfer_ownership(
        self,
        *,
        tenant: TenantContext,
        user: User,
        workspace_id: uuid.UUID,
        req: TransferOwnershipRequest,
        ip_prefix: str,
    ) -> WorkspaceSummaryResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        if not verify_password(req.current_password, user.password_hash):
            raise AppError(
                code="invalid_current_password",
                message="Current password is incorrect.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        if req.new_owner_user_id == tenant.user_id:
            raise AppError(
                code="invalid_transfer_target",
                message="Target user is already the current owner.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        ws = (
            await self._session.execute(
                select(Workspace).where(Workspace.id == workspace_id, Workspace.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if ws is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")

        members = (
            await self._session.execute(
                select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
            )
        ).scalars().all()
        current_owner = next((m for m in members if m.user_id == tenant.user_id), None)
        new_owner = next((m for m in members if m.user_id == req.new_owner_user_id), None)
        if current_owner is None or new_owner is None:
            raise NotFoundError(
                code="member_not_found",
                message="Target user must already be a member of this workspace.",
            )

        new_owner.role = WorkspaceRole.OWNER.value
        current_owner.role = WorkspaceRole.ADMIN.value
        ws.owner_id = req.new_owner_user_id
        ws.owner_user_id = req.new_owner_user_id

        await self._log_audit(
            action="workspace.ownership_transferred",
            workspace_id=workspace_id,
            actor_user_id=tenant.user_id,
            target_type="user",
            target_id=str(req.new_owner_user_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole.ADMIN,
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    async def list_invitations(
        self, *, tenant: TenantContext, workspace_id: uuid.UUID
    ) -> WorkspaceInvitationListResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        rows = (
            await self._session.execute(
                select(WorkspaceInvitation)
                .where(WorkspaceInvitation.workspace_id == workspace_id)
                .order_by(WorkspaceInvitation.created_at.desc())
            )
        ).scalars().all()
        items = [
            WorkspaceInvitationResponse(
                id=inv.id,
                workspace_id=inv.workspace_id,
                email=inv.email,
                role=WorkspaceRole(inv.role),
                status=InvitationStatus(inv.status),
                invited_by_user_id=inv.invited_by_user_id,
                expires_at=inv.expires_at,
                created_at=inv.created_at,
            )
            for inv in rows
        ]
        return WorkspaceInvitationListResponse(
            workspace_id=workspace_id, total=len(items), items=items
        )

    async def create_invitation(
        self,
        *,
        tenant: TenantContext,
        inviter: User,
        workspace_id: uuid.UUID,
        req: CreateInvitationRequest,
        ip_prefix: str,
    ) -> WorkspaceInvitationResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        if req.role == WorkspaceRole.OWNER:
            raise AppError(
                code="invalid_invitation_role",
                message="Direct owner invitations are disabled; invite as admin and use ownership transfer.",
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        target_email = normalize_email(req.email)
        member_count = (
            await self._session.execute(
                select(func.count(WorkspaceMember.id)).where(
                    WorkspaceMember.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        pending_count = (
            await self._session.execute(
                select(func.count(WorkspaceInvitation.id)).where(
                    WorkspaceInvitation.workspace_id == workspace_id,
                    WorkspaceInvitation.status == InvitationStatus.PENDING.value,
                )
            )
        ).scalar_one()
        await self._quotas.check_member_limit(
            workspace_id,
            current_members_and_pending_invites=int(member_count or 0) + int(pending_count or 0),
        )

        # Reject duplicate invitation if already an active member
        existing_user = (
            await self._session.execute(select(User.id).where(User.email == target_email))
        ).scalar_one_or_none()
        if existing_user is not None:
            existing_member = (
                await self._session.execute(
                    select(WorkspaceMember.id).where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == existing_user,
                    )
                )
            ).scalar_one_or_none()
            if existing_member is not None:
                raise ConflictError(
                    code="already_workspace_member",
                    message="This email address already belongs to the workspace.",
                )

        now = datetime.now(timezone.utc)
        raw_token = generate_opaque_token()
        inv = WorkspaceInvitation(
            workspace_id=workspace_id,
            email=target_email,
            role=req.role.value,
            token_hash=hash_token(raw_token),
            invited_by_user_id=tenant.user_id,
            status=InvitationStatus.PENDING.value,
            expires_at=now + timedelta(days=7),
        )
        self._session.add(inv)
        await self._log_audit(
            action="workspace.member_invited",
            workspace_id=workspace_id,
            actor_user_id=tenant.user_id,
            target_type="invitation",
            target_id=str(inv.id),
            metadata={"role": req.role.value},
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        await self._session.refresh(inv)

        accept_url = f"{self._settings.app_base_url.rstrip('/')}/accept-invite?token={raw_token}"
        try:
            await self._email.send(
                build_workspace_invitation_message(
                    to_email=target_email,
                    workspace_name=tenant.workspace_name or "Workspace",
                    inviter_name=inviter.full_name or inviter.display_name,
                    role=req.role.value,
                    accept_url=accept_url,
                    ttl_days=7,
                )
            )
        except Exception:
            pass

        return WorkspaceInvitationResponse(
            id=inv.id,
            workspace_id=inv.workspace_id,
            email=inv.email,
            role=WorkspaceRole(inv.role),
            status=InvitationStatus(inv.status),
            invited_by_user_id=inv.invited_by_user_id,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
        )

    async def revoke_invitation(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        invite_id: uuid.UUID,
        ip_prefix: str,
    ) -> None:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        inv = (
            await self._session.execute(
                select(WorkspaceInvitation).where(
                    WorkspaceInvitation.id == invite_id,
                    WorkspaceInvitation.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if inv is None:
            raise NotFoundError(code="invitation_not_found", message="Invitation not found.")
        if inv.status == InvitationStatus.PENDING.value:
            inv.status = InvitationStatus.REVOKED.value
        await self._log_audit(
            action="workspace.invitation_revoked",
            workspace_id=workspace_id,
            actor_user_id=tenant.user_id,
            target_type="invitation",
            target_id=str(invite_id),
            ip_prefix=ip_prefix,
        )
        await self._session.commit()

    async def accept_invitation(
        self,
        *,
        user: User,
        raw_token: str,
        ip_prefix: str,
    ) -> WorkspaceSummaryResponse:
        now = datetime.now(timezone.utc)
        digest = hash_token(raw_token.strip())
        inv = (
            await self._session.execute(
                select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == digest)
            )
        ).scalar_one_or_none()
        if inv is None:
            raise AppError(
                code="invalid_invitation",
                message="Invitation token is invalid.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if inv.status != InvitationStatus.PENDING.value:
            raise ConflictError(
                code="invitation_not_pending",
                message=f"Invitation is no longer active ({inv.status}).",
            )
        if inv.expires_at <= now:
            inv.status = InvitationStatus.EXPIRED.value
            await self._session.commit()
            raise AppError(
                code="invitation_expired",
                message="Invitation link has expired.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if normalize_email(user.email) != normalize_email(inv.email):
            raise AppError(
                code="invitation_email_mismatch",
                message="Signed-in account email does not match this workspace invitation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        existing = (
            await self._session.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == inv.workspace_id,
                    WorkspaceMember.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self._session.add(
                WorkspaceMember(
                    workspace_id=inv.workspace_id,
                    user_id=user.id,
                    role=inv.role,
                    invited_by_user_id=inv.invited_by_user_id,
                    joined_at=now,
                )
            )
        inv.status = InvitationStatus.ACCEPTED.value
        inv.accepted_at = now
        inv.accepted_by_user_id = user.id

        ws = (
            await self._session.execute(
                select(Workspace).where(Workspace.id == inv.workspace_id, Workspace.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if ws is None:
            raise NotFoundError(code="workspace_not_found", message="Workspace no longer exists.")

        await self._log_audit(
            action="workspace.invitation_accepted",
            workspace_id=inv.workspace_id,
            actor_user_id=user.id,
            target_type="invitation",
            target_id=str(inv.id),
            metadata={"role": inv.role},
            ip_prefix=ip_prefix,
        )
        await self._session.commit()
        return WorkspaceSummaryResponse(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            role=WorkspaceRole(inv.role),
            plan_code=ws.plan_code,
            is_personal=ws.is_personal,
            owner_user_id=ws.owner_user_id,
            created_at=ws.created_at,
        )

    # ------------------------------------------------------------------
    # Plans, Usage Quotas & Audit Log Views
    # ------------------------------------------------------------------

    async def list_plans(self) -> PlanListResponse:
        await self._ensure_plan_definitions()
        await self._session.commit()
        rows = (
            await self._session.execute(
                select(PlanDefinition).where(PlanDefinition.is_active.is_(True))
            )
        ).scalars().all()
        if not rows:
            items = [
                PlanDefinitionResponse(
                    code=spec.code,
                    name=spec.name,
                    description=spec.description,
                    is_public=True,
                    max_workspaces=spec.max_workspaces,
                    max_members_per_workspace=spec.max_members_per_workspace,
                    max_video_duration_seconds=spec.max_video_duration_seconds,
                    max_monthly_videos=spec.max_monthly_videos,
                    max_storage_bytes=spec.max_storage_bytes,
                    max_monthly_exports=spec.max_monthly_exports,
                    max_monthly_llm_cost_usd=spec.max_monthly_llm_cost_usd,
                    display_price_monthly_cents=spec.display_price_monthly_cents,
                    currency=spec.currency,
                )
                for spec in DEFAULT_PLAN_CATALOG.values()
            ]
        else:
            items = [
                PlanDefinitionResponse(
                    code=p.code,
                    name=p.name,
                    description=p.description,
                    is_public=p.is_public,
                    max_workspaces=p.max_workspaces,
                    max_members_per_workspace=p.max_members_per_workspace,
                    max_video_duration_seconds=p.max_video_duration_seconds,
                    max_monthly_videos=p.max_monthly_videos,
                    max_storage_bytes=p.max_storage_bytes,
                    max_monthly_exports=p.max_monthly_exports,
                    max_monthly_llm_cost_usd=Decimal(str(p.max_monthly_llm_cost_usd)),
                    display_price_monthly_cents=p.display_price_monthly_cents,
                    currency=p.currency,
                )
                for p in rows
            ]
        return PlanListResponse(
            pricing_note="Preview configurable limits only; final pricing and checkout activate after target market & payment gateway selection.",
            items=items,
        )

    async def get_workspace_usage(
        self, *, tenant: TenantContext, workspace_id: uuid.UUID
    ) -> WorkspaceUsageResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        limits = await self._quotas.get_plan_limits(workspace_id)
        pk = current_period_key()
        counter = (
            await self._session.execute(
                select(UsageCounter).where(
                    UsageCounter.workspace_id == workspace_id,
                    UsageCounter.period_key == pk,
                )
            )
        ).scalar_one_or_none()
        sub = (
            await self._session.execute(
                select(WorkspaceSubscription).where(
                    WorkspaceSubscription.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()
        members_count = (
            await self._session.execute(
                select(func.count(WorkspaceMember.id)).where(
                    WorkspaceMember.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        owned_count = (
            await self._session.execute(
                select(func.count(Workspace.id)).where(
                    Workspace.owner_user_id == tenant.user_id,
                    Workspace.deleted_at.is_(None),
                )
            )
        ).scalar_one()
        return WorkspaceUsageResponse(
            workspace_id=workspace_id,
            plan=PlanDefinitionResponse(
                code=limits.code,
                name=limits.name,
                description=limits.description,
                is_public=True,
                max_workspaces=limits.max_workspaces,
                max_members_per_workspace=limits.max_members_per_workspace,
                max_video_duration_seconds=limits.max_video_duration_seconds,
                max_monthly_videos=limits.max_monthly_videos,
                max_storage_bytes=limits.max_storage_bytes,
                max_monthly_exports=limits.max_monthly_exports,
                max_monthly_llm_cost_usd=limits.max_monthly_llm_cost_usd,
                display_price_monthly_cents=limits.display_price_monthly_cents,
                currency=limits.currency,
            ),
            subscription_status=sub.status if sub else SubscriptionStatus.FREE.value,
            billing_provider=self._billing.provider_name,
            billing_configured=self._billing.is_configured,
            period_key=pk,
            videos_uploaded=counter.videos_uploaded if counter else 0,
            processing_jobs_started=counter.processing_jobs_started if counter else 0,
            exports_rendered=counter.exports_rendered if counter else 0,
            storage_bytes_used=counter.storage_bytes_used if counter else 0,
            llm_cost_usd_used=Decimal(str(counter.llm_cost_usd_used)) if counter else Decimal("0.000000"),
            members_count=int(members_count or 0),
            owned_workspaces_count=int(owned_count or 0),
        )

    async def list_audit_logs(
        self,
        *,
        tenant: TenantContext,
        workspace_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> SecurityAuditLogListResponse:
        if workspace_id != tenant.workspace_id:
            raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
        total = (
            await self._session.execute(
                select(func.count(SecurityAuditLog.id)).where(
                    SecurityAuditLog.workspace_id == workspace_id
                )
            )
        ).scalar_one()
        rows = (
            await self._session.execute(
                select(SecurityAuditLog)
                .where(SecurityAuditLog.workspace_id == workspace_id)
                .order_by(SecurityAuditLog.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
        ).scalars().all()
        items = [
            SecurityAuditLogResponse(
                id=row.id,
                workspace_id=row.workspace_id,
                actor_user_id=row.actor_user_id,
                action=row.action,
                target_type=row.target_type,
                target_id=row.target_id,
                metadata=dict(row.metadata_json or {}),
                ip_prefix=row.ip_prefix,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return SecurityAuditLogListResponse(
            workspace_id=workspace_id,
            total=int(total or 0),
            items=items,
        )
