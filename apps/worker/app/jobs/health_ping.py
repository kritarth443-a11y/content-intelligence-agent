from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from arq import Retry
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class PingPayload(BaseModel):
    """Validated payload for the minimal Phase 1 verification job."""

    correlation_id: str = Field(min_length=1, max_length=128)
    message: str = Field(default="ping", min_length=1, max_length=256)
    simulate_transient_failure: bool = Field(default=False)


class PingJobResult(BaseModel):
    status: str
    correlation_id: str
    echo: str
    job_try: int
    processed_at: str


async def ping_job(ctx: dict[str, Any], raw_payload: dict[str, Any]) -> dict[str, Any]:
    """Minimal Phase 1 ARQ task verifying serialization, retries, and logging."""
    job_try = int(ctx.get("job_try", 1))
    job_id = str(ctx.get("job_id", "unknown"))

    payload = PingPayload.model_validate(raw_payload)

    if payload.simulate_transient_failure and job_try < 2:
        logger.warning(
            "Transient failure encountered in ping_job; scheduling retry",
            extra={
                "extra_fields": {
                    "job_id": job_id,
                    "job_try": job_try,
                    "correlation_id": payload.correlation_id,
                }
            },
        )
        raise Retry(defer=1)

    result = PingJobResult(
        status="completed",
        correlation_id=payload.correlation_id,
        echo=payload.message,
        job_try=job_try,
        processed_at=datetime.now(timezone.utc).isoformat(),
    )

    logger.info(
        "Completed ping_job",
        extra={
            "extra_fields": {
                "job_id": job_id,
                "job_try": job_try,
                "correlation_id": payload.correlation_id,
            }
        },
    )
    return result.model_dump()
