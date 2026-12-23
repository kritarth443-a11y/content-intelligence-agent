from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, File, Form, Header, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse

from app.api.deps import get_export_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import (
    BrandAssetListResponse,
    BrandAssetResponse,
    ExportJobListResponse,
    ExportJobResponse,
    ExportJobTriggerResponse,
    ExportTemplateCreateRequest,
    ExportTemplateListResponse,
    ExportTemplateResponse,
    ExportTemplateUpdateRequest,
    SubtitleTrackResponse,
    TriggerExportRequest,
    UpdateSubtitleTrackRequest,
)
from app.domain.editing_rules import RangeNotSatisfiableError
from app.domain.ingestion import BrandAssetType, ExportJobStatus
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.export_service import ExportService

router = APIRouter(tags=["exports"])


# ---------------------------------------------------------------------------
# Brand Assets
# ---------------------------------------------------------------------------


@router.post(
    "/brand-assets",
    response_model=BrandAssetResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_brand_asset(
    asset_type: BrandAssetType = Form(...),
    name: str = Form(..., min_length=1, max_length=160),
    project_id: uuid.UUID | None = Form(default=None),
    file: UploadFile = File(...),
    _tenant: TenantContext = Depends(require_permission(Permission.BRAND_MANAGE)),
    service: ExportService = Depends(get_export_service),
) -> BrandAssetResponse:
    return await service.upload_brand_asset(
        asset_type=asset_type,
        name=name,
        project_id=project_id,
        upload_file=file,
    )


@router.get(
    "/brand-assets",
    response_model=BrandAssetListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_brand_assets(
    asset_type: BrandAssetType | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> BrandAssetListResponse:
    return await service.list_brand_assets(asset_type=asset_type, project_id=project_id)


@router.delete(
    "/brand-assets/{asset_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_brand_asset(
    asset_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.BRAND_MANAGE)),
    service: ExportService = Depends(get_export_service),
) -> Response:
    await service.delete_brand_asset(asset_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Export Templates
# ---------------------------------------------------------------------------


@router.get(
    "/export-templates",
    response_model=ExportTemplateListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_export_templates(
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> ExportTemplateListResponse:
    return await service.list_templates()


@router.post(
    "/export-templates",
    response_model=ExportTemplateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_export_template(
    payload: ExportTemplateCreateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.TEMPLATE_MANAGE)),
    service: ExportService = Depends(get_export_service),
) -> ExportTemplateResponse:
    return await service.create_template(payload)


@router.patch(
    "/export-templates/{template_id}",
    response_model=ExportTemplateResponse,
    status_code=status.HTTP_200_OK,
)
async def update_export_template(
    template_id: uuid.UUID,
    payload: ExportTemplateUpdateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.TEMPLATE_MANAGE)),
    service: ExportService = Depends(get_export_service),
) -> ExportTemplateResponse:
    return await service.update_template(template_id, payload)


@router.delete(
    "/export-templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_export_template(
    template_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.TEMPLATE_MANAGE)),
    service: ExportService = Depends(get_export_service),
) -> Response:
    await service.delete_template(template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Subtitle Tracks
# ---------------------------------------------------------------------------


@router.get(
    "/clips/{clip_id}/subtitles",
    response_model=SubtitleTrackResponse,
    status_code=status.HTTP_200_OK,
)
async def get_clip_subtitles(
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> SubtitleTrackResponse:
    return await service.get_subtitle_track(clip_id)


@router.patch(
    "/clips/{clip_id}/subtitles",
    response_model=SubtitleTrackResponse,
    status_code=status.HTTP_200_OK,
)
async def save_clip_subtitles(
    clip_id: uuid.UUID,
    payload: UpdateSubtitleTrackRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.SUBTITLE_EDIT)),
    service: ExportService = Depends(get_export_service),
) -> SubtitleTrackResponse:
    return await service.save_subtitle_track(clip_id, payload)


@router.post(
    "/clips/{clip_id}/subtitles/reset",
    response_model=SubtitleTrackResponse,
    status_code=status.HTTP_200_OK,
)
async def reset_clip_subtitles(
    clip_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.SUBTITLE_EDIT)),
    service: ExportService = Depends(get_export_service),
) -> SubtitleTrackResponse:
    return await service.reset_subtitle_track(clip_id)


