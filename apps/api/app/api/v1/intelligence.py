from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Path as FastAPIPath, status

from app.api.deps import get_intelligence_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    AnalyzeContentRequest,
    ContentAnalysisDetailResponse,
    ContentAnalysisSummaryResponse,
    ContentAnalysisTriggerResponse,
    FindingReviewRequest,
    FindingReviewResponse,
    LLMUsageSummaryResponse,
)
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.intelligence_service import IntelligenceService

router = APIRouter(prefix="/videos", tags=["intelligence"])


@router.post(
    "/{video_id}/analyze",
    response_model=ContentAnalysisTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_content_analysis(
    video_id: uuid.UUID,
    payload: AnalyzeContentRequest | None = Body(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> ContentAnalysisTriggerResponse:
    return await service.trigger_analysis(video_id, payload or AnalyzeContentRequest())


@router.get(
    "/{video_id}/analysis/status",
    response_model=ContentAnalysisSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_content_analysis_status(
    video_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> ContentAnalysisSummaryResponse:
    return await service.get_analysis_status(video_id)


@router.get(
    "/{video_id}/analysis",
    response_model=ContentAnalysisDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_content_analysis(
    video_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> ContentAnalysisDetailResponse:
    return await service.get_full_analysis(video_id)


@router.patch(
    "/{video_id}/analysis/findings/{finding_id}",
    response_model=FindingReviewResponse,
    status_code=status.HTTP_200_OK,
)
async def review_analysis_finding(
    video_id: uuid.UUID,
    payload: FindingReviewRequest,
    finding_id: str = FastAPIPath(min_length=1, max_length=64),
    _tenant: TenantContext = Depends(require_permission(Permission.CLIP_REVIEW)),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> FindingReviewResponse:
    return await service.review_finding(video_id, finding_id, payload)


@router.get(
    "/{video_id}/analysis/usage",
    response_model=LLMUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_analysis_usage_summary(
    video_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> LLMUsageSummaryResponse:
    return await service.get_usage_summary(video_id)
