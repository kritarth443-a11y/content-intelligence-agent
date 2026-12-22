from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    JobEventResponse,
    ProcessingJobResponse,
    VideoAssetResponse,
    VideoAssetsSummaryResponse,
    VideoListResponse,
    VideoMetadataResponse,
    VideoResponse,
)
from app.core.exceptions import NotFoundError
from app.domain.ingestion import PipelineJobStatus, VideoAssetKind, VideoStatus
from app.domain.tenant import TenantContext
from app.domain.validation import is_retryable_job_error
from app.infrastructure.db.models import JobEvent, ProcessingJob, Project, Video, VideoAsset
from app.infrastructure.storage.base import StorageBackend
from app.services.project_service import ProjectService


class VideoService:
    """Queries videos, extracted technical metadata, assets, and job histories."""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageBackend,
        tenant: TenantContext | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._tenant = tenant

    async def list_project_videos(self, project_id: uuid.UUID) -> VideoListResponse:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        await project_service.get_project(project_id)

        stmt = select(Video).where(Video.project_id == project_id).order_by(Video.created_at.desc())
        videos = list((await self._session.execute(stmt)).scalars().all())
        items = [await self._build_video_response(video) for video in videos]
        return VideoListResponse(items=items, total=len(items))

    async def get_video(self, video_id: uuid.UUID) -> VideoResponse:
        video = await self._require_owned_video(video_id)
        return await self._build_video_response(video)

    async def get_video_assets(self, video_id: uuid.UUID) -> VideoAssetsSummaryResponse:
        video_res = await self.get_video(video_id)
        return VideoAssetsSummaryResponse(
            video_id=video_res.id,
            video_status=video_res.status,
            has_audio=video_res.metadata.has_audio,
            missing_audio=video_res.missing_audio,
            audio_asset_ready=video_res.audio_asset_ready,
            metadata=video_res.metadata,
            assets=video_res.assets,
        )

    async def _require_owned_video(self, video_id: uuid.UUID) -> Video:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        _, workspace_id = await project_service.resolve_workspace_ids()
        stmt = (
            select(Video)
            .join(Project, Video.project_id == Project.id)
            .where(Video.id == video_id, Project.workspace_id == workspace_id)
        )
        video = (await self._session.execute(stmt)).scalar_one_or_none()
        if video is None:
            raise NotFoundError(code="video_not_found", message="Video not found.")
        return video

    async def get_job(self, job_id: uuid.UUID) -> ProcessingJobResponse:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        _, workspace_id = await project_service.resolve_workspace_ids()
        stmt = (
            select(ProcessingJob)
            .join(Project, ProcessingJob.project_id == Project.id)
            .where(ProcessingJob.id == job_id, Project.workspace_id == workspace_id)
        )
        job = (await self._session.execute(stmt)).scalar_one_or_none()
        if job is None:
            raise NotFoundError(code="job_not_found", message="Processing job not found.")

        events = await self.list_job_events(job_id)
        return ProcessingJobResponse(
            id=job.id,
            project_id=job.project_id,
            video_id=job.video_id,
            job_type=job.job_type,
            arq_job_id=job.arq_job_id,
            status=PipelineJobStatus(job.status),
            stage=job.stage,
            percent=job.percent,
            attempt=job.attempt,
            max_attempts=job.max_attempts,
            error_code=job.error_code,
            error_detail=job.error_detail or job.error_message,
            retryable=is_retryable_job_error(job.error_code),
            started_at=job.started_at,
            completed_at=job.completed_at,
            created_at=job.created_at,
            updated_at=job.updated_at,
            events=events,
        )

    async def list_job_events(self, job_id: uuid.UUID) -> list[JobEventResponse]:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        _, workspace_id = await project_service.resolve_workspace_ids()
        job_stmt = (
            select(ProcessingJob.id)
            .join(Project, ProcessingJob.project_id == Project.id)
            .where(ProcessingJob.id == job_id, Project.workspace_id == workspace_id)
        )
        exists = (await self._session.execute(job_stmt)).scalar_one_or_none()
        if exists is None:
            raise NotFoundError(code="job_not_found", message="Processing job not found.")

        stmt = select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.created_at.asc())
        events = list((await self._session.execute(stmt)).scalars().all())
        return [
            JobEventResponse(
                id=ev.id,
                job_id=ev.job_id,
                video_id=ev.video_id,
                status=PipelineJobStatus(ev.status),
                stage=ev.stage,
                message=ev.message,
                detail_json=ev.detail_json,
                created_at=ev.created_at,
            )
            for ev in events
        ]

    async def _build_video_response(self, video: Video) -> VideoResponse:
        assets_stmt = select(VideoAsset).where(VideoAsset.video_id == video.id)
        assets = list((await self._session.execute(assets_stmt)).scalars().all())
        audio_asset_ready = any(a.asset_kind == VideoAssetKind.AUDIO.value for a in assets)
        missing_audio = video.has_audio is False
        return VideoResponse(
            id=video.id,
            project_id=video.project_id,
            original_filename=video.original_filename,
            content_type=video.content_type,
            extension=video.extension,
            file_size_bytes=video.file_size_bytes,
            sha256=video.sha256,
            status=VideoStatus(video.status),
            storage_key=video.storage_key,
            metadata=VideoMetadataResponse(
                duration_ms=video.duration_ms,
                width=video.width,
                height=video.height,
                fps=video.fps,
                aspect_ratio=video.aspect_ratio,
                video_codec=video.video_codec,
                audio_codec=video.audio_codec,
                bitrate_kbps=video.bitrate_kbps,
                has_audio=video.has_audio,
                audio_channels=video.audio_channels,
                audio_sample_rate=video.audio_sample_rate,
            ),
            assets=[
                VideoAssetResponse(
                    id=a.id,
                    asset_kind=VideoAssetKind(a.asset_kind),
                    storage_key=a.storage_key,
                    mime_type=a.mime_type,
                    file_size_bytes=a.file_size_bytes,
                    sha256=a.sha256,
                    created_at=a.created_at,
                )
                for a in assets
            ],
            has_audio_asset=audio_asset_ready,
            audio_asset_ready=audio_asset_ready,
            missing_audio=missing_audio,
            error_message=video.error_message,
            created_at=video.created_at,
            updated_at=video.updated_at,
        )
