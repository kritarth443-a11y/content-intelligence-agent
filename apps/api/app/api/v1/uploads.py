from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Request, status

from app.api.deps import get_upload_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    UploadCompleteResponse,
    UploadInitiateRequest,
    UploadInitiateResponse,
    UploadStreamResponse,
)
from app.core.exceptions import AppError
from app.domain.india import parse_upload_offset_header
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
    x_upload_offset: str | None = Header(default=None, alias="X-Upload-Offset"),
    content_range: str | None = Header(default=None, alias="Content-Range"),
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> UploadStreamResponse:
    try:
        offset = parse_upload_offset_header(
            x_upload_offset=x_upload_offset,
            content_range=content_range,
        )
    except ValueError as exc:
        raise AppError(
            code="invalid_upload_offset",
            message=str(exc),
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc
    _ = offset  # Validated resumable offset metadata; single-shot PUT remains compatible.
    return await service.stream_upload(upload_id, request.stream())


@router.post(
    "/projects/{project_id}/uploads/presign-direct",
    status_code=status.HTTP_201_CREATED,
)
async def presign_direct_upload(
    project_id: uuid.UUID,
    payload: UploadInitiateRequest,
    tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> dict[str, object]:
    storage_backend = getattr(service._settings, "storage_backend", "local")
    if storage_backend not in {"s3", "r2"}:
        raise AppError(
            code="PRESIGNED_URLS_REQUIRE_OBJECT_STORAGE",
            message="Direct-to-R2 presigned uploads require STORAGE_BACKEND=s3/r2.",
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            details={"fallback_mode": "api_stream"},
        )
    init = await service.initiate_upload(project_id, payload)
    video_key = f"workspaces/{tenant.workspace_id}/projects/{project_id}/videos/{init.video_id}/{payload.filename}"
    presigned = service._storage.generate_presigned_url(
        video_key,
        method="PUT",
        expires_in_seconds=min(900, int(getattr(service._settings, "presigned_url_ttl_seconds", 900))),
    )
    return {
        "upload_id": str(init.upload_id),
        "video_id": str(init.video_id),
        "upload_mode": "direct_r2_presigned",
        "presigned_url": presigned.url,
        "expires_at": presigned.expires_at.isoformat(),
        "required_headers": {"Content-Type": payload.content_type or "video/mp4"},
    }


@router.post(
    "/uploads/{upload_id}/complete-direct",
    response_model=UploadCompleteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def complete_direct_upload(
    upload_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: UploadService = Depends(get_upload_service),
) -> UploadCompleteResponse:
    return await service.complete_upload(upload_id)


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
