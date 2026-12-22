from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
from typing import TYPE_CHECKING, Any
import uuid

from fastapi import status as http_status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.domain.health import DependencyState
from app.domain.ingestion import (
    DeadLetterJobStatus,
    FeedbackCategory,
    FeedbackSeverity,
    FeedbackStatus,
    WorkspaceRole,
)
from app.domain.jobs import (
    AnalyzeContentJobPayload,
    DiscoverClipsJobPayload,
    ExtractStyleBlueprintJobPayload,
    GeneratePublishingJobPayload,
    GenerateStyleCoachingJobPayload,
    JobDispatcher,
    ProbeMetadataJobPayload,
    RenderExportJobPayload,
    TranscribeAudioJobPayload,
)
from app.domain.tenant import TenantContext
from app.infrastructure.db.models import (
    CostLedgerEvent,
    DeadLetterJob,
    FeedbackSubmission,
    Project,
    SecurityAuditLog,
    WorkspaceCostPolicy,
)
from app.infrastructure.storage.base import StorageBackend
from app.observability import CacheBackend, correlation_id_ctx, workspace_cache_key
from app.services.cost_control import CostCircuitBreakerService, current_billing_period
from app.schemas.ops import (
    CostCategoryBreakdownItem,
    CostPolicyResponse,
    CostPolicyUpdateRequest,
    DeadLetterJobResponse,
    DeadLetterListResponse,
    DeepHealthCheckItem,
    DeepHealthResponse,
    FeedbackCreateRequest,
    FeedbackListResponse,
    FeedbackResponse,
    FeedbackTriageRequest,
    WorkspaceCostSummaryResponse,
)

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.infrastructure.db.session import DatabaseManager
    from app.infrastructure.queue.arq_client import RedisQueueManager


