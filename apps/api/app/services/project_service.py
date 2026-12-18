from __future__ import annotations

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import ProjectCreateRequest, ProjectListResponse, ProjectResponse
from app.core.exceptions import NotFoundError
from app.domain.ingestion import PipelineJobStatus
from app.infrastructure.db.models import ProcessingJob, Project, User, Video, VideoAsset, Workspace
from app.infrastructure.storage.base import StorageBackend

logger = logging.getLogger(__name__)

DEV_USER_EMAIL = "dev@local.workspace"
DEV_USER_NAME = "Local Dev Creator"
DEV_WORKSPACE_SLUG = "local-dev-workspace"
DEV_WORKSPACE_NAME = "Local Dev Workspace"


class ProjectService:
    """Manages projects under the Phase 3 dev user/workspace ownership hierarchy."""

    def __init__(self, session: AsyncSession, storage: StorageBackend) -> None:
        self._session = session
        self._storage = storage

    async def get_or_create_dev_context(self) -> tuple[User, Workspace]:
        user_stmt = select(User).where(User.email == DEV_USER_EMAIL)
        user = (await self._session.execute(user_stmt)).scalar_one_or_none()
        if user is None:
            user = User(email=DEV_USER_EMAIL, display_name=DEV_USER_NAME, is_active=True)
            self._session.add(user)
            await self._session.flush()

        ws_stmt = select(Workspace).where(Workspace.slug == DEV_WORKSPACE_SLUG)
        workspace = (await self._session.execute(ws_stmt)).scalar_one_or_none()
        if workspace is None:
            workspace = Workspace(
                owner_id=user.id,
                name=DEV_WORKSPACE_NAME,
                slug=DEV_WORKSPACE_SLUG,
            )
            self._session.add(workspace)
            await self._session.flush()

        return user, workspace

    async def create_project(self, payload: ProjectCreateRequest) -> ProjectResponse:
        user, workspace = await self.get_or_create_dev_context()
        project = Project(
            workspace_id=workspace.id,
            owner_id=user.id,
            title=payload.title.strip(),
            description=payload.description.strip(),
        )
        self._session.add(project)
        await self._session.commit()
        await self._session.refresh(project)
        return self._to_response(project, video_count=0, latest_job_status=None)

    async def list_projects(
        self,
        q: str | None = None,
        status: PipelineJobStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ProjectListResponse:
        _, workspace = await self.get_or_create_dev_context()
        stmt = select(Project).where(Project.workspace_id == workspace.id)
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            stmt = stmt.where(Project.title.ilike(pattern) | Project.description.ilike(pattern))

        stmt = stmt.order_by(Project.created_at.desc())
        projects = list((await self._session.execute(stmt)).scalars().all())

        items: list[ProjectResponse] = []
        for proj in projects:
            count_stmt = select(func.count(Video.id)).where(Video.project_id == proj.id)
            video_count = int((await self._session.execute(count_stmt)).scalar_one() or 0)

            job_stmt = (
                select(ProcessingJob.status)
                .where(ProcessingJob.project_id == proj.id)
                .order_by(ProcessingJob.created_at.desc())
                .limit(1)
            )
            latest_raw = (await self._session.execute(job_stmt)).scalar_one_or_none()
            latest_status = PipelineJobStatus(latest_raw) if latest_raw else None

            if status is not None and latest_status != status:
                continue
            items.append(self._to_response(proj, video_count=video_count, latest_job_status=latest_status))

        total = len(items)
        return ProjectListResponse(items=items[offset : offset + limit], total=total)

    async def get_project(self, project_id: uuid.UUID) -> ProjectResponse:
        _, workspace = await self.get_or_create_dev_context()
        project = await self._fetch_owned_project(project_id, workspace.id)

        count_stmt = select(func.count(Video.id)).where(Video.project_id == project.id)
        video_count = int((await self._session.execute(count_stmt)).scalar_one() or 0)

        job_stmt = (
            select(ProcessingJob.status)
            .where(ProcessingJob.project_id == project.id)
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        latest_raw = (await self._session.execute(job_stmt)).scalar_one_or_none()
        latest_status = PipelineJobStatus(latest_raw) if latest_raw else None
        return self._to_response(project, video_count=video_count, latest_job_status=latest_status)

    async def delete_project(self, project_id: uuid.UUID) -> None:
        _, workspace = await self.get_or_create_dev_context()
        project = await self._fetch_owned_project(project_id, workspace.id)

        asset_stmt = (
            select(VideoAsset.storage_key)
            .join(Video, VideoAsset.video_id == Video.id)
            .where(Video.project_id == project.id)
        )
        asset_keys = list((await self._session.execute(asset_stmt)).scalars().all())
        video_keys_stmt = select(Video.storage_key).where(
            Video.project_id == project.id, Video.storage_key.is_not(None)
        )
        video_keys = [k for k in (await self._session.execute(video_keys_stmt)).scalars().all() if k]

        await self._session.delete(project)
        await self._session.commit()

        for key in set(asset_keys + video_keys):
            try:
                await self._storage.delete(key)
            except Exception as exc:
                logger.warning(
                    "Failed to delete stored media key after project deletion",
                    extra={"extra_fields": {"storage_key": key, "error_type": type(exc).__name__}},
                )

    async def _fetch_owned_project(self, project_id: uuid.UUID, workspace_id: uuid.UUID) -> Project:
        stmt = select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
        project = (await self._session.execute(stmt)).scalar_one_or_none()
        if project is None:
            raise NotFoundError(code="project_not_found", message="Project not found.")
        return project

    @staticmethod
    def _to_response(
        project: Project,
        *,
        video_count: int,
        latest_job_status: PipelineJobStatus | None,
    ) -> ProjectResponse:
        return ProjectResponse(
            id=project.id,
            workspace_id=project.workspace_id,
            title=project.title,
            description=project.description,
            video_count=video_count,
            latest_job_status=latest_job_status,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
