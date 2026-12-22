from __future__ import annotations

from typing import Literal
import uuid

from fastapi import APIRouter, Body, Depends, Query, Response, status

from app.api.deps import get_publishing_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    ApprovePublishingRequest,
    GeneratePublishingRequest,
    PublishingPackageListResponse,
    PublishingPackageResponse,
    PublishingPackageTriggerResponse,
    PublishingRevisionListResponse,
    PublishingUsageSummaryResponse,
    RegeneratePublishingRequest,
    RevertPublishingRequest,
    UpdatePublishingDraftRequest,
)
from app.domain.ingestion import PublishingApprovalStatus
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.publishing_service import PublishingService

router = APIRouter(tags=["publishing"])


@router.post(
    "/clips/{clip_id}/publishing/generate",
    response_model=PublishingPackageTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_clip_publishing(
    clip_id: uuid.UUID,
    payload: GeneratePublishingRequest | None = Body(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageTriggerResponse:
    return await service.trigger_generate_publishing(
        clip_id, payload or GeneratePublishingRequest()
    )


@router.post(
    "/clips/{clip_id}/publishing/regenerate",
    response_model=PublishingPackageTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def regenerate_clip_publishing(
    clip_id: uuid.UUID,
    payload: RegeneratePublishingRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageTriggerResponse:
    return await service.regenerate_publishing(clip_id, payload)


@router.get(
    "/clips/{clip_id}/publishing",
    response_model=PublishingPackageResponse,
    status_code=status.HTTP_200_OK,
)
async def get_clip_publishing(
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageResponse:
    return await service.get_latest_for_clip(clip_id)


@router.get(
    "/clips/{clip_id}/publishing/revisions",
    response_model=PublishingRevisionListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_clip_publishing_revisions(
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingRevisionListResponse:
    return await service.list_revisions(clip_id)


@router.patch(
    "/clips/{clip_id}/publishing",
    response_model=PublishingPackageResponse,
    status_code=status.HTTP_200_OK,
)
async def save_clip_publishing_draft(
    clip_id: uuid.UUID,
    payload: UpdatePublishingDraftRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PUBLISHING_EDIT)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageResponse:
    return await service.save_draft(clip_id, payload)


@router.post(
    "/clips/{clip_id}/publishing/approval",
    response_model=PublishingPackageResponse,
    status_code=status.HTTP_200_OK,
)
async def update_clip_publishing_approval(
    clip_id: uuid.UUID,
    payload: ApprovePublishingRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PUBLISHING_EDIT)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageResponse:
    return await service.update_approval(clip_id, payload)


@router.post(
    "/clips/{clip_id}/publishing/revert",
    response_model=PublishingPackageResponse,
    status_code=status.HTTP_200_OK,
)
async def revert_clip_publishing(
    clip_id: uuid.UUID,
    payload: RevertPublishingRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PUBLISHING_EDIT)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageResponse:
    return await service.revert_package(clip_id, payload)


@router.get(
    "/clips/{clip_id}/publishing/export",
    status_code=status.HTTP_200_OK,
)
async def export_clip_publishing(
    clip_id: uuid.UUID,
    format: Literal["md", "txt", "json"] = Query(default="md"),
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> Response:
    content, media_type, filename = await service.export_clip_package(clip_id, fmt=format)
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/clips/{clip_id}/publishing/usage",
    response_model=PublishingUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_clip_publishing_usage(
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingUsageSummaryResponse:
    return await service.get_clip_usage_summary(clip_id)


@router.get(
    "/projects/{project_id}/publishing",
    response_model=PublishingPackageListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_project_publishing_packages(
    project_id: uuid.UUID,
    video_id: uuid.UUID | None = Query(default=None),
    approval_status: PublishingApprovalStatus | None = Query(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingPackageListResponse:
    return await service.list_project_packages(
        project_id,
        video_id=video_id,
        approval_status=approval_status,
    )


@router.get(
    "/projects/{project_id}/publishing/export",
    status_code=status.HTTP_200_OK,
)
async def export_project_publishing_bundle(
    project_id: uuid.UUID,
    format: Literal["md", "txt", "json"] = Query(default="md"),
    _tenant: TenantContext = Depends(require_permission(Permission.MEDIA_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> Response:
    content, media_type, filename = await service.export_project_bundle(project_id, fmt=format)
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/projects/{project_id}/publishing/usage",
    response_model=PublishingUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_project_publishing_usage(
    project_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.USAGE_READ)),
    service: PublishingService = Depends(get_publishing_service),
) -> PublishingUsageSummaryResponse:
    return await service.get_project_usage_summary(project_id)
