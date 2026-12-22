from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Header, Request, Response, status

from app.api.deps import get_style_coach_service
from app.api.deps_auth import require_permission
from app.api.v1.style_coach_schemas import (
    GenerateTemplateFromBlueprintResponse,
    StyleBlueprintCreateRequest,
    StyleBlueprintListResponse,
    StyleBlueprintResponse,
    StyleBlueprintUpdateRequest,
    StyleCoachingActionUpdateRequest,
    StyleCoachingReportListResponse,
    StyleCoachingReportResponse,
    StyleCoachingTriggerRequest,
    StyleCoachingTriggerResponse,
    StyleExtractTriggerRequest,
    StyleExtractTriggerResponse,
    StyleReferenceVideoResponse,
    StyleUsageSummaryResponse,
)
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.style_coach_service import StyleCoachService

router = APIRouter(tags=["style-coach"])


@router.post(
    "/style-blueprints",
    response_model=StyleBlueprintResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_style_blueprint(
    payload: StyleBlueprintCreateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleBlueprintResponse:
    return await service.create_blueprint(payload)


@router.get(
    "/style-blueprints",
    response_model=StyleBlueprintListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_style_blueprints(
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleBlueprintListResponse:
    return await service.list_blueprints()


@router.get(
    "/style-blueprints/{blueprint_id}",
    response_model=StyleBlueprintResponse,
    status_code=status.HTTP_200_OK,
)
async def get_style_blueprint(
    blueprint_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleBlueprintResponse:
    return await service.get_blueprint(blueprint_id)


@router.patch(
    "/style-blueprints/{blueprint_id}",
    response_model=StyleBlueprintResponse,
    status_code=status.HTTP_200_OK,
)
async def update_style_blueprint(
    blueprint_id: uuid.UUID,
    payload: StyleBlueprintUpdateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleBlueprintResponse:
    return await service.update_blueprint(blueprint_id, payload)


@router.delete(
    "/style-blueprints/{blueprint_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_style_blueprint(
    blueprint_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> Response:
    await service.delete_blueprint(blueprint_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/style-blueprints/{blueprint_id}/references",
    response_model=StyleReferenceVideoResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_style_reference_video(
    blueprint_id: uuid.UUID,
    request: Request,
    x_filename: str = Header(..., alias="X-Filename", min_length=1, max_length=255),
    content_type: str | None = Header(default=None, alias="Content-Type"),
    content_length: int | None = Header(default=None, alias="Content-Length", ge=0),
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleReferenceVideoResponse:
    return await service.upload_reference_video(
        blueprint_id,
        filename=x_filename,
        content_type=content_type,
        declared_size_bytes=content_length,
        chunks=request.stream(),
    )


@router.delete(
    "/style-blueprints/{blueprint_id}/references/{reference_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_style_reference_video(
    blueprint_id: uuid.UUID,
    reference_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.UPLOAD_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> Response:
    await service.delete_reference_video(blueprint_id, reference_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/style-blueprints/{blueprint_id}/extract",
    response_model=StyleExtractTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def extract_style_blueprint(
    blueprint_id: uuid.UUID,
    payload: StyleExtractTriggerRequest | None = Body(default=None),
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleExtractTriggerResponse:
    return await service.trigger_extraction(
        blueprint_id, payload or StyleExtractTriggerRequest()
    )


@router.post(
    "/style-blueprints/{blueprint_id}/generate-export-template",
    response_model=GenerateTemplateFromBlueprintResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_template_from_blueprint(
    blueprint_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.TEMPLATE_MANAGE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> GenerateTemplateFromBlueprintResponse:
    return await service.generate_export_template(blueprint_id)


@router.get(
    "/style-blueprints/{blueprint_id}/usage",
    response_model=StyleUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_style_blueprint_usage(
    blueprint_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleUsageSummaryResponse:
    return await service.get_blueprint_usage(blueprint_id)


@router.post(
    "/projects/{project_id}/style-coaching",
    response_model=StyleCoachingTriggerResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_style_coaching(
    project_id: uuid.UUID,
    payload: StyleCoachingTriggerRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.JOB_TRIGGER)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleCoachingTriggerResponse:
    return await service.trigger_coaching(project_id, payload)


@router.get(
    "/projects/{project_id}/style-coaching",
    response_model=StyleCoachingReportListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_project_style_coaching(
    project_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleCoachingReportListResponse:
    return await service.list_project_coaching_reports(project_id)


@router.get(
    "/style-coaching/{report_id}",
    response_model=StyleCoachingReportResponse,
    status_code=status.HTTP_200_OK,
)
async def get_style_coaching_report(
    report_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleCoachingReportResponse:
    return await service.get_coaching_report(report_id)


@router.patch(
    "/style-coaching/{report_id}/actions/{action_id}",
    response_model=StyleCoachingReportResponse,
    status_code=status.HTTP_200_OK,
)
async def update_style_coaching_action(
    report_id: uuid.UUID,
    action_id: str,
    payload: StyleCoachingActionUpdateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_WRITE)),
    service: StyleCoachService = Depends(get_style_coach_service),
) -> StyleCoachingReportResponse:
    return await service.update_coaching_action_status(report_id, action_id, payload)
