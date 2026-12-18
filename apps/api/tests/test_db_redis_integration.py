from __future__ import annotations

import os

import pytest

from app.core.config import Settings
from app.domain.health import DependencyState
from app.domain.jobs import JobState, PingJobPayload
from app.infrastructure.db.session import DatabaseManager
from app.infrastructure.queue.arq_client import ArqJobDispatcher, RedisQueueManager

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 with running PostgreSQL and Redis instances.",
)


@pytest.mark.asyncio
async def test_postgres_and_redis_readiness_and_dispatch() -> None:
    settings = Settings(env="test")
    db = DatabaseManager(settings)
    redis = RedisQueueManager(settings)

    try:
        await redis.connect()
        db_check = await db.ping()
        redis_check = await redis.ping()

        assert db_check.status == DependencyState.UP
        assert redis_check.status == DependencyState.UP

        dispatcher = ArqJobDispatcher(redis)
        dispatched = await dispatcher.enqueue_ping(PingJobPayload(correlation_id="int-test-1"))
        assert dispatched.job_name == "ping_job"
        assert dispatched.state == JobState.PENDING
    finally:
        await redis.close()
        await db.dispose()
