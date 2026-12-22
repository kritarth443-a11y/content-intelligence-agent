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
    request_id_ctx,
)

_REDACTED_KEYS = frozenset({"password", "token", "secret", "api_key", "authorization"})


def _redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    sanitized = redact_value(data)
    return sanitized if isinstance(sanitized, dict) else {"value": REDACTION_TOKEN}


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON."""

    def __init__(self, service_name: str, env: str) -> None:
        super().__init__()
        self._service_name = service_name
        self._env = env

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self._service_name,
            "env": self._env,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
        }
        req_id = request_id_ctx.get()
        if req_id is not None:
            payload["request_id"] = req_id
        corr_id = correlation_id_ctx.get()
        if corr_id is not None:
            payload["correlation_id"] = corr_id

        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(_redact_mapping(extra))

        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))

        return json.dumps(payload, default=str)


def configure_logging(log_level: str, service_name: str = "cia-api", env: str = "development") -> None:
    """Configure root JSON logging once for the process."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter(service_name=service_name, env=env))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(log_level.upper())

    for noisy in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
