from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextvars import ContextVar
import re
from typing import Any

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)

REDACTION_TOKEN = "[REDACTED]"

_SENSITIVE_KEY_MARKERS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "csrf",
    "signature",
    "credential",
    "private_key",
    "access_key",
    "client_secret",
    "webhook_secret",
    "encryption_key",
    "dsn",
)

_SAFE_KEY_SUFFIXES: tuple[str, ...] = (
    "token_count",
    "input_tokens",
    "output_tokens",
    "tokens_used",
    "max_tokens",
)

_DSN_PASSWORD_RE = re.compile(
    r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*://[^:/@\s]+:)(?P<secret>[^@\s]+)(?P<rest>@)"
)
_BEARER_RE = re.compile(r"\b(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)
_BASIC_RE = re.compile(r"\b(Basic\s+)[A-Za-z0-9+/=]{8,}", re.IGNORECASE)
_PROVIDER_KEY_RE = re.compile(
    r"\b(AIza[0-9A-Za-z_-]{16,}|sk-(?:proj-|live-|test-)?[0-9A-Za-z_-]{12,}|whsec_[0-9A-Za-z_-]{10,}|ghp_[0-9A-Za-z]{16,}|xox[baprs]-[0-9A-Za-z-]{12,})\b"
)
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:token|access_token|secret|key|api_key|sig|x-amz-signature)=)([^&\s]+)",
    re.IGNORECASE,
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.strip().lower()
    if any(lowered.endswith(safe) for safe in _SAFE_KEY_SUFFIXES):
        return False
    return any(marker in lowered for marker in _SENSITIVE_KEY_MARKERS)


def redact_string(value: str) -> str:
    """Scrub inline credentials, DSN passwords, auth headers, and provider keys from strings."""
    cleaned = _DSN_PASSWORD_RE.sub(rf"\g<scheme>{REDACTION_TOKEN}\g<rest>", value)
    cleaned = _BEARER_RE.sub(rf"\g<1>{REDACTION_TOKEN}", cleaned)
    cleaned = _BASIC_RE.sub(rf"\g<1>{REDACTION_TOKEN}", cleaned)
    cleaned = _PROVIDER_KEY_RE.sub(REDACTION_TOKEN, cleaned)
    cleaned = _QUERY_SECRET_RE.sub(rf"\g<1>{REDACTION_TOKEN}", cleaned)
    return cleaned


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    """Recursively scrub sensitive mapping keys and inline credential patterns."""
    if _depth > 12:
        return "[REDACTED_DEPTH_LIMIT]"
    if isinstance(value, str):
        return redact_string(value)
    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for raw_key, item in value.items():
            key_str = str(raw_key)
            if _is_sensitive_key(key_str):
                sanitized[key_str] = REDACTION_TOKEN
            else:
                sanitized[key_str] = redact_value(item, _depth=_depth + 1)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, memoryview)):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    return value


def scrub_error_message(message: str | None, *, max_length: int = 500) -> str:
    """Return a single-line credential-scrubbed error summary safe for logs and DB persistence."""
    if not message:
        return ""
    single_line = " ".join(redact_string(str(message)).splitlines()).strip()
    if len(single_line) > max_length:
        return single_line[: max_length - 3] + "..."
    return single_line
