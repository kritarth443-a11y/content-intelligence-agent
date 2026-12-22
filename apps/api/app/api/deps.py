from __future__ import annotations

from collections.abc import AsyncIterator
from typing import cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps_auth import (
    get_billing_provider,
    get_current_tenant,
    get_email_provider,
)
from app.core.config import Settings, get_settings
from app.domain.jobs import JobDispatcher
from app.domain.tenant import TenantContext
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import ArqJobDispatcher, RedisQueueManager
from app.infrastructure.storage.base import StorageBackend
from app.observability import CacheBackend
from app.services.auth_service import AuthService
from app.services.billing import BillingProvider
from app.services.clip_service import ClipService
from app.services.email import EmailProvider
from app.services.export_service import ExportService
from app.services.health_service import HealthService
from app.services.intelligence_service import IntelligenceService
from app.services.malware_scan import MalwareScanner, NoOpDevMalwareScanner
from app.services.ops_service import OpsService
from app.services.project_service import ProjectService
from app.services.publishing_service import PublishingService
from app.services.style_coach_service import StyleCoachService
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


def get_malware_scanner(request: Request) -> MalwareScanner:
    scanner = getattr(request.app.state, "malware_scanner", None)
    return cast(MalwareScanner, scanner) if scanner is not None else NoOpDevMalwareScanner()


def get_cache_backend(request: Request) -> CacheBackend | None:
    return cast(CacheBackend | None, getattr(request.app.state, "cache_backend", None))


def get_ops_service(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    db_manager: DatabaseManager = Depends(get_db_manager),
    redis_manager: RedisQueueManager = Depends(get_redis_manager),
) -> OpsService:
    return OpsService(
        session=session,
        settings=settings,
        dispatcher=dispatcher,
        cache=get_cache_backend(request),
        storage=storage,
        db_manager=db_manager,
        redis_manager=redis_manager,
    )


def get_auth_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    email_provider: EmailProvider = Depends(get_email_provider),
    billing_provider: BillingProvider = Depends(get_billing_provider),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
) -> AuthService:
    return AuthService(
        session=session,
        settings=settings,
        email_provider=email_provider,
        billing_provider=billing_provider,
        dispatcher=dispatcher,
    )


def get_project_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    tenant: TenantContext = Depends(get_current_tenant),
) -> ProjectService:
    return ProjectService(session=session, storage=storage, tenant=tenant)


def get_upload_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
    malware_scanner: MalwareScanner = Depends(get_malware_scanner),
) -> UploadService:
    return UploadService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
        malware_scanner=malware_scanner,
    )


def get_video_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    tenant: TenantContext = Depends(get_current_tenant),
) -> VideoService:
    return VideoService(session=session, storage=storage, tenant=tenant)


def get_transcript_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
) -> TranscriptService:
    return TranscriptService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
    )


def get_intelligence_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
) -> IntelligenceService:
    return IntelligenceService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
    )


def get_clip_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
) -> ClipService:
    return ClipService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
    )


def get_publishing_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
) -> PublishingService:
    return PublishingService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
    )


def get_export_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
    malware_scanner: MalwareScanner = Depends(get_malware_scanner),
) -> ExportService:
    return ExportService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
        malware_scanner=malware_scanner,
    )


def get_style_coach_service(
    session: AsyncSession = Depends(get_db_session),
    storage: StorageBackend = Depends(get_storage_backend),
    dispatcher: JobDispatcher = Depends(get_job_dispatcher),
    settings: Settings = Depends(get_app_settings),
    tenant: TenantContext = Depends(get_current_tenant),
    malware_scanner: MalwareScanner = Depends(get_malware_scanner),
) -> StyleCoachService:
    return StyleCoachService(
        session=session,
        storage=storage,
        dispatcher=dispatcher,
        settings=settings,
        tenant=tenant,
        malware_scanner=malware_scanner,
    )
