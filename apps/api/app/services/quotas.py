from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import status
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.domain.ingestion import PlanCode


@dataclass(frozen=True, slots=True)
class PlanLimits:
    code: str
    name: str
    description: str
    max_workspaces: int
    max_members_per_workspace: int
    max_video_duration_seconds: int
    max_monthly_videos: int
    max_storage_bytes: int
    max_monthly_exports: int
    max_monthly_llm_cost_usd: Decimal
    display_price_monthly_cents: int | None = None
    currency: str | None = None


DEFAULT_PLAN_CATALOG: dict[str, PlanLimits] = {
    PlanCode.FREE.value: PlanLimits(
        code=PlanCode.FREE.value,
        name="Free Starter (Preview)",
        description="Configurable starter limits for individual evaluation (non-binding preview limits).",
        max_workspaces=1,
        max_members_per_workspace=2,
        max_video_duration_seconds=1800,
        max_monthly_videos=10,
        max_storage_bytes=5 * 1024 * 1024 * 1024,
        max_monthly_exports=25,
        max_monthly_llm_cost_usd=Decimal("2.000000"),
    ),
    PlanCode.PRO.value: PlanLimits(
        code=PlanCode.PRO.value,
        name="Creator Pro (Preview)",
        description="Higher monthly volume & 2-hour video ceiling (pricing pending target market).",
        max_workspaces=3,
        max_members_per_workspace=5,
        max_video_duration_seconds=7200,
        max_monthly_videos=100,
        max_storage_bytes=100 * 1024 * 1024 * 1024,
        max_monthly_exports=400,
        max_monthly_llm_cost_usd=Decimal("25.000000"),
    ),
    PlanCode.TEAM.value: PlanLimits(
        code=PlanCode.TEAM.value,
        name="Studio Team (Preview)",
        description="Multi-member creator team limits & high storage ceiling (pricing pending launch).",
        max_workspaces=10,
        max_members_per_workspace=25,
        max_video_duration_seconds=14400,
        max_monthly_videos=500,
        max_storage_bytes=500 * 1024 * 1024 * 1024,
        max_monthly_exports=2000,
        max_monthly_llm_cost_usd=Decimal("100.000000"),
    ),
}


class QuotaExceededError(AppError):
    """Raised when a workspace reaches or exceeds a plan quota limit."""

    def __init__(
        self,
        *,
        metric: str,
        used: int | str,
        limit: int | str,
        plan_code: str,
        reset_period: str,
        message: str | None = None,
    ) -> None:
        super().__init__(
            code="quota_exceeded",
            message=message
            or f"Workspace quota exceeded for {metric} ({used}/{limit} on {plan_code} plan).",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={
                "metric": metric,
                "used": used,
                "limit": limit,
                "plan_code": plan_code,
                "reset_period": reset_period,
            },
        )


def current_period_key(now: datetime | None = None) -> str:
    ts = now or datetime.now(timezone.utc)
    return ts.strftime("%Y-%m")


def resolve_plan_limits(plan_code: str) -> PlanLimits:
    return DEFAULT_PLAN_CATALOG.get(plan_code, DEFAULT_PLAN_CATALOG[PlanCode.FREE.value])


def evaluate_integer_quota(
    *,
    metric: str,
    used: int,
    delta: int,
    limit: int,
    plan_code: str,
    period_key: str,
) -> int:
    """Pure quota check supporting exact boundary (`used + delta == limit`) and rejection."""
    if delta < 0:
        raise ValueError("Quota reservation delta must be non-negative.")
    projected = used + delta
    if projected > limit:
        raise QuotaExceededError(
            metric=metric,
            used=used,
            limit=limit,
            plan_code=plan_code,
            reset_period=period_key,
        )
    return projected


def evaluate_decimal_quota(
    *,
    metric: str,
    used: Decimal,
    delta: Decimal,
    limit: Decimal,
    plan_code: str,
    period_key: str,
) -> Decimal:
    projected = used + delta
    if projected > limit:
        raise QuotaExceededError(
            metric=metric,
            used=f"{used:.6f}",
            limit=f"{limit:.6f}",
            plan_code=plan_code,
            reset_period=period_key,
        )
    return projected


