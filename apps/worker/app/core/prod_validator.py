from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlparse


class WorkerProductionConfigError(ValueError):
    """Raised when worker startup validation detects unsafe staging/production configuration."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("Unsafe worker production configuration: " + "; ".join(self.errors))


_WEAK_SECRET_MARKERS: tuple[str, ...] = (
    "change_me",
    "dev-only",
    "dev_only",
    "local_only",
    "replace_me",
    "example",
    "default",
    "placeholder",
)


def _is_weak_secret(value: str | None, *, min_len: int = 32) -> bool:
    if not value or not value.strip():
        return True
    cleaned = value.strip()
    if len(cleaned) < min_len:
        return True
    lowered = cleaned.lower()
    return any(marker in lowered for marker in _WEAK_SECRET_MARKERS)


def validate_worker_production_config(config: Any) -> list[str]:
    """Fail-closed validation for worker ENV in {'staging', 'production'}."""
    env = str(getattr(config, "env", "development")).strip().lower()
    if env not in {"staging", "production"}:
        return []

    errors: list[str] = []
    warnings: list[str] = []

    if str(getattr(config, "transcription_provider", "")).strip().lower() in {"", "fake", "mock", "unconfigured"}:
        errors.append("TRANSCRIPTION_PROVIDER cannot be fake/mock/unconfigured in staging/production.")
    if str(getattr(config, "llm_provider", "")).strip().lower() in {"", "fake", "mock", "unconfigured"}:
        errors.append("LLM_PROVIDER cannot be fake/mock/unconfigured in staging/production.")

    if str(getattr(config, "storage_backend", "local")).strip().lower() == "local":
        errors.append("STORAGE_BACKEND=local is forbidden for worker in staging/production.")

    if _is_weak_secret(getattr(config, "integration_encryption_key", None)):
        errors.append("INTEGRATION_ENCRYPTION_KEY must be >= 32 random chars in staging/production.")

    db_url = str(getattr(config, "database_url", ""))
    if "change_me" in db_url.lower():
        errors.append("Default placeholder DATABASE_URL is forbidden in staging/production.")
    parsed_db = urlparse(db_url)
    sslmode = (parse_qs(parsed_db.query).get("sslmode") or [""])[0].lower()
    if sslmode not in {"require", "verify-ca", "verify-full"} and not bool(
        getattr(config, "allow_non_tls_db_in_private_vpc", False)
    ):
        errors.append(
            "DATABASE_URL must require TLS unless ALLOW_NON_TLS_DB_IN_PRIVATE_VPC=true."
        )

    redis_url = str(getattr(config, "redis_url", ""))
    if not redis_url.startswith("rediss://") and not bool(
        getattr(config, "allow_non_tls_redis_in_private_vpc", False)
    ):
        errors.append(
            "REDIS_URL must use rediss:// TLS unless ALLOW_NON_TLS_REDIS_IN_PRIVATE_VPC=true."
        )

    if errors:
        raise WorkerProductionConfigError(errors)
    return warnings
