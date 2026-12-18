from __future__ import annotations

from collections.abc import AsyncIterator
from typing import cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.domain.jobs import JobDispatcher
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import ArqJobDispatcher, RedisQueueManager
from app.services.health_service import HealthService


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
