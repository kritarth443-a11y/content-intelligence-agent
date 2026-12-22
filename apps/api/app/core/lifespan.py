from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.prod_validator import validate_production_config
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import RedisQueueManager
from app.infrastructure.storage import create_storage_backend
from app.observability import (
    InMemoryTTLCache,
    MetricsCollector,
    RedisCacheBackend,
    create_error_tracker,
)
from app.services.malware_scan import create_malware_scanner

logger = logging.getLogger(__name__)


@asynccontextmanager
async def app_lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup validation, DB/Redis pools, storage backend, and graceful shutdown."""
    settings = get_settings()
    configure_logging(
        log_level=settings.log_level,
        service_name="cia-api",
        env=settings.env,
    )
    startup_warnings = validate_production_config(settings)
    for warn in startup_warnings:
        logger.warning(warn)

    db_manager = DatabaseManager(settings)
    redis_manager = RedisQueueManager(settings)
    storage_backend = create_storage_backend(settings)
    await redis_manager.connect()

    metrics_collector = MetricsCollector()
    error_tracker = create_error_tracker(
        backend=settings.error_tracker_backend,
        dsn=settings.sentry_dsn,
        env=settings.env,
        release=settings.api_version,
    )
    malware_scanner = create_malware_scanner(settings)
    cache_backend = (
        RedisCacheBackend(redis_manager.client)
        if getattr(redis_manager, "client", None) is not None
        else InMemoryTTLCache()
    )

    app.state.settings = settings
    app.state.db_manager = db_manager
    app.state.redis_manager = redis_manager
    app.state.storage_backend = storage_backend
    app.state.metrics_collector = metrics_collector
    app.state.error_tracker = error_tracker
    app.state.malware_scanner = malware_scanner
    app.state.cache_backend = cache_backend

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
