from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse


class ProductionConfigError(ValueError):
    """Raised when staging/production startup validation detects unsafe configuration."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("Unsafe production configuration: " + "; ".join(self.errors))


_WEAK_SECRET_MARKERS: tuple[str, ...] = (
    "change_me",
    "dev-only",
    "dev_only",
    "local_only",
    "replace_me",
    "example",
    "default",
    "placeholder",
    "secret_key",
    "test-secret",
)


def _is_weak_secret(value: str | None, *, min_len: int = 32) -> bool:
    if not value or not value.strip():
        return True
    cleaned = value.strip()
    if len(cleaned) < min_len:
        return True
    lowered = cleaned.lower()
    return any(marker in lowered for marker in _WEAK_SECRET_MARKERS)


def validate_production_config(settings: Any) -> list[str]:
    """Fail-closed validation for ENV in {'staging', 'production'}. Returns non-fatal warnings."""
    env = str(getattr(settings, "env", "development")).strip().lower()
    if env not in {"staging", "production"}:
        return []

    errors: list[str] = []
    warnings: list[str] = []

    if bool(getattr(settings, "debug", False)):
        errors.append("DEBUG=true is strictly forbidden in staging/production.")

    if str(getattr(settings, "auth_mode", "")).strip().lower() != "strict":
        errors.append("AUTH_MODE must be 'strict' in staging/production.")
    if bool(getattr(settings, "allow_dev_auth_bypass", False)):
        errors.append("ALLOW_DEV_AUTH_BYPASS=true is strictly forbidden in staging/production.")
    if bool(getattr(settings, "debug_local_outbox", False)):
        errors.append("DEBUG_LOCAL_OUTBOX=true is strictly forbidden in staging/production.")
    if bool(getattr(settings, "allow_mock_providers", False)):
        errors.append("ALLOW_MOCK_PROVIDERS=true is strictly forbidden in staging/production.")

    llm = str(getattr(settings, "llm_provider", "")).strip().lower()
    stt = str(getattr(settings, "transcription_provider", "")).strip().lower()
    if llm in {"", "mock", "fake", "unconfigured"}:
        errors.append("LLM_PROVIDER must be configured to a real provider in staging/production.")
    if stt in {"", "mock", "fake", "unconfigured"}:
        errors.append("TRANSCRIPTION_PROVIDER must be configured to a real provider in staging/production.")

    for attr, env_name in (
        ("secret_key", "SECRET_KEY"),
        ("session_secret", "SESSION_SECRET"),
        ("integration_encryption_key", "INTEGRATION_ENCRYPTION_KEY"),
        ("ops_metrics_token", "OPS_METRICS_TOKEN"),
    ):
        val = getattr(settings, attr, None)
        if _is_weak_secret(val):
            errors.append(
                f"{env_name} must be configured with >= 32 random non-placeholder characters."
            )

    if str(getattr(settings, "storage_backend", "local")).strip().lower() == "local":
        errors.append("STORAGE_BACKEND=local is forbidden in staging/production; configure R2/S3.")
    else:
        for attr, env_name in (
            ("s3_bucket", "S3_BUCKET"),
            ("s3_access_key_id", "S3_ACCESS_KEY_ID"),
            ("s3_secret_access_key", "S3_SECRET_ACCESS_KEY"),
        ):
            val = getattr(settings, attr, None)
            if not val or not str(val).strip() or "change_me" in str(val).lower():
                errors.append(f"{env_name} must be configured for cloud object storage.")

    cors_origins = list(getattr(settings, "cors_origins", []) or [])
    if not cors_origins or "*" in cors_origins:
        errors.append("CORS_ORIGINS must specify explicit origins and never contain '*'.")
    elif env == "production":
        for origin in cors_origins:
            parsed_origin = urlparse(str(origin))
            if parsed_origin.scheme != "https":
                errors.append(f"Production CORS origin {origin!r} must use HTTPS.")

    db_url = str(getattr(settings, "database_url", ""))
    if "change_me" in db_url.lower():
        errors.append("Default DATABASE_URL credentials are forbidden in staging/production.")
    parsed_db = urlparse(db_url)
    db_query = parse_qs(parsed_db.query)
    sslmode = (db_query.get("sslmode") or [""])[0].lower()
    allow_plain_db = bool(getattr(settings, "allow_non_tls_db_in_private_vpc", False))
    if sslmode not in {"require", "verify-ca", "verify-full"} and not allow_plain_db:
        errors.append(
            "DATABASE_URL must enforce TLS (sslmode=require|verify-ca|verify-full) unless ALLOW_NON_TLS_DB_IN_PRIVATE_VPC=true."
        )

    redis_url = str(getattr(settings, "redis_url", ""))
    allow_plain_redis = bool(getattr(settings, "allow_non_tls_redis_in_private_vpc", False))
    if not redis_url.startswith("rediss://") and not allow_plain_redis:
        errors.append(
            "REDIS_URL must use rediss:// TLS unless ALLOW_NON_TLS_REDIS_IN_PRIVATE_VPC=true."
        )

    scanner_mode = str(getattr(settings, "malware_scanner_mode", "noop")).strip().lower()
    allow_unscanned = bool(getattr(settings, "allow_unscanned_uploads_in_prod", False))
    if scanner_mode == "noop" and not allow_unscanned:
        errors.append(
            "MALWARE_SCANNER_MODE=noop is forbidden in staging/production unless ALLOW_UNSCANNED_UPLOADS_IN_PROD=true."
        )

    if env == "production" and not bool(getattr(settings, "effective_cookie_secure", True)):
        errors.append("Secure cookies (COOKIE_SECURE=true) are mandatory in ENV=production.")

    error_tracker_backend = str(getattr(settings, "error_tracker_backend", "null")).strip().lower()
    if error_tracker_backend == "sentry" and not getattr(settings, "sentry_dsn", None):
        errors.append("SENTRY_DSN is required when ERROR_TRACKER_BACKEND=sentry.")
    elif error_tracker_backend == "null":
        warnings.append("ERROR_TRACKER_BACKEND=null; external error tracking is disabled.")

    if errors:
        raise ProductionConfigError(errors)
    return warnings
