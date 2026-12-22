from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import json
import logging
import threading
from typing import Any
import urllib.parse
import urllib.request
import uuid

from app.observability.redaction import correlation_id_ctx, redact_value, request_id_ctx, scrub_error_message

logger = logging.getLogger(__name__)


class ErrorTracker(ABC):
    """Provider-independent structured error reporting interface."""

    @abstractmethod
    def capture_exception(
        self,
        exc: BaseException,
        *,
        context: dict[str, Any] | None = None,
        level: str = "error",
    ) -> str | None:
        """Capture an exception with scrubbed context and return an event ID if emitted."""

    @abstractmethod
    def capture_message(
        self,
        message: str,
        *,
        context: dict[str, Any] | None = None,
        level: str = "warning",
    ) -> str | None:
        """Capture a structured operational message."""


class NullErrorTracker(ErrorTracker):
    """Safe no-op / structured-log error tracker for local dev and tests."""

    def capture_exception(
        self,
        exc: BaseException,
        *,
        context: dict[str, Any] | None = None,
        level: str = "error",
    ) -> str | None:
        _ = (exc, context, level)
        return None

    def capture_message(
        self,
        message: str,
        *,
        context: dict[str, Any] | None = None,
        level: str = "warning",
    ) -> str | None:
        _ = (message, context, level)
        return None


class SentryEnvelopeErrorTracker(ErrorTracker):
    """Stdlib Sentry envelope transmitter requiring zero heavy third-party SDK wheels."""

    def __init__(
        self,
        *,
        dsn: str,
        env: str,
        release: str = "0.1.0",
        timeout_seconds: float = 2.0,
    ) -> None:
        parsed = urllib.parse.urlparse(dsn)
        if parsed.scheme not in {"https", "http"} or not parsed.username or not parsed.hostname:
            raise ValueError("Invalid Sentry DSN format.")
        project_id = parsed.path.strip("/").split("/")[-1]
        if not project_id:
            raise ValueError("Sentry DSN missing project ID.")
        port_part = f":{parsed.port}" if parsed.port else ""
        prefix_path = "/".join(parsed.path.strip("/").split("/")[:-1])
        base_prefix = f"/{prefix_path}" if prefix_path else ""
        self._envelope_url = (
            f"{parsed.scheme}://{parsed.hostname}{port_part}{base_prefix}/api/{project_id}/envelope/"
        )
        self._public_key = parsed.username
        self._dsn = dsn
        self._env = env
        self._release = release
        self._timeout = timeout_seconds

    @property
    def envelope_url(self) -> str:
        return self._envelope_url

    def _build_envelope_bytes(
        self,
        *,
        event_id: str,
        level: str,
        message: str,
        exc_type: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> bytes:
        scrubbed_context = redact_value(context or {})
        tags = {
            "env": self._env,
            "request_id": request_id_ctx.get() or "",
            "correlation_id": correlation_id_ctx.get() or "",
        }
        event_payload: dict[str, Any] = {
            "event_id": event_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "platform": "python",
            "level": level,
            "environment": self._env,
            "release": self._release,
            "message": {"formatted": scrub_error_message(message, max_length=1000)},
            "tags": tags,
            "extra": scrubbed_context,
        }
        if exc_type:
            event_payload["exception"] = {
                "values": [{"type": exc_type, "value": scrub_error_message(message, max_length=1000)}]
            }
        envelope_header = json.dumps(
            {
                "event_id": event_id,
                "sent_at": datetime.now(timezone.utc).isoformat(),
                "dsn": self._dsn,
            }
        )
        item_header = json.dumps({"type": "event"})
        item_body = json.dumps(event_payload, default=str)
        return f"{envelope_header}\n{item_header}\n{item_body}\n".encode("utf-8")

    def _send_async(self, raw_envelope: bytes) -> None:
        def _post() -> None:
            try:
                req = urllib.request.Request(
                    self._envelope_url,
                    data=raw_envelope,
                    headers={
                        "Content-Type": "application/x-sentry-envelope",
                        "X-Sentry-Auth": f"Sentry sentry_version=7, sentry_key={self._public_key}",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=self._timeout):
                    return
            except Exception:
                logger.debug("ErrorTracker delivery failed", exc_info=False)

        threading.Thread(target=_post, daemon=True).start()

    def capture_exception(
        self,
        exc: BaseException,
        *,
        context: dict[str, Any] | None = None,
        level: str = "error",
    ) -> str | None:
        event_id = uuid.uuid4().hex
        raw = self._build_envelope_bytes(
            event_id=event_id,
            level=level,
            message=str(exc) or type(exc).__name__,
            exc_type=type(exc).__name__,
            context=context,
        )
        self._send_async(raw)
        return event_id

    def capture_message(
        self,
        message: str,
        *,
        context: dict[str, Any] | None = None,
        level: str = "warning",
    ) -> str | None:
        event_id = uuid.uuid4().hex
        raw = self._build_envelope_bytes(
            event_id=event_id,
            level=level,
            message=message,
            context=context,
        )
        self._send_async(raw)
        return event_id


def create_error_tracker(
    *, backend: str, dsn: str | None, env: str, release: str
) -> ErrorTracker:
    if backend == "sentry" and dsn:
        return SentryEnvelopeErrorTracker(dsn=dsn, env=env, release=release)
    return NullErrorTracker()
