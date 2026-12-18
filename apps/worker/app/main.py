from __future__ import annotations

import logging
from typing import Any

from app.config import get_worker_config
from app.jobs.health_ping import ping_job
from app.logging import configure_worker_logging

logger = logging.getLogger(__name__)
_config = get_worker_config()


async def on_startup(ctx: dict[str, Any]) -> None:
    configure_worker_logging(log_level=_config.log_level, env=_config.env)
    ctx["env"] = _config.env
    logger.info("ARQ worker started", extra={"extra_fields": {"max_tries": _config.arq_max_tries}})


async def on_shutdown(ctx: dict[str, Any]) -> None:
    logger.info("ARQ worker shutting down", extra={"extra_fields": {"env": ctx.get("env")}})


class WorkerSettings:
    """ARQ WorkerSettings entrypoint (`arq app.main.WorkerSettings`)."""

    functions = [ping_job]
    redis_settings = _config.to_redis_settings()
    max_tries = _config.arq_max_tries
    job_timeout = _config.arq_job_timeout_seconds
    on_startup = on_startup
    on_shutdown = on_shutdown
