from __future__ import annotations

from collections.abc import AsyncIterator
import hashlib
import logging
import uuid

from fastapi import status as http_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas import (
    JobEventResponse,
    ProcessingJobResponse,
    UploadCompleteResponse,
    UploadInitiateRequest,
    UploadInitiateResponse,
    UploadStreamResponse,
)
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
)
from app.domain.ingestion import PipelineJobStatus, VideoAssetKind, VideoStatus
from app.domain.jobs import JobDispatcher, ProbeMetadataJobPayload
from app.domain.tenant import TenantContext
from app.domain.validation import (
    UploadValidationError,
    is_retryable_job_error,
    validate_declared_upload,
    validate_job_transition,
    validate_video_magic_bytes,
)
from app.infrastructure.db.models import JobEvent, ProcessingJob, Project, SecurityAuditLog, Video, VideoAsset
from app.infrastructure.storage.base import StorageBackend
from app.infrastructure.storage.keys import (
    generate_staging_storage_key,
    generate_video_storage_key,
)
from app.security.tenant_storage import assert_storage_key_belongs_to_workspace
from app.services.malware_scan import (
    MalwareDetectedError,
    MalwareScanner,
    MalwareScannerUnavailableError,
    NoOpDevMalwareScanner,
)
from app.services.project_service import ProjectService
from app.services.quotas import QuotaService

logger = logging.getLogger(__name__)


