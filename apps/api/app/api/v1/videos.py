from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import get_video_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import VideoAssetsSummaryResponse, VideoListResponse, VideoResponse
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.video_service import VideoService

router = APIRouter(tags=["videos"])


@router.get(
    "/projects/{project_id}/videos",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_project_videos(
    project_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: VideoService = Depends(get_video_service),
) -> VideoListResponse:
    return await service.list_project_videos(project_id)


@router.get("/videos/{video_id}", response_model=VideoResponse, status_code=status.HTTP_200_OK)
async def get_video(
    video_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: VideoService = Depends(get_video_service),
) -> VideoResponse:
    return await service.get_video(video_id)


@router.get(
    "/videos/{video_id}/assets",
    response_model=VideoAssetsSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_video_assets(
    video_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: VideoService = Depends(get_video_service),
) -> VideoAssetsSummaryResponse:
    return await service.get_video_assets(video_id)
