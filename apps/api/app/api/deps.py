from __future__ import annotations

from collections.abc import AsyncIterator
from typing import cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.domain.jobs import JobDispatcher
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import ArqJobDispatcher, RedisQueueManager
from app.infrastructure.storage.base import StorageBackend
from app.services.clip_service import ClipService
from app.services.export_service import ExportService
from app.services.health_service import HealthService
from app.services.intelligence_service import IntelligenceService
from app.services.project_service import ProjectService
from app.services.publishing_service import PublishingService
from app.services.transcript_service import TranscriptService
from app.services.upload_service import UploadService
from app.services.video_service import VideoService


def get_app_settings() -> Settings:
    return get_settings()


def get_db_manager(request: Request) -> DatabaseManager:
    return cast(DatabaseManager, request.app.state.db_manager)


def get_redis_manager(request: Request) -> RedisQueueManager:
    return cast(RedisQueueManager, request.app.state.redis_manager)


async def get_db_session(
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> AsyncIterator[AsyncSession]:
    async for session in db_manager.session():
        yield session


def get_health_service(
    settings: Settings = Depends(get_app_settings),
    db_manager: DatabaseManager = Depends(get_db_manager),
    redis_manager: RedisQueueManager = Depends(get_redis_manager),
) -> HealthService:
    return HealthService(settings=settings, db=db_manager, redis=redis_manager)


def get_job_dispatcher(
    redis_manager: RedisQueueManager = Depends(get_redis_manager),
) -> JobDispatcher:
    return ArqJobDispatcher(queue_manager=redis_manager)


def get_storage_backend(request: Request) -> StorageBackend:
    return cast(StorageBackend, request.app.state.storage_backend)


def get_project_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
) -> ProjectService:
    return ProjectService(session=session, storage=storage)


def get_upload_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> UploadService:
    return UploadService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )


def get_video_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
) -> VideoService:
    return VideoService(session=session, storage=storage)


def get_transcript_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> TranscriptService:
    return TranscriptService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )


def get_intelligence_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> IntelligenceService:
    return IntelligenceService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )


def get_clip_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> ClipService:
    return ClipService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )


def get_publishing_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> PublishingService:
    return PublishingService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )


def get_export_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
) -> ExportService:
    return ExportService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
    )
