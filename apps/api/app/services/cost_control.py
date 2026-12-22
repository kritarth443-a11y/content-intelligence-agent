from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.domain.ingestion import CostCategory, ExportJobStatus, PipelineJobStatus
from app.infrastructure.db.models import (
    CostLedgerEvent,
    ExportJob,
    ProcessingJob,
    Project,
    WorkspaceCostPolicy,
)

if TYPE_CHECKING:
    from app.core.config import Settings


# Transparent versioned unit rates used for cost estimation & circuit breakers.
COST_UNIT_RATES_USD: dict[str, Decimal] = {
    "llm_gemini_flash_input_per_1m": Decimal("0.075000"),
    "llm_gemini_flash_output_per_1m": Decimal("0.300000"),
    "llm_openai_input_per_1m": Decimal("0.150000"),
    "llm_openai_output_per_1m": Decimal("0.600000"),
    "transcription_cpu_per_minute": Decimal("0.004000"),
    "compute_media_per_minute": Decimal("0.002500"),
    "video_export_per_minute": Decimal("0.006000"),
    "r2_storage_per_gb_month": Decimal("0.015000"),
}

_ACTIVE_PIPELINE_STATUSES: tuple[str, ...] = (
    PipelineJobStatus.QUEUED.value,
    PipelineJobStatus.PROCESSING.value,
    PipelineJobStatus.RETRYING.value,
)
_ACTIVE_EXPORT_STATUSES: tuple[str, ...] = (
    ExportJobStatus.QUEUED.value,
    ExportJobStatus.PROCESSING.value,
    ExportJobStatus.VERIFYING.value,
    ExportJobStatus.RETRYING.value,
)


class CostLimitExceededError(AppError):
    """Raised cleanly (429/402) when workspace cost policy circuit-breaker blocks execution."""

    def __init__(self, reason_code: str, message: str, details: dict[str, object] | None = None) -> None:
        super().__init__(
            code=reason_code,
            message=message,
            status_code=429,
            details=details,
        )


@dataclass(frozen=True, slots=True)
class CostPreFlightResult:
    allowed: bool
    billing_period: str
    monthly_spend_usd: Decimal
    daily_spend_usd: Decimal
    active_concurrent_jobs: int
    soft_cap_warning: bool
    warnings: list[str]