class QuotaService:
    """Enforces workspace plan quotas with atomic SQL conditional reservations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_plan_limits(self, workspace_id: uuid.UUID) -> PlanLimits:
        from app.infrastructure.db.models import PlanDefinition, Workspace, WorkspaceSubscription

        sub_row = (
            await self._session.execute(
                select(WorkspaceSubscription).where(
                    WorkspaceSubscription.workspace_id == workspace_id
                )
            )
        ).scalar_one_or_none()
        if sub_row is not None:
            plan_code = sub_row.plan_code
        else:
            ws_plan = (
                await self._session.execute(
                    select(Workspace.plan_code).where(Workspace.id == workspace_id)
                )
            ).scalar_one_or_none()
            plan_code = str(ws_plan or PlanCode.FREE.value)

        plan_row = (
            await self._session.execute(
                select(PlanDefinition).where(PlanDefinition.code == plan_code)
            )
        ).scalar_one_or_none()
        if plan_row is not None:
            return PlanLimits(
                code=plan_row.code,
                name=plan_row.name,
                description=plan_row.description,
                max_workspaces=plan_row.max_workspaces,
                max_members_per_workspace=plan_row.max_members_per_workspace,
                max_video_duration_seconds=plan_row.max_video_duration_seconds,
                max_monthly_videos=plan_row.max_monthly_videos,
                max_storage_bytes=plan_row.max_storage_bytes,
                max_monthly_exports=plan_row.max_monthly_exports,
                max_monthly_llm_cost_usd=Decimal(str(plan_row.max_monthly_llm_cost_usd)),
                display_price_monthly_cents=plan_row.display_price_monthly_cents,
                currency=plan_row.currency,
            )
        return resolve_plan_limits(plan_code)

    async def ensure_counter_row(
        self, workspace_id: uuid.UUID, period_key: str | None = None
    ) -> str:
        from app.infrastructure.db.models import UsageCounter

        pk = period_key or current_period_key()
        now = datetime.now(timezone.utc)
        stmt = (
            pg_insert(UsageCounter)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                period_key=pk,
                videos_uploaded=0,
                processing_jobs_started=0,
                exports_rendered=0,
                storage_bytes_used=0,
                llm_cost_usd_used=Decimal("0.000000"),
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_usage_counters_workspace_period")
        )
        await self._session.execute(stmt)
        return pk

    async def _atomic_increment_counter(
        self,
        *,
        workspace_id: uuid.UUID,
        column_name: str,
        delta: int,
        limit: int,
        metric: str,
        plan_code: str,
        period_key: str,
    ) -> int:
        allowed_cols = {
            "videos_uploaded",
            "processing_jobs_started",
            "exports_rendered",
            "storage_bytes_used",
        }
        if column_name not in allowed_cols:
            raise ValueError(f"Unsupported usage counter column: {column_name!r}")

        await self.ensure_counter_row(workspace_id, period_key)
        now = datetime.now(timezone.utc)
        update_sql = text(
            f"""
            UPDATE usage_counters
            SET {column_name} = {column_name} + :delta, updated_at = :now
            WHERE workspace_id = :wid
              AND period_key = :pk
              AND ({column_name} + :delta) <= :limit
            RETURNING {column_name}
            """
        )
        row = (
            await self._session.execute(
                update_sql,
                {
                    "delta": delta,
                    "now": now,
                    "wid": workspace_id,
                    "pk": period_key,
                    "limit": limit,
                },
            )
        ).first()
        if row is not None:
            return int(row[0])

        current_row = (
            await self._session.execute(
                text(
                    f"SELECT {column_name} FROM usage_counters WHERE workspace_id = :wid AND period_key = :pk"
                ),
                {"wid": workspace_id, "pk": period_key},
            )
        ).first()
        used = int(current_row[0]) if current_row is not None else 0
        raise QuotaExceededError(
            metric=metric,
            used=used,
            limit=limit,
            plan_code=plan_code,
            reset_period=period_key,
        )

    async def _decrement_counter_floor_zero(
        self,
        *,
        workspace_id: uuid.UUID,
        column_name: str,
        delta: int,
        period_key: str,
    ) -> None:
        if delta <= 0:
            return
        now = datetime.now(timezone.utc)
        await self._session.execute(
            text(
                f"""
                UPDATE usage_counters
                SET {column_name} = GREATEST(0, {column_name} - :delta), updated_at = :now
                WHERE workspace_id = :wid AND period_key = :pk
                """
            ),
            {"delta": delta, "now": now, "wid": workspace_id, "pk": period_key},
        )

    async def check_video_duration(
        self, workspace_id: uuid.UUID, duration_seconds: int
    ) -> None:
        limits = await self.get_plan_limits(workspace_id)
        evaluate_integer_quota(
            metric="video_duration_seconds",
            used=duration_seconds,
            delta=0,
            limit=limits.max_video_duration_seconds,
            plan_code=limits.code,
            period_key="per_video",
        )

    async def check_storage_capacity(
        self, workspace_id: uuid.UUID, additional_bytes: int
    ) -> None:
        limits = await self.get_plan_limits(workspace_id)
        pk = await self.ensure_counter_row(workspace_id)
        row = (
            await self._session.execute(
                text(
                    "SELECT COALESCE(SUM(v.file_size_bytes), 0) "
                    "FROM videos v JOIN projects p ON v.project_id = p.id "
                    "WHERE p.workspace_id = :wid"
                ),
                {"wid": workspace_id},
            )
        ).first()
        video_bytes = int(row[0] or 0) if row is not None else 0
        ref_row = (
            await self._session.execute(
                text(
                    "SELECT COALESCE(SUM(file_size_bytes), 0) "
                    "FROM style_reference_videos "
                    "WHERE workspace_id = :wid AND is_source_deleted = false"
                ),
                {"wid": workspace_id},
            )
        ).first()
        ref_bytes = int(ref_row[0] or 0) if ref_row is not None else 0
        current_bytes = video_bytes + ref_bytes
        evaluate_integer_quota(
            metric="storage_bytes",
            used=current_bytes,
            delta=max(0, additional_bytes),
            limit=limits.max_storage_bytes,
            plan_code=limits.code,
            period_key=pk,
        )

    async def reserve_storage_bytes(
        self, workspace_id: uuid.UUID, delta_bytes: int, period_key: str | None = None
    ) -> int:
        if delta_bytes <= 0:
            return 0
        limits = await self.get_plan_limits(workspace_id)
        pk = period_key or current_period_key()
        return await self._atomic_increment_counter(
            workspace_id=workspace_id,
            column_name="storage_bytes_used",
            delta=delta_bytes,
            limit=limits.max_storage_bytes,
            metric="storage_bytes",
            plan_code=limits.code,
            period_key=pk,
        )

    async def release_storage_bytes(
        self, workspace_id: uuid.UUID, delta_bytes: int, period_key: str | None = None
    ) -> None:
        if delta_bytes <= 0:
            return
        pk = period_key or current_period_key()
        await self._decrement_counter_floor_zero(
            workspace_id=workspace_id,
            column_name="storage_bytes_used",
            delta=delta_bytes,
            period_key=pk,
        )

    async def reserve_monthly_video(
        self, workspace_id: uuid.UUID, period_key: str | None = None
    ) -> int:
        limits = await self.get_plan_limits(workspace_id)
        pk = period_key or current_period_key()
        return await self._atomic_increment_counter(
            workspace_id=workspace_id,
            column_name="videos_uploaded",
            delta=1,
            limit=limits.max_monthly_videos,
            metric="monthly_videos",
            plan_code=limits.code,
            period_key=pk,
        )

    async def release_monthly_video(
        self, workspace_id: uuid.UUID, period_key: str | None = None
    ) -> None:
        pk = period_key or current_period_key()
        await self._decrement_counter_floor_zero(
            workspace_id=workspace_id,
            column_name="videos_uploaded",
            delta=1,
            period_key=pk,
        )

    async def reserve_monthly_export(
        self, workspace_id: uuid.UUID, period_key: str | None = None
    ) -> int:
        limits = await self.get_plan_limits(workspace_id)
        pk = period_key or current_period_key()
        return await self._atomic_increment_counter(
            workspace_id=workspace_id,
            column_name="exports_rendered",
            delta=1,
            limit=limits.max_monthly_exports,
            metric="monthly_exports",
            plan_code=limits.code,
            period_key=pk,
        )

    async def release_monthly_export(
        self, workspace_id: uuid.UUID, period_key: str | None = None
    ) -> None:
        pk = period_key or current_period_key()
        await self._decrement_counter_floor_zero(
            workspace_id=workspace_id,
            column_name="exports_rendered",
            delta=1,
            period_key=pk,
        )

    async def check_member_limit(
        self, workspace_id: uuid.UUID, *, current_members_and_pending_invites: int
    ) -> None:
        limits = await self.get_plan_limits(workspace_id)
        evaluate_integer_quota(
            metric="workspace_members",
            used=current_members_and_pending_invites,
            delta=1,
            limit=limits.max_members_per_workspace,
            plan_code=limits.code,
            period_key="workspace",
        )

    async def check_workspace_limit(
        self, user_id: uuid.UUID, *, current_owned_workspaces: int
    ) -> None:
        # Enforce ceiling using free starter plan or highest owned plan definition
        limits = resolve_plan_limits(PlanCode.FREE.value)
        row = (
            await self._session.execute(
                text(
                    """
                    SELECT COALESCE(MAX(p.max_workspaces), 1)
                    FROM workspaces w
                    JOIN plan_definitions p ON p.code = w.plan_code
                    WHERE w.owner_user_id = :uid AND w.deleted_at IS NULL
                    """
                ),
                {"uid": user_id},
            )
        ).first()
        effective_max = int(row[0] or 1) if row is not None else limits.max_workspaces
        evaluate_integer_quota(
            metric="workspaces",
            used=current_owned_workspaces,
            delta=1,
            limit=effective_max,
            plan_code=limits.code,
            period_key="account",
        )

    async def check_llm_budget(
        self,
        workspace_id: uuid.UUID,
        *,
        estimated_cost_usd: Decimal = Decimal("0.010000"),
    ) -> None:
        limits = await self.get_plan_limits(workspace_id)
        pk = await self.ensure_counter_row(workspace_id)
        row = (
            await self._session.execute(
                text(
                    "SELECT llm_cost_usd_used FROM usage_counters "
                    "WHERE workspace_id = :wid AND period_key = :pk"
                ),
                {"wid": workspace_id, "pk": pk},
            )
        ).first()
        used = Decimal(str(row[0] or "0")) if row is not None else Decimal("0.000000")
        evaluate_decimal_quota(
            metric="monthly_llm_cost_usd",
            used=used,
            delta=max(Decimal("0.000000"), estimated_cost_usd),
            limit=limits.max_monthly_llm_cost_usd,
            plan_code=limits.code,
            period_key=pk,
        )
