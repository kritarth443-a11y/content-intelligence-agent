from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import RedisQueueManager

logger = logging.getLogger(__name__)


@asynccontextmanager
async def app_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup validation, DB/Redis pools, and graceful shutdown."""
    settings = get_settings()
    configure_logging(
        log_level=settings.log_level,
        service_name="cia-api",
        env=settings.env,
    )

    db_manager = DatabaseManager(settings)
    redis_manager = RedisQueueManager(settings)
    await redis_manager.connect()

    app.state.settings = settings
    app.state.db_manager = db_manager
    app.state.redis_manager = redis_manager

    logger.info(
        "API startup complete",
        extra={"extra_fields": {"env": settings.env, "version": settings.api_version}},
    )

    try:
        yield
    finally:
        await redis_manager.close()
        await db_manager.dispose()
        logger.info("API shutdown complete")