@router.get(
    "/clips/{clip_id}/subtitles/srt",
    status_code=status.HTTP_200_OK,
)
async def download_clip_subtitles_srt(
    clip_id: uuid.UUID,
    script: str = Query(default="native", pattern=r"^(native|romanized)$"),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> Response:
    content, filename = await service.export_clip_srt(clip_id)
    if script == "romanized":
        track = await service.get_subtitle_track(clip_id)
        romanized = getattr(track, "romanized_cues", None)
        if romanized:
            from app.domain.india import format_subtitle_cues_to_srt

            content = format_subtitle_cues_to_srt(romanized)
            filename = filename.replace(".srt", ".romanized.srt")
    return Response(
        content=content.encode("utf-8"),
        media_type="application/x-subrip; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------------------------------------------------------------------------
# Export Jobs & Range-Capable Downloads
# ---------------------------------------------------------------------------


@router.post(
    "/clips/{clip_id}/exports",
    response_model=ExportJobTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_clip_export(
    clip_id: uuid.UUID,
    payload: TriggerExportRequest | None = Body(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobTriggerResponse:
    return await service.trigger_export(clip_id, payload or TriggerExportRequest())


@router.get(
    "/clips/{clip_id}/exports",
    response_model=ExportJobListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_clip_exports(
    clip_id: uuid.UUID,
    status_filter: ExportJobStatus | None = Query(default=None, alias="status"),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobListResponse:
    return await service.list_exports(clip_id=clip_id, status_filter=status_filter)


@router.get(
    "/projects/{project_id}/exports",
    response_model=ExportJobListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_project_exports(
    project_id: uuid.UUID,
    status_filter: ExportJobStatus | None = Query(default=None, alias="status"),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobListResponse:
    return await service.list_exports(project_id=project_id, status_filter=status_filter)


@router.get(
    "/exports",
    response_model=ExportJobListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_all_exports(
    project_id: uuid.UUID | None = Query(default=None),
    clip_id: uuid.UUID | None = Query(default=None),
    status_filter: ExportJobStatus | None = Query(default=None, alias="status"),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobListResponse:
    return await service.list_exports(
        project_id=project_id, clip_id=clip_id, status_filter=status_filter
    )


@router.get(
    "/exports/{export_id}",
    response_model=ExportJobResponse,
    status_code=status.HTTP_200_OK,
)
async def get_export_job(
    export_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobResponse:
    return await service.get_export(export_id)


@router.post(
    "/exports/{export_id}/cancel",
    response_model=ExportJobResponse,
    status_code=status.HTTP_200_OK,
)
async def cancel_export_job(
    export_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobResponse:
    return await service.cancel_export(export_id)


@router.post(
    "/exports/{export_id}/retry",
    response_model=ExportJobTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_export_job(
    export_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: ExportService = Depends(get_export_service),
) -> ExportJobTriggerResponse:
    return await service.retry_export(export_id)


@router.delete(
    "/exports/{export_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_export_job(
    export_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_DELETE)),
    service: ExportService = Depends(get_export_service),
) -> Response:
    await service.delete_export(export_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/exports/{export_id}/download")
async def download_exported_video(
    export_id: uuid.UUID,
    download: bool = Query(default=False),
    range_header: str | None = Header(default=None, alias="Range"),
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> Response:
    try:
        descriptor = await service.prepare_video_download(export_id, range_header=range_header)
    except RangeNotSatisfiableError as exc:
        return JSONResponse(
            status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
            content={"error": {"code": "range_not_satisfiable", "message": exc.message}},
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes */{exc.total_size}",
            },
        )

    disposition = "attachment" if download else "inline"
    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f'{disposition}; filename="{descriptor.filename}"',
    }

    if descriptor.byte_range is not None:
        start, end = descriptor.byte_range
        content_length = end - start + 1
        headers["Content-Range"] = f"bytes {start}-{end}/{descriptor.total_size}"
        headers["Content-Length"] = str(content_length)
        return StreamingResponse(
            service.stream_descriptor(descriptor),
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=descriptor.media_type,
            headers=headers,
        )

    headers["Content-Length"] = str(descriptor.total_size)
    return StreamingResponse(
        service.stream_descriptor(descriptor),
        status_code=status.HTTP_200_OK,
        media_type=descriptor.media_type,
        headers=headers,
    )


@router.get("/exports/{export_id}/subtitles.srt")
async def download_exported_srt_sidecar(
    export_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.EXPORT_READ)),
    service: ExportService = Depends(get_export_service),
) -> StreamingResponse:
    descriptor = await service.prepare_srt_download(export_id)
    return StreamingResponse(
        service.stream_descriptor(descriptor),
        status_code=status.HTTP_200_OK,
        media_type=descriptor.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{descriptor.filename}"',
            "Content-Length": str(descriptor.total_size),
        },
    )