_CSV_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection characters (`=`, `+`, `-`, `@`, `\\t`, `\\r`)."""
    raw = "" if value is None else str(value)
    if raw and raw[0] in _CSV_FORMULA_PREFIXES:
        return "'" + raw
    return raw


def _fmt_decimal(value: Decimal | None, places: int = 2) -> str | None:
    if value is None:
        return None
    return f"{Decimal(value):.{places}f}"


class OpsService:
    """Operational monitoring, dead-letter queue replay, cost management, and feedback service."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        dispatcher: JobDispatcher | None = None,
        cache: CacheBackend | None = None,
        storage: StorageBackend | None = None,
        db_manager: DatabaseManager | None = None,
        redis_manager: RedisQueueManager | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._dispatcher = dispatcher
        self._cache = cache
        self._storage = storage
        self._db_manager = db_manager
        self._redis_manager = redis_manager

    # ------------------------------------------------------------------
    # Workspace Cost Summary, CSV Export & Policy
    # ------------------------------------------------------------------

    def _require_tenant_workspace(self, workspace_id: uuid.UUID, tenant: TenantContext) -> None:
        if workspace_id != tenant.workspace_id:
            raise AppError(
                code="workspace_scope_mismatch",
                message="Requested workspace does not match the active tenant context.",
                status_code=http_status.HTTP_403_FORBIDDEN,
            )

    def _to_policy_response(self, policy: WorkspaceCostPolicy) -> CostPolicyResponse:
        return CostPolicyResponse(
            workspace_id=policy.workspace_id,
            monthly_soft_cap_usd=_fmt_decimal(policy.monthly_soft_cap_usd, 2),
            monthly_hard_cap_usd=_fmt_decimal(policy.monthly_hard_cap_usd, 2),
            daily_hard_cap_usd=_fmt_decimal(policy.daily_hard_cap_usd, 2),
            per_job_max_cost_usd=_fmt_decimal(policy.per_job_max_cost_usd, 4),
            max_concurrent_jobs=policy.max_concurrent_jobs,
            enforce_hard_caps=bool(policy.enforce_hard_caps),
            alert_threshold_pct=int(policy.alert_threshold_pct),
            updated_at=getattr(policy, "updated_at", None),
        )

    async def get_cost_summary(
        self,
        *,
        workspace_id: uuid.UUID,
        tenant: TenantContext,
        billing_period: str | None = None,
    ) -> WorkspaceCostSummaryResponse:
        self._require_tenant_workspace(workspace_id, tenant)
        period = billing_period or current_billing_period()

        cache_key = workspace_cache_key(workspace_id, "cost_summary", period)
        if self._cache is not None:
            cached = await self._cache.get_json(cache_key)
            if isinstance(cached, dict):
                return WorkspaceCostSummaryResponse.model_validate(cached)

        breaker = CostCircuitBreakerService(self._session, self._settings)
        policy = await breaker.get_or_default_policy(workspace_id)

        cat_stmt = (
            select(
                CostLedgerEvent.category,
                func.count(CostLedgerEvent.id),
                func.coalesce(func.sum(CostLedgerEvent.units), 0),
                func.coalesce(func.sum(CostLedgerEvent.estimated_cost_usd), 0),
            )
            .where(
                CostLedgerEvent.workspace_id == workspace_id,
                CostLedgerEvent.billing_period == period,
            )
            .group_by(CostLedgerEvent.category)
            .order_by(CostLedgerEvent.category.asc())
        )
        rows = (await self._session.execute(cat_stmt)).all()

        by_category: list[CostCategoryBreakdownItem] = []
        monthly_total = Decimal("0.000000")
        for row in rows:
            cat_cost = Decimal(str(row[3] or 0))
            monthly_total += cat_cost
            by_category.append(
                CostCategoryBreakdownItem(
                    category=str(row[0]),
                    event_count=int(row[1] or 0),
                    total_units=f"{Decimal(str(row[2] or 0)):.6f}",
                    estimated_cost_usd=f"{cat_cost:.6f}",
                )
            )

        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        daily_stmt = select(func.coalesce(func.sum(CostLedgerEvent.estimated_cost_usd), 0)).where(
            CostLedgerEvent.workspace_id == workspace_id,
            CostLedgerEvent.created_at >= day_start,
        )
        daily_total = Decimal(str((await self._session.execute(daily_stmt)).scalar_one() or 0))

        soft_warning = False
        if policy.monthly_soft_cap_usd is not None and Decimal(str(policy.monthly_soft_cap_usd)) > 0:
            pct = (monthly_total / Decimal(str(policy.monthly_soft_cap_usd))) * Decimal("100")
            soft_warning = pct >= Decimal(str(policy.alert_threshold_pct))

        summary = WorkspaceCostSummaryResponse(
            workspace_id=workspace_id,
            billing_period=period,
            monthly_total_usd=f"{monthly_total:.6f}",
            daily_total_usd=f"{daily_total:.6f}",
            soft_cap_warning=soft_warning,
            policy=self._to_policy_response(policy),
            by_category=by_category,
        )
        if self._cache is not None:
            await self._cache.set_json(cache_key, summary.model_dump(mode="json"), ttl_seconds=30)
        return summary

    async def export_cost_summary_csv(
        self,
        *,
        workspace_id: uuid.UUID,
        tenant: TenantContext,
        billing_period: str | None = None,
    ) -> str:
        self._require_tenant_workspace(workspace_id, tenant)
        period = billing_period or current_billing_period()
        stmt = (
            select(CostLedgerEvent)
            .where(
                CostLedgerEvent.workspace_id == workspace_id,
                CostLedgerEvent.billing_period == period,
            )
            .order_by(CostLedgerEvent.created_at.desc())
            .limit(5000)
        )
        events = (await self._session.execute(stmt)).scalars().all()

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "event_id",
                "billing_period",
                "created_at",
                "category",
                "provider",
                "operation",
                "units",
                "unit_kind",
                "estimated_cost_usd",
            ]
        )
        for ev in events:
            writer.writerow(
                [
                    sanitize_csv_cell(ev.id),
                    sanitize_csv_cell(ev.billing_period),
                    sanitize_csv_cell(ev.created_at.isoformat()),
                    sanitize_csv_cell(ev.category),
                    sanitize_csv_cell(ev.provider),
                    sanitize_csv_cell(ev.operation),
                    sanitize_csv_cell(f"{Decimal(ev.units):.6f}"),
                    sanitize_csv_cell(ev.unit_kind),
                    sanitize_csv_cell(f"{Decimal(ev.estimated_cost_usd):.6f}"),
                ]
            )
        return buf.getvalue()

    async def update_cost_policy(
        self,
        *,
        workspace_id: uuid.UUID,
        payload: CostPolicyUpdateRequest,
        tenant: TenantContext,
    ) -> CostPolicyResponse:
        self._require_tenant_workspace(workspace_id, tenant)
        if tenant.role != WorkspaceRole.OWNER.value:
            raise AppError(
                code="owner_required",
                message="Only the workspace owner may update hard cost caps and concurrency policies.",
                status_code=http_status.HTTP_403_FORBIDDEN,
            )

        stmt = select(WorkspaceCostPolicy).where(WorkspaceCostPolicy.workspace_id == workspace_id)
        policy = (await self._session.execute(stmt)).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if policy is None:
            policy = WorkspaceCostPolicy(workspace_id=workspace_id, created_at=now, updated_at=now)
            self._session.add(policy)

        policy.monthly_soft_cap_usd = payload.monthly_soft_cap_usd
        policy.monthly_hard_cap_usd = payload.monthly_hard_cap_usd
        policy.daily_hard_cap_usd = payload.daily_hard_cap_usd
        policy.per_job_max_cost_usd = payload.per_job_max_cost_usd
        policy.max_concurrent_jobs = payload.max_concurrent_jobs
        policy.enforce_hard_caps = payload.enforce_hard_caps
        policy.alert_threshold_pct = payload.alert_threshold_pct
        policy.updated_by_user_id = tenant.user_id
        policy.updated_at = now

        self._session.add(
            SecurityAuditLog(
                workspace_id=workspace_id,
                actor_user_id=tenant.user_id,
                action="workspace.cost_policy_updated",
                target_type="workspace_cost_policy",
                target_id=str(workspace_id),
                metadata_json={
                    "enforce_hard_caps": payload.enforce_hard_caps,
                    "monthly_hard_cap_usd": str(payload.monthly_hard_cap_usd),
                    "max_concurrent_jobs": payload.max_concurrent_jobs,
                },
            )
        )
        await self._session.commit()
        await self._session.refresh(policy)

        if self._cache is not None:
            await self._cache.invalidate_workspace(workspace_id, "cost_summary")

        return self._to_policy_response(policy)

    # ------------------------------------------------------------------
    # Dead-Letter Queue Inspection & Replay / Discard
    # ------------------------------------------------------------------

    @staticmethod
    def _to_dlq_response(row: DeadLetterJob) -> DeadLetterJobResponse:
        return DeadLetterJobResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            project_id=row.project_id,
            processing_job_id=row.processing_job_id,
            arq_job_id=row.arq_job_id,
            task_name=row.task_name,
            payload_sanitized=dict(row.payload_sanitized or {}),
            error_code=row.error_code,
            error_message=row.error_message,
            attempts=row.attempts,
            max_attempts=row.max_attempts,
            status=DeadLetterJobStatus(row.status),
            correlation_id=row.correlation_id,
            first_failed_at=row.first_failed_at,
            last_failed_at=row.last_failed_at,
            replayed_at=row.replayed_at,
            discarded_at=row.discarded_at,
            resolution_note=row.resolution_note,
        )

    async def list_dead_letter_jobs(
        self,
        *,
        tenant: TenantContext,
        status_filter: DeadLetterJobStatus | None = None,
        limit: int = 50,
    ) -> DeadLetterListResponse:
        stmt = select(DeadLetterJob).where(DeadLetterJob.workspace_id == tenant.workspace_id)
        if status_filter is not None:
            stmt = stmt.where(DeadLetterJob.status == status_filter.value)
        stmt = stmt.order_by(DeadLetterJob.last_failed_at.desc()).limit(max(1, min(200, limit)))
        rows = (await self._session.execute(stmt)).scalars().all()
        items = [self._to_dlq_response(r) for r in rows]
        return DeadLetterListResponse(items=items, total=len(items))

    async def _require_dlq_for_tenant(
        self, dlq_id: uuid.UUID, tenant: TenantContext
    ) -> DeadLetterJob:
        row = (
            await self._session.execute(
                select(DeadLetterJob).where(
                    DeadLetterJob.id == dlq_id,
                    DeadLetterJob.workspace_id == tenant.workspace_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(code="dlq_job_not_found", message="Dead-letter job not found.")
        return row

    async def _dispatch_replay(self, dlq: DeadLetterJob) -> None:
        if self._dispatcher is None:
            raise AppError(
                code="dispatcher_unavailable",
                message="Job dispatcher unavailable for DLQ replay.",
                status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        payload = dict(dlq.payload_sanitized or {})
        task = dlq.task_name
        if task == "probe_video_metadata":
            await self._dispatcher.enqueue_probe_metadata(ProbeMetadataJobPayload.model_validate(payload))
        elif task == "transcribe_video_audio":
            await self._dispatcher.enqueue_transcribe_video_audio(
                TranscribeAudioJobPayload.model_validate(payload)
            )
        elif task == "analyze_video_content":
            await self._dispatcher.enqueue_analyze_content(AnalyzeContentJobPayload.model_validate(payload))
        elif task == "discover_video_clips":
            await self._dispatcher.enqueue_discover_clips(DiscoverClipsJobPayload.model_validate(payload))
        elif task == "generate_clip_publishing":
            await self._dispatcher.enqueue_generate_publishing(
                GeneratePublishingJobPayload.model_validate(payload)
            )
        elif task == "render_video_export":
            await self._dispatcher.enqueue_render_export(RenderExportJobPayload.model_validate(payload))
        elif task == "extract_style_blueprint":
            await self._dispatcher.enqueue_extract_style_blueprint(
                ExtractStyleBlueprintJobPayload.model_validate(payload)
            )
        elif task == "generate_style_coaching_report":
            await self._dispatcher.enqueue_generate_style_coaching(
                GenerateStyleCoachingJobPayload.model_validate(payload)
            )
        else:
            raise AppError(
                code="unsupported_dlq_task",
                message=f"Task {task!r} cannot be replayed automatically.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    async def replay_dead_letter_job(
        self,
        *,
        dlq_id: uuid.UUID,
        tenant: TenantContext,
        note: str | None = None,
    ) -> DeadLetterJobResponse:
        dlq = await self._require_dlq_for_tenant(dlq_id, tenant)
        if dlq.status != DeadLetterJobStatus.PENDING_REVIEW.value:
            raise ConflictError(
                code="dlq_already_resolved",
                message=f"Dead-letter job is already in terminal state {dlq.status!r}.",
            )
        await self._dispatch_replay(dlq)
        now = datetime.now(timezone.utc)
        dlq.status = DeadLetterJobStatus.REPLAYED.value
        dlq.replayed_at = now
        dlq.replayed_by_user_id = tenant.user_id
        dlq.resolution_note = note[:500] if note else None
        dlq.updated_at = now
        self._session.add(
            SecurityAuditLog(
                workspace_id=tenant.workspace_id,
                actor_user_id=tenant.user_id,
                action="ops.dlq_replayed",
                target_type="dead_letter_job",
                target_id=str(dlq.id),
                metadata_json={"task_name": dlq.task_name},
            )
        )
        await self._session.commit()
        await self._session.refresh(dlq)
        return self._to_dlq_response(dlq)

    async def discard_dead_letter_job(
        self,
        *,
        dlq_id: uuid.UUID,
        tenant: TenantContext,
        note: str | None = None,
    ) -> DeadLetterJobResponse:
        dlq = await self._require_dlq_for_tenant(dlq_id, tenant)
        if dlq.status != DeadLetterJobStatus.PENDING_REVIEW.value:
            raise ConflictError(
                code="dlq_already_resolved",
                message=f"Dead-letter job is already in terminal state {dlq.status!r}.",
            )
        now = datetime.now(timezone.utc)
        dlq.status = DeadLetterJobStatus.DISCARDED.value
        dlq.discarded_at = now
        dlq.resolution_note = note[:500] if note else None
        dlq.updated_at = now
        self._session.add(
            SecurityAuditLog(
                workspace_id=tenant.workspace_id,
                actor_user_id=tenant.user_id,
                action="ops.dlq_discarded",
                target_type="dead_letter_job",
                target_id=str(dlq.id),
                metadata_json={"task_name": dlq.task_name},
            )
        )
        await self._session.commit()
        await self._session.refresh(dlq)
        return self._to_dlq_response(dlq)

    # ------------------------------------------------------------------
    # In-App Feedback & Bug Triage
    # ------------------------------------------------------------------

    @staticmethod
    def _to_feedback_response(row: FeedbackSubmission) -> FeedbackResponse:
        return FeedbackResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            user_id=row.user_id,
            project_id=row.project_id,
            category=FeedbackCategory(row.category),
            severity=FeedbackSeverity(row.severity),
            title=row.title,
            description=row.description,
            page_route=row.page_route,
            correlation_id=row.correlation_id,
            status=FeedbackStatus(row.status),
            triage_note=row.triage_note,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    async def submit_feedback(
        self,
        *,
        payload: FeedbackCreateRequest,
        tenant: TenantContext,
    ) -> FeedbackResponse:
        if payload.project_id is not None:
            proj = (
                await self._session.execute(
                    select(Project.id).where(
                        Project.id == payload.project_id,
                        Project.workspace_id == tenant.workspace_id,
                    )
                )
            ).scalar_one_or_none()
            if proj is None:
                raise NotFoundError(code="project_not_found", message="Referenced project not found.")

        now = datetime.now(timezone.utc)
        row = FeedbackSubmission(
            workspace_id=tenant.workspace_id,
            user_id=tenant.user_id,
            project_id=payload.project_id,
            category=payload.category.value,
            severity=payload.severity.value,
            title=payload.title.strip(),
            description=payload.description.strip(),
            page_route=payload.page_route.strip() if payload.page_route else None,
            browser_info=payload.browser_info.strip() if payload.browser_info else None,
            correlation_id=correlation_id_ctx.get(),
            status=FeedbackStatus.OPEN.value,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return self._to_feedback_response(row)

    async def list_feedback(
        self,
        *,
        tenant: TenantContext,
        status_filter: FeedbackStatus | None = None,
        limit: int = 50,
    ) -> FeedbackListResponse:
        stmt = select(FeedbackSubmission).where(
            FeedbackSubmission.workspace_id == tenant.workspace_id
        )
        if status_filter is not None:
            stmt = stmt.where(FeedbackSubmission.status == status_filter.value)
        stmt = stmt.order_by(FeedbackSubmission.created_at.desc()).limit(max(1, min(200, limit)))
        rows = (await self._session.execute(stmt)).scalars().all()
        items = [self._to_feedback_response(r) for r in rows]
        return FeedbackListResponse(items=items, total=len(items))

    async def triage_feedback(
        self,
        *,
        feedback_id: uuid.UUID,
        payload: FeedbackTriageRequest,
        tenant: TenantContext,
    ) -> FeedbackResponse:
        row = (
            await self._session.execute(
                select(FeedbackSubmission).where(
                    FeedbackSubmission.id == feedback_id,
                    FeedbackSubmission.workspace_id == tenant.workspace_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(code="feedback_not_found", message="Feedback submission not found.")

        row.status = payload.status.value
        row.triage_note = payload.triage_note.strip() if payload.triage_note else row.triage_note
        row.triaged_by_user_id = tenant.user_id
        row.updated_at = datetime.now(timezone.utc)
        await self._session.commit()
        await self._session.refresh(row)
        return self._to_feedback_response(row)

    # ------------------------------------------------------------------
    # Deep Operational Health Check
    # ------------------------------------------------------------------

    async def run_deep_health_check(self, workspace_id: uuid.UUID | None = None) -> DeepHealthResponse:
        checks: list[DeepHealthCheckItem] = []
        overall = "ok"

        if self._db_manager is not None:
            db_res = await self._db_manager.ping()
            status_str = "ok" if db_res.status == DependencyState.UP else "error"
            if status_str != "ok":
                overall = "degraded"
            checks.append(
                DeepHealthCheckItem(
                    name="postgres",
                    status=status_str,
                    latency_ms=db_res.latency_ms,
                    detail=db_res.detail,
                )
            )

        active_workers = 0
        if self._redis_manager is not None:
            redis_res = await self._redis_manager.ping()
            status_str = "ok" if redis_res.status == DependencyState.UP else "error"
            if status_str != "ok":
                overall = "degraded"
            checks.append(
                DeepHealthCheckItem(
                    name="redis",
                    status=status_str,
                    latency_ms=redis_res.latency_ms,
                    detail=redis_res.detail,
                )
            )
            redis_client = getattr(self._redis_manager, "client", None)
            if redis_client is not None:
                try:
                    hb_keys = [k async for k in redis_client.scan_iter(match="worker:heartbeat:*", count=50)]
                    active_workers = len(hb_keys)
                except Exception:
                    active_workers = 0

        storage_mode = str(getattr(self._settings, "storage_backend", "local"))
        checks.append(
            DeepHealthCheckItem(
                name="storage",
                status="ok" if self._storage is not None else "error",
                detail=f"backend={storage_mode}",
            )
        )
        checks.append(
            DeepHealthCheckItem(
                name="malware_scanner",
                status="ok",
                detail=f"mode={getattr(self._settings, 'malware_scanner_mode', 'noop')}",
            )
        )
        checks.append(
            DeepHealthCheckItem(
                name="error_tracker",
                status="ok",
                detail=f"backend={getattr(self._settings, 'error_tracker_backend', 'null')}",
            )
        )

        dlq_stmt = select(func.count(DeadLetterJob.id)).where(
            DeadLetterJob.status == DeadLetterJobStatus.PENDING_REVIEW.value
        )
        if workspace_id is not None:
            dlq_stmt = dlq_stmt.where(DeadLetterJob.workspace_id == workspace_id)
        pending_dlq = int((await self._session.execute(dlq_stmt)).scalar_one() or 0)

        return DeepHealthResponse(
            overall_status=overall,
            env=str(getattr(self._settings, "env", "development")),
            version=str(getattr(self._settings, "api_version", "0.1.0")),
            checks=checks,
            pending_dead_letter_jobs=pending_dlq,
            active_worker_heartbeats=active_workers,
        )