class UploadService:
    """Handles validated streaming video uploads, duplicate detection, and job enqueueing."""

    def __init__(
        self,
        session: AsyncSession,
        storage: StorageBackend,
        dispatcher: JobDispatcher,
        settings: Settings,
        tenant: TenantContext | None = None,
        malware_scanner: MalwareScanner | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._dispatcher = dispatcher
        self._settings = settings
        self._tenant = tenant
        self._malware_scanner = malware_scanner or NoOpDevMalwareScanner()

    async def initiate_upload(
        self,
        project_id: uuid.UUID,
        payload: UploadInitiateRequest,
    ) -> UploadInitiateResponse:
        project = await self._require_owned_project(project_id)
        if self._tenant is not None:
            quotas = QuotaService(self._session)
            await quotas.check_storage_capacity(
                project.workspace_id, payload.file_size_bytes or 0
            )
            await quotas.reserve_monthly_video(project.workspace_id)

        try:
            ext, mime = validate_declared_upload(
                filename=payload.filename,
                content_type=payload.content_type,
                declared_size_bytes=payload.file_size_bytes,
                max_upload_bytes=self._settings.max_upload_bytes,
            )
        except UploadValidationError as exc:
            if self._tenant is not None:
                await QuotaService(self._session).release_monthly_video(project.workspace_id)
            raise AppError(code=exc.code, message=exc.message, status_code=exc.status_code) from exc

        video_id = uuid.uuid4()
        staging_key = generate_staging_storage_key(
            project.id, video_id, ext, workspace_id=project.workspace_id
        )
        video = Video(
            id=video_id,
            project_id=project.id,
            original_filename=payload.filename.strip()[:255],
            content_type=mime,
            extension=ext,
            file_size_bytes=payload.file_size_bytes or 0,
            status=VideoStatus.UPLOADED.value,
            storage_key=staging_key,
        )
        self._session.add(video)
        await self._session.commit()

        return UploadInitiateResponse(
            upload_id=video.id,
            video_id=video.id,
            project_id=project.id,
            extension=ext,
            content_type=mime,
            status=VideoStatus.UPLOADED,
            staging_key=staging_key,
        )

    async def stream_upload(
        self,
        upload_id: uuid.UUID,
        chunks: AsyncIterator[bytes],
    ) -> UploadStreamResponse:
        video = await self._require_owned_video(upload_id)
        if video.status != VideoStatus.UPLOADED.value:
            raise ConflictError(
                code="invalid_upload_state",
                message=f"Cannot stream bytes while video status is {video.status!r}.",
            )

        staging_key = video.storage_key or generate_staging_storage_key(
            video.project_id, video.id, video.extension
        )
        max_bytes = self._settings.max_upload_bytes
        header_buf = bytearray()
        header_checked = False
        scan_buf = bytearray()
        scan_cap = 1024 * 1024
        hasher = hashlib.sha256()
        total_bytes = 0

        async def _validated_chunks() -> AsyncIterator[bytes]:
            nonlocal header_checked, total_bytes
            async for chunk in chunks:
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise PayloadTooLargeError(
                        f"Upload stream exceeded max size limit of {max_bytes} bytes."
                    )
                if not header_checked:
                    header_buf.extend(chunk[: 64 - len(header_buf)])
                    if len(header_buf) >= 12:
                        validate_video_magic_bytes(bytes(header_buf), video.extension)
                        header_checked = True
                if len(scan_buf) < scan_cap:
                    scan_buf.extend(chunk[: scan_cap - len(scan_buf)])
                hasher.update(chunk)
                yield chunk

            if total_bytes <= 0:
                raise UploadValidationError(
                    code="empty_upload",
                    message="Uploaded stream contains 0 bytes.",
                    status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            if not header_checked:
                validate_video_magic_bytes(bytes(header_buf), video.extension)

        try:
            await self._storage.put_stream(
                staging_key,
                _validated_chunks(),
                content_type=video.content_type,
            )
        except UploadValidationError as exc:
            await self._storage.delete(staging_key)
            raise AppError(code=exc.code, message=exc.message, status_code=exc.status_code) from exc
        except AppError:
            await self._storage.delete(staging_key)
            raise

        try:
            await self._malware_scanner.scan_bytes(
                bytes(scan_buf), filename=video.original_filename
            )
        except MalwareDetectedError as exc:
            await self._storage.delete(staging_key)
            ws_id = self._tenant.workspace_id if self._tenant is not None else None
            self._session.add(
                SecurityAuditLog(
                    workspace_id=ws_id,
                    actor_user_id=self._tenant.user_id if self._tenant is not None else None,
                    action="upload.malware_detected",
                    target_type="video",
                    target_id=str(video.id),
                    metadata_json={
                        "signature": exc.signature,
                        "filename": video.original_filename[:120],
                    },
                )
            )
            await self._session.commit()
            raise AppError(
                code="malware_detected",
                message="Uploaded video failed malware security scanning.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            ) from exc
        except MalwareScannerUnavailableError as exc:
            if not getattr(self._settings, "allow_unscanned_uploads_in_prod", False) and str(
                getattr(self._settings, "env", "development")
            ) in {"staging", "production"}:
                await self._storage.delete(staging_key)
                raise AppError(
                    code="malware_scanner_unavailable",
                    message="Security malware scanner is temporarily unavailable.",
                    status_code=http_status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc

        digest = hasher.hexdigest()
        video.file_size_bytes = total_bytes
        video.sha256 = digest
        video.storage_key = staging_key
        await self._session.commit()

        return UploadStreamResponse(
            upload_id=video.id,
            video_id=video.id,
            file_size_bytes=total_bytes,
            sha256=digest,
            status=VideoStatus.UPLOADED,
        )

    async def complete_upload(self, upload_id: uuid.UUID) -> UploadCompleteResponse:
        video = await self._require_owned_video(upload_id)
        if video.status != VideoStatus.UPLOADED.value:
            raise ConflictError(
                code="invalid_upload_state",
                message=f"Upload already finalized or cancelled (status={video.status!r}).",
            )
        if not video.sha256 or video.file_size_bytes <= 0 or not video.storage_key:
            raise AppError(
                code="upload_not_streamed",
                message="Upload bytes must be streamed before completing upload.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        dup_stmt = select(Video).where(
            Video.project_id == video.project_id,
            Video.sha256 == video.sha256,
            Video.id != video.id,
        )
        duplicate = (await self._session.execute(dup_stmt)).scalar_one_or_none()
        if duplicate is not None:
            staging_key = video.storage_key
            video.status = VideoStatus.FAILED.value
            video.error_message = "Duplicate video SHA256 already exists in this project."
            await self._session.commit()
            await self._storage.delete(staging_key)
            raise ConflictError(
                code="duplicate_video",
                message="A video with identical SHA256 already exists in this project.",
                details={"existing_video_id": str(duplicate.id), "sha256": video.sha256},
            )

        staging_key = video.storage_key
        ws_id = self._tenant.workspace_id if self._tenant is not None else None
        if ws_id is not None:
            assert_storage_key_belongs_to_workspace(
                staging_key, ws_id, allow_legacy_prefixes=True
            )
        final_key = generate_video_storage_key(
            video.project_id, video.id, video.extension, workspace_id=ws_id
        )
        meta = await self._storage.put_stream(
            final_key,
            self._storage.open_read(staging_key, chunk_size=self._settings.upload_chunk_size_bytes),
            content_type=video.content_type,
        )
        await self._storage.delete(staging_key)

        job = ProcessingJob(
            project_id=video.project_id,
            video_id=video.id,
            job_type="probe_metadata",
            status=PipelineJobStatus.QUEUED.value,
            stage="queued",
            percent=0,
            attempt=1,
            max_attempts=self._settings.arq_max_tries,
        )
        asset = VideoAsset(
            video_id=video.id,
            asset_kind=VideoAssetKind.SOURCE.value,
            storage_key=final_key,
            mime_type=video.content_type,
            file_size_bytes=meta.size_bytes,
            sha256=video.sha256,
        )
        video.storage_key = final_key
        video.status = VideoStatus.QUEUED.value

        self._session.add_all([asset, job])
        await self._session.flush()

        self._session.add(
            JobEvent(
                job_id=job.id,
                video_id=video.id,
                status=PipelineJobStatus.QUEUED.value,
                stage="queued",
                message="Source upload finalized and queued for FFprobe metadata inspection.",
                detail_json={"storage_key": final_key, "file_size_bytes": meta.size_bytes},
            )
        )
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_probe_metadata(
            ProbeMetadataJobPayload(
                job_id=job.id,
                video_id=video.id,
                project_id=video.project_id,
                storage_key=final_key,
                workspace_id=self._tenant.workspace_id if self._tenant is not None else None,
            )
        )
        job.arq_job_id = dispatched.job_id
        await self._session.commit()

        return UploadCompleteResponse(
            video_id=video.id,
            job_id=job.id,
            arq_job_id=job.arq_job_id,
            storage_key=final_key,
            status=PipelineJobStatus.QUEUED,
        )

    async def cancel_upload(self, upload_id: uuid.UUID) -> VideoStatus:
        video = await self._require_owned_video(upload_id)
        if video.status == VideoStatus.COMPLETED.value:
            raise ConflictError(
                code="cannot_cancel_completed",
                message="Completed videos cannot be cancelled.",
            )

        storage_key = video.storage_key
        video.status = VideoStatus.CANCELLED.value

        job_stmt = select(ProcessingJob).where(ProcessingJob.video_id == video.id)
        jobs = list((await self._session.execute(job_stmt)).scalars().all())
        for job in jobs:
            if job.status not in {
                PipelineJobStatus.COMPLETED.value,
                PipelineJobStatus.CANCELLED.value,
            }:
                job.status = PipelineJobStatus.CANCELLED.value
                job.stage = "cancelled"
                self._session.add(
                    JobEvent(
                        job_id=job.id,
                        video_id=video.id,
                        status=PipelineJobStatus.CANCELLED.value,
                        stage="cancelled",
                        message="Upload/processing job cancelled by user.",
                    )
                )

        await self._session.commit()
        if storage_key:
            await self._storage.delete(storage_key)
        return VideoStatus.CANCELLED

    async def retry_job(self, job_id: uuid.UUID, *, force: bool = False) -> ProcessingJobResponse:
        job = await self._require_owned_job(job_id)
        current_status = PipelineJobStatus(job.status)
        try:
            validate_job_transition(current_status, PipelineJobStatus.QUEUED)
        except ValueError as exc:
            raise ConflictError(code="invalid_job_transition", message=str(exc)) from exc

        if job.error_code and not is_retryable_job_error(job.error_code) and not force:
            raise ConflictError(
                code="non_retryable_job_error",
                message=(
                    f"Job failed with permanent media error ({job.error_code!r}) and cannot "
                    "be retried unless force=true or a replacement video is uploaded."
                ),
            )

        video = await self._require_owned_video(job.video_id)
        if not video.storage_key:
            raise AppError(
                code="missing_source_media",
                message="Cannot retry job without a stored source video.",
                status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        job.status = PipelineJobStatus.QUEUED.value
        job.stage = "queued"
        job.percent = 0
        job.attempt += 1
        job.max_attempts = max(job.max_attempts, job.attempt)
        job.error_code = None
        job.error_detail = None
        job.completed_at = None
        video.status = VideoStatus.QUEUED.value
        video.error_message = None

        self._session.add(
            JobEvent(
                job_id=job.id,
                video_id=video.id,
                status=PipelineJobStatus.QUEUED.value,
                stage="queued",
                message=f"Re-queued job manually (attempt {job.attempt}).",
            )
        )
        await self._session.commit()

        dispatched = await self._dispatcher.enqueue_probe_metadata(
            ProbeMetadataJobPayload(
                job_id=job.id,
                video_id=video.id,
                project_id=video.project_id,
                storage_key=video.storage_key,
            )
        )
        job.arq_job_id = dispatched.job_id
        await self._session.commit()

        events_stmt = (
            select(JobEvent).where(JobEvent.job_id == job.id).order_by(JobEvent.created_at.asc())
        )
        events = list((await self._session.execute(events_stmt)).scalars().all())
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
            error_detail=job.error_detail,
            retryable=True,
            started_at=job.started_at,
            completed_at=job.completed_at,
            created_at=job.created_at,
            updated_at=job.updated_at,
            events=[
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
            ],
        )

    async def _require_owned_project(self, project_id: uuid.UUID) -> Project:
        project_service = ProjectService(self._session, self._storage, tenant=self._tenant)
        _, workspace_id = await project_service.resolve_workspace_ids()
        stmt = select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
        project = (await self._session.execute(stmt)).scalar_one_or_none()
        if project is None:
            raise NotFoundError(code="project_not_found", message="Project not found.")
        return project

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
            raise NotFoundError(code="video_not_found", message="Video or upload not found.")
        return video

    async def _require_owned_job(self, job_id: uuid.UUID) -> ProcessingJob:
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
        return job
