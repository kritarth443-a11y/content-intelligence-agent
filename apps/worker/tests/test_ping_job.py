from __future__ import annotations

from arq import Retry
from pydantic import ValidationError
import pytest

from app.jobs.health_ping import ping_job


@pytest.mark.asyncio
async def test_ping_job_executes_successfully() -> None:
    result = await ping_job(
        {"job_id": "job-1", "job_try": 1},
        {"correlation_id": "corr-1", "message": "hello"},
    )
    assert result["status"] == "completed"
    assert result["correlation_id"] == "corr-1"
    assert result["echo"] == "hello"
    assert result["job_try"] == 1


@pytest.mark.asyncio
async def test_ping_job_retries_on_transient_failure_then_succeeds() -> None:
    with pytest.raises(Retry):
        await ping_job(
            {"job_id": "job-2", "job_try": 1},
            {"correlation_id": "corr-2", "simulate_transient_failure": True},
        )

    result = await ping_job(
        {"job_id": "job-2", "job_try": 2},
        {"correlation_id": "corr-2", "simulate_transient_failure": True},
    )
    assert result["status"] == "completed"
    assert result["job_try"] == 2


@pytest.mark.asyncio
async def test_ping_job_rejects_invalid_payload() -> None:
    with pytest.raises(ValidationError):
        await ping_job({"job_id": "job-3", "job_try": 1}, {"correlation_id": ""})
