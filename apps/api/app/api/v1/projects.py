from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_project_service
from app.api.deps_auth import require_permission
from app.api.v1.schemas import ProjectCreateRequest, ProjectListResponse, ProjectResponse
from app.domain.ingestion import PipelineJobStatus
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.project_service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_WRITE)),
    service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    return await service.create_project(payload)


@router.get("", response_model=ProjectListResponse, status_code=status.HTTP_200_OK)
async def list_projects(
    q: str | None = Query(default=None, max_length=200),
    job_status: PipelineJobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: ProjectService = Depends(get_project_service),
) -> ProjectListResponse:
    return await service.list_projects(q=q, status=job_status, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectResponse, status_code=status.HTTP_200_OK)
async def get_project(
    project_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_READ)),
    service: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    return await service.get_project(project_id)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID,
    _tenant: TenantContext = Depends(require_permission(Permission.PROJECT_DELETE)),
    service: ProjectService = Depends(get_project_service),
) -> Response:
    await service.delete_project(project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
