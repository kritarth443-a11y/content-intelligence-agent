from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import sys
from typing import Any


from app.observability.redaction import (
    REDACTION_TOKEN,
    correlation_id_ctx,
    redact_string,
    redact_value,
)

_REDACTED_KEYS = frozenset({"password", "token", "secret", "api_key", "authorization"})


def _redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    result = redact_value(data)
    return result if isinstance(result, dict) else {"value": REDACTION_TOKEN}


class WorkerJsonFormatter(logging.Formatter):
    """Formats worker logs as single-line structured JSON."""

    def __init__(self, env: str) -> None:
        super().__init__()
        self._env = env

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": "cia-worker",
            "env": self._env,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get(),
            "message": redact_string(record.getMessage()),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(_redact_mapping(extra))
        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_worker_logging(log_level: str, env: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(WorkerJsonFormatter(env=env))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(log_level.upper())
