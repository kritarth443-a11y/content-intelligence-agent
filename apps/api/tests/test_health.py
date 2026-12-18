from __future__ import annotations

from httpx import ASGITransport, AsyncClient
import pytest

from app.api.deps import get_health_service
from app.core.config import Settings
from app.domain.health import DependencyCheck, DependencyState
from app.main import create_app
from app.services.health_service import HealthService


class _FakePing:
    def __init__(self, state: DependencyState, detail: str | None = None) -> None:
        self._state = state
        self._detail = detail

    async def ping(self) -> DependencyCheck:
        return DependencyCheck(status=self._state, latency_ms=1.2, detail=self._detail)


@pytest.mark.asyncio
async def test_liveness_and_startup_headers() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: HealthService(
        settings=Settings(env="test"),
        db=_FakePing(DependencyState.UP),
        redis=_FakePing(DependencyState.UP),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/live", headers={"X-Request-ID": "req-123"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-123"
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


@pytest.mark.asyncio
async def test_readiness_returns_200_when_dependencies_up() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: HealthService(
        settings=Settings(env="test"),
        db=_FakePing(DependencyState.UP),
        redis=_FakePing(DependencyState.UP),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["dependencies"]["database"]["status"] == "up"
    assert body["dependencies"]["redis"]["status"] == "up"


@pytest.mark.asyncio
async def test_readiness_returns_503_when_database_down() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: HealthService(
        settings=Settings(env="test"),
        db=_FakePing(DependencyState.DOWN, detail="connection refused"),
        redis=_FakePing(DependencyState.UP),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["dependencies"]["database"]["status"] == "down"


@pytest.mark.asyncio
async def test_readiness_returns_503_when_redis_down() -> None:
    app = create_app()
    app.dependency_overrides[get_health_service] = lambda: HealthService(
        settings=Settings(env="test"),
        db=_FakePing(DependencyState.UP),
        redis=_FakePing(DependencyState.DOWN, detail="timeout"),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["dependencies"]["redis"]["status"] == "down"
