from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from app.core.config import Settings
from app.domain.health import (
    DependencyCheck,
    DependencyState,
    LivenessReport,
    OverallHealthState,
    ReadinessReport,
)


class Pingable(Protocol):
    async def ping(self) -> DependencyCheck:
        ...


class HealthService:
    """Computes API liveness and backing-dependency readiness reports."""

    def __init__(self, settings: Settings, db: Pingable, redis: Pingable) -> None:
        self._settings = settings
        self._db = db
        self._redis = redis

    def check_liveness(self) -> LivenessReport:
        return LivenessReport(
            status=OverallHealthState.OK,
            service=self._settings.app_name,
            version=self._settings.api_version,
            environment=self._settings.env,
            timestamp=datetime.now(timezone.utc),
        )

    async def check_readiness(self) -> ReadinessReport:
        db_check = await self._db.ping()
        redis_check = await self._redis.ping()
        dependencies = {"database": db_check, "redis": redis_check}
        all_up = all(dep.status == DependencyState.UP for dep in dependencies.values())

        return ReadinessReport(
            status=OverallHealthState.OK if all_up else OverallHealthState.DEGRADED,
            service=self._settings.app_name,
            version=self._settings.api_version,
            environment=self._settings.env,
            timestamp=datetime.now(timezone.utc),
            dependencies=dependencies,
        )