def current_billing_period(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.strftime("%Y-%m")


def estimate_media_compute_cost_usd(duration_seconds: float, *, rate_key: str) -> Decimal:
    rate_per_min = COST_UNIT_RATES_USD[rate_key]
    minutes = Decimal(str(max(0.0, duration_seconds))) / Decimal("60")
    return (minutes * rate_per_min).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


class CostCircuitBreakerService:
    """Enforces workspace per-job, daily, monthly, and concurrency cost circuit-breakers."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings

    async def get_or_default_policy(self, workspace_id: uuid.UUID) -> WorkspaceCostPolicy:
        stmt = select(WorkspaceCostPolicy).where(WorkspaceCostPolicy.workspace_id == workspace_id)
        policy = (await self._session.execute(stmt)).scalar_one_or_none()
        if policy is not None:
            return policy
        return WorkspaceCostPolicy(
            workspace_id=workspace_id,
            monthly_soft_cap_usd=Decimal("10.00"),
            monthly_hard_cap_usd=Decimal("25.00"),
            daily_hard_cap_usd=Decimal("10.00"),
            per_job_max_cost_usd=Decimal("2.0000"),
            max_concurrent_jobs=5,
            enforce_hard_caps=True,
            alert_threshold_pct=80,
        )

    async def record_cost_event(
        self,
        *,
        workspace_id: uuid.UUID,
        category: CostCategory | str,
        provider: str,
        operation: str,
        units: Decimal | float | int,
        unit_kind: str,
        estimated_cost_usd: Decimal | float,
        project_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        metadata_json: dict[str, object] | None = None,
        now: datetime | None = None,
    ) -> CostLedgerEvent:
        ts = now or datetime.now(timezone.utc)
        cat_value = category.value if isinstance(category, CostCategory) else str(category)
        event = CostLedgerEvent(
            workspace_id=workspace_id,
            project_id=project_id,
            job_id=job_id,
            category=cat_value,
            provider=provider[:64],
            operation=operation[:96],
            units=Decimal(str(max(Decimal("0"), Decimal(str(units))))),
            unit_kind=unit_kind[:24],
            estimated_cost_usd=Decimal(str(max(Decimal("0"), Decimal(str(estimated_cost_usd))))).quantize(
                Decimal("0.000001"), rounding=ROUND_HALF_UP
            ),
            billing_period=current_billing_period(ts),
            metadata_json=metadata_json or {},
            created_at=ts,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def check_pre_flight(
        self,
        *,
        workspace_id: uuid.UUID,
        category: CostCategory | str,
        estimated_job_cost_usd: Decimal | float,
        now: datetime | None = None,
    ) -> CostPreFlightResult:
        """Execute all 5 circuit-breaker checks before queuing or running a costly operation."""
        ts = now or datetime.now(timezone.utc)
        period = current_billing_period(ts)
        day_start = ts.replace(hour=0, minute=0, second=0, microsecond=0)
        est_cost = Decimal(str(max(Decimal("0"), Decimal(str(estimated_job_cost_usd)))))

        policy = await self.get_or_default_policy(workspace_id)
        warnings: list[str] = []

        # Aggregate monthly and daily spend from cost_ledger_events
        monthly_stmt = select(func.coalesce(func.sum(CostLedgerEvent.estimated_cost_usd), 0)).where(
            CostLedgerEvent.workspace_id == workspace_id,
            CostLedgerEvent.billing_period == period,
        )
        monthly_spend = Decimal(str((await self._session.execute(monthly_stmt)).scalar_one() or 0))

        daily_stmt = select(func.coalesce(func.sum(CostLedgerEvent.estimated_cost_usd), 0)).where(
            CostLedgerEvent.workspace_id == workspace_id,
            CostLedgerEvent.created_at >= day_start,
        )
        daily_spend = Decimal(str((await self._session.execute(daily_stmt)).scalar_one() or 0))

        # Count active concurrent jobs across processing_jobs (via project ownership) + export_jobs
        active_pipeline_stmt = (
            select(func.count(ProcessingJob.id))
            .select_from(ProcessingJob)
            .join(Project, Project.id == ProcessingJob.project_id)
            .where(
                Project.workspace_id == workspace_id,
                ProcessingJob.status.in_(_ACTIVE_PIPELINE_STATUSES),
            )
        )
        active_exports_stmt = select(func.count(ExportJob.id)).where(
            ExportJob.workspace_id == workspace_id,
            ExportJob.status.in_(_ACTIVE_EXPORT_STATUSES),
        )
        active_jobs = int((await self._session.execute(active_pipeline_stmt)).scalar_one() or 0) + int(
            (await self._session.execute(active_exports_stmt)).scalar_one() or 0
        )

        # Check 1 & 2: enforce_hard_caps + per-job max cost
        if policy.enforce_hard_caps and policy.per_job_max_cost_usd is not None:
            per_job_cap = Decimal(str(policy.per_job_max_cost_usd))
            if est_cost > per_job_cap:
                raise CostLimitExceededError(
                    "per_job_cost_limit_exceeded",
                    f"Estimated job cost (${est_cost:.4f}) exceeds per-job limit (${per_job_cap:.4f}).",
                    details={"category": str(category), "estimated_cost_usd": str(est_cost), "limit_usd": str(per_job_cap)},
                )

        # Check 3: daily hard cap
        if policy.enforce_hard_caps and policy.daily_hard_cap_usd is not None:
            daily_cap = Decimal(str(policy.daily_hard_cap_usd))
            if daily_spend + est_cost > daily_cap:
                raise CostLimitExceededError(
                    "daily_cost_limit_exceeded",
                    f"Workspace daily spend (${daily_spend:.4f} + ${est_cost:.4f}) exceeds daily hard cap (${daily_cap:.2f}).",
                    details={"daily_spend_usd": str(daily_spend), "limit_usd": str(daily_cap)},
                )

        # Check 4: monthly hard cap
        if policy.enforce_hard_caps and policy.monthly_hard_cap_usd is not None:
            monthly_cap = Decimal(str(policy.monthly_hard_cap_usd))
            if monthly_spend + est_cost > monthly_cap:
                raise CostLimitExceededError(
                    "monthly_cost_limit_exceeded",
                    f"Workspace monthly spend (${monthly_spend:.4f} + ${est_cost:.4f}) exceeds monthly hard cap (${monthly_cap:.2f}).",
                    details={"monthly_spend_usd": str(monthly_spend), "limit_usd": str(monthly_cap)},
                )

        # Check 5: max concurrent jobs per workspace
        if policy.enforce_hard_caps and policy.max_concurrent_jobs is not None:
            if active_jobs >= int(policy.max_concurrent_jobs):
                raise CostLimitExceededError(
                    "workspace_concurrency_limit_exceeded",
                    f"Workspace already has {active_jobs} active jobs (limit: {policy.max_concurrent_jobs}).",
                    details={"active_jobs": active_jobs, "max_concurrent_jobs": policy.max_concurrent_jobs},
                )

        soft_warning = False
        if policy.monthly_soft_cap_usd is not None and Decimal(str(policy.monthly_soft_cap_usd)) > 0:
            soft_cap = Decimal(str(policy.monthly_soft_cap_usd))
            pct = ((monthly_spend + est_cost) / soft_cap) * Decimal("100")
            if pct >= Decimal(str(policy.alert_threshold_pct)):
                soft_warning = True
                warnings.append(
                    f"Workspace spend (${monthly_spend + est_cost:.4f}) reached {pct:.1f}% of monthly soft cap (${soft_cap:.2f})."
                )

        return CostPreFlightResult(
            allowed=True,
            billing_period=period,
            monthly_spend_usd=monthly_spend,
            daily_spend_usd=daily_spend,
            active_concurrent_jobs=active_jobs,
            soft_cap_warning=soft_warning,
            warnings=warnings,
        )
