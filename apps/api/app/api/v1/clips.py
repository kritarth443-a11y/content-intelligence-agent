from __future__ import annotations

from typing import Literal
import uuid

from fastapi import APIRouter, Body, Depends, Query, status

from app.api.deps import get_clip_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    ClipCandidateListResponse,
    ClipCandidateResponse,
    ClipRunSummaryResponse,
    ClipRunTriggerResponse,
    ClipRunUsageSummaryResponse,
    DiscoverClipsRequest,
    ReviewClipRequest,
    UpdateClipBoundariesRequest,
)
from app.domain.ingestion import ClipReviewStatus
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.clip_service import ClipService

router = APIRouter(prefix="/videos", tags=["clips"])


@router.post(
    "/{video_id}/clips/discover",
    response_model=ClipRunTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_clip_discovery(
    video_id: uuid.UUID,
    payload: DiscoverClipsRequest | None = Body(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: ClipService = Depends(get_clip_service),
) -> ClipRunTriggerResponse:
    return await service.trigger_clip_discovery(video_id, payload or DiscoverClipsRequest())


@router.get(
    "/{video_id}/clips/status",
    response_model=ClipRunSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_clip_run_status(
    video_id: uuid.UUID,
    run_id: uuid.UUID | None = Query(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: ClipService = Depends(get_clip_service),
) -> ClipRunSummaryResponse:
    return await service.get_clip_run_status(video_id, run_id=run_id)


@router.get(
    "/{video_id}/clips",
    response_model=ClipCandidateListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_clip_candidates(
    video_id: uuid.UUID,
    run_id: uuid.UUID | None = Query(default=None),
    review_status: ClipReviewStatus | None = Query(default=None),
    include_suppressed: bool = Query(default=False),
    min_score: float | None = Query(default=None, ge=0.0, le=100.0),
    sort_by: Literal["rank_order", "overall_score", "start_ms"] = Query(default="rank_order"),
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: ClipService = Depends(get_clip_service),
) -> ClipCandidateListResponse:
    return await service.list_clips(
        video_id,
        run_id=run_id,
        review_status=review_status,
        include_suppressed=include_suppressed,
        min_score=min_score,
        sort_by=sort_by,
    )


@router.patch(
    "/{video_id}/clips/{clip_id}/boundaries",
    response_model=ClipCandidateResponse,
    status_code=status.HTTP_200_OK,
)
async def update_clip_boundaries(
    video_id: uuid.UUID,
    clip_id: uuid.UUID,
    payload: UpdateClipBoundariesRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.CLIP_REVIEW)),
    service: ClipService = Depends(get_clip_service),
) -> ClipCandidateResponse:
    return await service.update_clip_boundaries(video_id, clip_id, payload)


@router.post(
    "/{video_id}/clips/{clip_id}/reset-boundaries",
    response_model=ClipCandidateResponse,
    status_code=status.HTTP_200_OK,
)
async def reset_clip_boundaries(
    video_id: uuid.UUID,
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.CLIP_REVIEW)),
    service: ClipService = Depends(get_clip_service),
) -> ClipCandidateResponse:
    return await service.reset_clip_boundaries(video_id, clip_id)


@router.patch(
    "/{video_id}/clips/{clip_id}/review",
    response_model=ClipCandidateResponse,
    status_code=status.HTTP_200_OK,
)
async def review_clip_candidate(
    video_id: uuid.UUID,
    clip_id: uuid.UUID,
    payload: ReviewClipRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.CLIP_REVIEW)),
    service: ClipService = Depends(get_clip_service),
) -> ClipCandidateResponse:
    return await service.review_clip(video_id, clip_id, payload)


@router.get(
    "/{video_id}/clips/usage",
    response_model=ClipRunUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_clip_usage_summary(
    video_id: uuid.UUID,
    run_id: uuid.UUID | None = Query(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: ClipService = Depends(get_clip_service),
) -> ClipRunUsageSummaryResponse:
    return await service.get_usage_summary(video_id, run_id=run_id)
