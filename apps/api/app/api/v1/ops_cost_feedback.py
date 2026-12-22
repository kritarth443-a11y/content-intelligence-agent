from __future__ import annotations

import hmac
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.api.deps import get_app_settings, get_ops_service, get_storage_backend
from app.api.deps_auth import get_current_tenant, require_permission
from app.core.config import Settings
from app.core.exceptions import AppError
from app.domain.ingestion import DeadLetterJobStatus, FeedbackStatus
from app.domain.tenant import TenantContext
from app.infrastructure.storage.base import StorageBackend
from app.schemas.ops import (
    CostPolicyResponse,
    CostPolicyUpdateRequest,
    DeadLetterActionRequest,
    DeadLetterJobResponse,
    DeadLetterListResponse,
    DeepHealthResponse,
    FeedbackCreateRequest,
    FeedbackListResponse,
    FeedbackResponse,
    FeedbackTriageRequest,
    WorkspaceCostSummaryResponse,
)
from app.security.rbac import Permission
from app.security.tenant_storage import TenantStorageError, assert_storage_key_belongs_to_workspace
from app.services.ops_service import OpsService


class PresignedUploadRequest(BaseModel):
    storage_key: str = Field(min_length=3, max_length=512)
    content_type: str = Field(default="video/mp4", min_length=3, max_length=120)
    expires_in_seconds: int = Field(default=900, ge=60, le=900)


class PresignedUrlResponse(BaseModel):
    url: str
    method: str
    key: str
    expires_in_seconds: int
    headers: dict[str, str] | None = None

router = APIRouter(tags=["operations", "costs", "feedback"])


