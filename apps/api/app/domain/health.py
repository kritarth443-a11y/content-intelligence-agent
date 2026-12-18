from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class DependencyState(StrEnum):
    UP = "up"
    DOWN = "down"


class OverallHealthState(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"


class DependencyCheck(BaseModel):
    """Health result for a single infrastructure dependency."""

    status: DependencyState
    latency_ms: float | None = Field(default=None, ge=0.0)
    detail: str | None = None


class LivenessReport(BaseModel):
    """Liveness response verifying the API process is responsive."""

    status: OverallHealthState = OverallHealthState.OK
    service: str
    version: str
    environment: str
    timestamp: datetime


class ReadinessReport(BaseModel):
    """Readiness response aggregating backing service checks."""

    status: OverallHealthState
    service: str
    version: str
    environment: str
    timestamp: datetime
    dependencies: dict[str, DependencyCheck]
