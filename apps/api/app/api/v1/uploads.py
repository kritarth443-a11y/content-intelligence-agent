from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import get_upload_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    UploadCompleteResponse,
    UploadInitiateRequest,
    UploadInitiateResponse,
    UploadStreamResponse,
)
from app.domain.ingestion import VideoStatus
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.upload_service import UploadService

router = APIRouter(tags=["uploads"])


@router.post(
    "/projects/{project_id}/uploads/initiate",
    response_model=UploadInitiateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initiate_upload(
    project_id: uuid.UUID,
    payload: UploadInitiateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> UploadInitiateResponse:
    return await service.initiate_upload(project_id, payload)


@router.put(
    "/uploads/{upload_id}/stream",
    response_model=UploadStreamResponse,
    status_code=status.HTTP_200_OK,
)
async def stream_upload(
    upload_id: uuid.UUID,
    request: Request,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> UploadStreamResponse:
    return await service.stream_upload(upload_id, request.stream())


@router.post(
    "/uploads/{upload_id}/complete",
    response_model=UploadCompleteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def complete_upload(
    upload_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> UploadCompleteResponse:
    return await service.complete_upload(upload_id)


@router.post(
    "/uploads/{upload_id}/cancel",
    status_code=status.HTTP_200_OK,
)
async def cancel_upload(
    upload_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> dict[str, str]:
    cancelled_status: VideoStatus = await service.cancel_upload(upload_id)
    return {"upload_id": str(upload_id), "status": cancelled_status.value}
