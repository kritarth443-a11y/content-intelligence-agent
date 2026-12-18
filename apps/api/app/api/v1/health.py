from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_health_service
from app.domain.health import LivenessReport, OverallHealthState, ReadinessReport
from app.services.health_service import HealthService

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=LivenessReport, status_code=status.HTTP_200_OK)
async def get_liveness(
    health_service: HealthService = Depends(get_health_service),
) -> LivenessReport:
    """Return process liveness status without external dependency calls."""
    return health_service.check_liveness()


@router.get("/ready", response_model=ReadinessReport)
async def get_readiness(
    response: Response,
    health_service: HealthService = Depends(get_health_service),
) -> ReadinessReport:
    """Check PostgreSQL and Redis connectivity and return 503 if degraded."""
    report = await health_service.check_readiness()
    if report.status != OverallHealthState.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return report