def _verify_ops_bearer_token(
    authorization: Annotated[str | None, Header(alias="Authorization")],
    settings: Settings,
) -> None:
    configured = getattr(settings, "ops_metrics_token", None)
    if not configured or not configured.strip():
        raise AppError(
            code="ops_metrics_unconfigured",
            message="OPS_METRICS_TOKEN is not configured.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(
            code="unauthorized_metrics",
            message="Valid Bearer OPS_METRICS_TOKEN is required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    supplied = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode("utf-8"), configured.strip().encode("utf-8")):
        raise AppError(
            code="unauthorized_metrics",
            message="Invalid OPS_METRICS_TOKEN credentials.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


@router.get("/ops/metrics", response_class=PlainTextResponse)
async def get_prometheus_metrics(
    request: Request,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    settings: Settings = Depends(get_app_settings),
) -> PlainTextResponse:
    _verify_ops_bearer_token(authorization, settings)
    collector = getattr(request.app.state, "metrics_collector", None)
    body = collector.prometheus_format() if collector is not None else ""
    return PlainTextResponse(content=body, media_type="text/plain; version=0.0.4; charset=utf-8")


@router.get("/ops/health/deep", response_model=DeepHealthResponse)
async def get_deep_health(
    tenant: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> DeepHealthResponse:
    return await service.run_deep_health_check(workspace_id=tenant.workspace_id)


@router.get("/ops/dead-letter-jobs", response_model=DeadLetterListResponse)
async def list_dead_letter_jobs(
    status_filter: DeadLetterJobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> DeadLetterListResponse:
    return await service.list_dead_letter_jobs(
        tenant=tenant, status_filter=status_filter, limit=limit
    )


@router.post("/ops/dead-letter-jobs/{dlq_id}/replay", response_model=DeadLetterJobResponse)
async def replay_dead_letter_job(
    dlq_id: uuid.UUID,
    payload: DeadLetterActionRequest | None = None,
    tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    _audit_guard: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> DeadLetterJobResponse:
    return await service.replay_dead_letter_job(
        dlq_id=dlq_id,
        tenant=tenant,
        note=payload.note if payload is not None else None,
    )


@router.post("/ops/dead-letter-jobs/{dlq_id}/discard", response_model=DeadLetterJobResponse)
async def discard_dead_letter_job(
    dlq_id: uuid.UUID,
    payload: DeadLetterActionRequest | None = None,
    tenant: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> DeadLetterJobResponse:
    return await service.discard_dead_letter_job(
        dlq_id=dlq_id,
        tenant=tenant,
        note=payload.note if payload is not None else None,
    )


@router.get(
    "/workspaces/{workspace_id}/cost-summary",
    response_model=WorkspaceCostSummaryResponse,
)
async def get_workspace_cost_summary(
    workspace_id: uuid.UUID,
    billing_period: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: OpsService = Depends(get_ops_service),
) -> WorkspaceCostSummaryResponse:
    return await service.get_cost_summary(
        workspace_id=workspace_id,
        tenant=tenant,
        billing_period=billing_period,
    )


@router.get("/workspaces/{workspace_id}/cost-summary/export")
async def export_workspace_cost_csv(
    workspace_id: uuid.UUID,
    billing_period: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: OpsService = Depends(get_ops_service),
) -> Response:
    csv_text = await service.export_cost_summary_csv(
        workspace_id=workspace_id,
        tenant=tenant,
        billing_period=billing_period,
    )
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="workspace-{workspace_id}-costs.csv"',
            "Cache-Control": "private, no-store",
        },
    )


@router.put(
    "/workspaces/{workspace_id}/cost-policy",
    response_model=CostPolicyResponse,
)
async def update_workspace_cost_policy(
    workspace_id: uuid.UUID,
    payload: CostPolicyUpdateRequest,
    tenant: TenantContext = Depends(require_permission(Permission.BILLING_MANAGE)),
    _ws_guard: TenantContext = Depends(require_permission(Permission.WORKSPACE_UPDATE)),
    service: OpsService = Depends(get_ops_service),
) -> CostPolicyResponse:
    return await service.update_cost_policy(
        workspace_id=workspace_id,
        payload=payload,
        tenant=tenant,
    )


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackCreateRequest,
    tenant: TenantContext = Depends(get_current_tenant),
    service: OpsService = Depends(get_ops_service),
) -> FeedbackResponse:
    return await service.submit_feedback(payload=payload, tenant=tenant)


@router.get("/ops/feedback", response_model=FeedbackListResponse)
async def list_feedback(
    status_filter: FeedbackStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    tenant: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> FeedbackListResponse:
    return await service.list_feedback(
        tenant=tenant, status_filter=status_filter, limit=limit
    )


@router.patch("/ops/feedback/{feedback_id}", response_model=FeedbackResponse)
async def triage_feedback(
    feedback_id: uuid.UUID,
    payload: FeedbackTriageRequest,
    tenant: TenantContext = Depends(require_permission(Permission.WORKSPACE_UPDATE)),
    _audit_guard: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    service: OpsService = Depends(get_ops_service),
) -> FeedbackResponse:
    return await service.triage_feedback(
        feedback_id=feedback_id,
        payload=payload,
        tenant=tenant,
    )


@router.post("/storage/presigned-upload", response_model=PresignedUrlResponse)
async def create_presigned_upload(
    payload: PresignedUploadRequest,
    tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    storage: StorageBackend = Depends(get_storage_backend),
    settings: Settings = Depends(get_app_settings),
) -> PresignedUrlResponse:
    try:
        assert_storage_key_belongs_to_workspace(
            payload.storage_key, tenant.workspace_id, allow_legacy_prefixes=False
        )
    except TenantStorageError as exc:
        raise AppError(
            code="invalid_storage_key",
            message=str(exc),
            status_code=status.HTTP_403_FORBIDDEN,
        ) from exc
    ttl = min(int(getattr(settings, "presigned_url_ttl_seconds", 900)), payload.expires_in_seconds)
    res = await storage.create_presigned_upload_url(
        payload.storage_key,
        content_type=payload.content_type,
        expires_in_seconds=ttl,
    )
    return PresignedUrlResponse(
        url=res.url,
        method=res.method,
        key=res.key,
        expires_in_seconds=res.expires_in_seconds,
        headers=res.headers,
    )


@router.get("/storage/presigned-download", response_model=PresignedUrlResponse)
async def create_presigned_download(
    storage_key: str = Query(min_length=3, max_length=512),
    filename: str | None = Query(default=None, max_length=120),
    expires_in_seconds: int = Query(default=900, ge=60, le=900),
    tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    storage: StorageBackend = Depends(get_storage_backend),
    settings: Settings = Depends(get_app_settings),
) -> PresignedUrlResponse:
    try:
        assert_storage_key_belongs_to_workspace(
            storage_key, tenant.workspace_id, allow_legacy_prefixes=False
        )
    except TenantStorageError as exc:
        raise AppError(
            code="invalid_storage_key",
            message=str(exc),
            status_code=status.HTTP_403_FORBIDDEN,
        ) from exc
    ttl = min(int(getattr(settings, "presigned_url_ttl_seconds", 900)), expires_in_seconds)
    res = await storage.create_presigned_download_url(
        storage_key,
        expires_in_seconds=ttl,
        filename=filename,
    )
    return PresignedUrlResponse(
        url=res.url,
        method=res.method,
        key=res.key,
        expires_in_seconds=res.expires_in_seconds,
        headers=res.headers,
    )
