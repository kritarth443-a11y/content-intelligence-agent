from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, status

from app.api.deps import get_upload_service, get_video_service
from app.api.v1.schemas import JobEventResponse, JobRetryRequest, ProcessingJobResponse
from app.services.upload_service import UploadService
from app.services.video_service import VideoService

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=ProcessingJobResponse, status_code=status.HTTP_200_OK)
async def get_job(
    job_id: uuid.UUID,
    service: VideoService = Depends(get_video_service),
) -> ProcessingJobResponse:
    return await service.get_job(job_id)


@router.get("/{job_id}/events", response_model=list[JobEventResponse], status_code=status.HTTP_200_OK)
async def list_job_events(
    job_id: uuid.UUID,
    service: VideoService = Depends(get_video_service),
) -> list[JobEventResponse]:
    return await service.list_job_events(job_id)


@router.post("/{job_id}/retry", response_model=ProcessingJobResponse, status_code=status.HTTP_200_OK)
async def retry_job(
    job_id: uuid.UUID,
    payload: JobRetryRequest | None = Body(default=None),
    service: UploadService = Depends(get_upload_service),
) -> ProcessingJobResponse:
    return await service.retry_job(job_id, force=payload.force if payload else False)
