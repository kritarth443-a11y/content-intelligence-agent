from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


EnvironmentName = Literal["development", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    env: EnvironmentName = Field(default="development")
    debug: bool = Field(default=False)
    app_name: str = Field(default="Content Intelligence Agent", min_length=1)
    api_version: str = Field(default="0.1.0", min_length=1)
    log_level: LogLevel = Field(default="INFO")

    allow_mock_providers: bool = Field(default=False)
    llm_provider: str = Field(default="unconfigured", min_length=1)
    transcription_provider: str = Field(default="unconfigured", min_length=1)

    database_url: str = Field(
        default="postgresql+asyncpg://cia_user:change_me_local_only@localhost:5432/content_intelligence"
    )
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_ping_timeout_seconds: float = Field(default=3.0, gt=0.1, le=30.0)

    redis_url: str = Field(default="redis://localhost:6379/0")
    redis_ping_timeout_seconds: float = Field(default=3.0, gt=0.1, le=30.0)
    arq_max_tries: int = Field(default=3, ge=1, le=10)
    arq_job_timeout_seconds: int = Field(default=60, ge=5, le=3600)

    storage_backend: Literal["local", "s3"] = Field(default="local")
    storage_root: str = Field(default="./storage", min_length=1)
    s3_endpoint_url: str | None = Field(default=None)
    s3_bucket: str | None = Field(default=None)
    s3_region: str = Field(default="auto", min_length=1)
    s3_access_key_id: str | None = Field(default=None)
    s3_secret_access_key: str | None = Field(default=None)

    max_upload_bytes: int = Field(default=2 * 1024 * 1024 * 1024, ge=1024)
    max_video_duration_seconds: int = Field(default=7200, ge=1)
    upload_chunk_size_bytes: int = Field(default=1024 * 1024, ge=4096, le=16 * 1024 * 1024)

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Phase 10: Authentication, Cookies, Email, Quotas & Billing Seam
    auth_mode: Literal["strict", "dev_bypass"] = Field(default="strict")
    allow_dev_auth_bypass: bool = Field(default=False)
    session_ttl_seconds: int = Field(default=7 * 24 * 3600, ge=300, le=30 * 24 * 3600)
    cookie_secure: bool | None = Field(default=None)
    app_base_url: str = Field(default="http://localhost:3000", min_length=1)

    email_provider: Literal["console", "memory", "smtp"] = Field(default="console")
    debug_local_outbox: bool = Field(default=False)
    smtp_host: str | None = Field(default=None)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = Field(default=None)
    smtp_password: str | None = Field(default=None)
    smtp_from_address: str = Field(default="no-reply@contentintelligence.local")
    smtp_use_tls: bool = Field(default=True)

    billing_provider: Literal["none", "stripe", "razorpay"] = Field(default="none")
    billing_webhook_secret: str | None = Field(default=None)

    # Phase 12: Production Security, Secrets, Observability, TLS & Malware Scanning
    secret_key: str = Field(default="dev-only-secret-key-not-for-production-use")
    session_secret: str = Field(default="dev-only-session-secret-not-for-production-use")
    integration_encryption_key: str | None = Field(default=None)
    ops_metrics_token: str | None = Field(default=None)
    db_statement_timeout_ms: int = Field(default=15000, ge=1000, le=120000)
    allow_non_tls_db_in_private_vpc: bool = Field(default=False)
    allow_non_tls_redis_in_private_vpc: bool = Field(default=False)
    trusted_proxy_ips: list[str] = Field(default_factory=list)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_fail_closed_in_prod: bool = Field(default=False)
    enable_hsts: bool = Field(default=False)

    malware_scanner_mode: Literal["noop", "clamav"] = Field(default="noop")
    allow_unscanned_uploads_in_prod: bool = Field(default=False)
    clamav_host: str = Field(default="clamav", min_length=1)
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: float = Field(default=10.0, gt=0.5, le=60.0)

    error_tracker_backend: Literal["null", "sentry"] = Field(default="null")
    sentry_dsn: str | None = Field(default=None)
    presigned_url_ttl_seconds: int = Field(default=900, ge=60, le=900)

    @property
    def effective_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.env == "production"

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value.startswith(("postgresql+asyncpg://", "postgresql://")):
            raise ValueError("DATABASE_URL must use postgresql+asyncpg:// or postgresql:// scheme.")
        return value

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must use redis:// or rediss:// scheme.")
        return value

    @model_validator(mode="after")
    def enforce_mock_provider_guards(self) -> Settings:
        llm = self.llm_provider.strip().lower()
        stt = self.transcription_provider.strip().lower()
        uses_mock = llm == "mock" or stt == "mock"

        if self.env in {"staging", "production"}:
            if self.debug:
                raise ValueError("DEBUG=true is strictly forbidden in staging/production.")
            if self.allow_mock_providers or uses_mock:
                raise ValueError(
                    "Mock providers and ALLOW_MOCK_PROVIDERS=true are strictly forbidden in ENV=production."
                )
            if "change_me_local_only" in self.database_url:
                raise ValueError(
                    "Default placeholder DATABASE_URL credentials are forbidden in ENV=production."
                )
            if self.auth_mode == "dev_bypass" or self.allow_dev_auth_bypass:
                raise ValueError(
                    "AUTH_MODE=dev_bypass and ALLOW_DEV_AUTH_BYPASS=true are strictly forbidden in ENV=production."
                )
            if self.debug_local_outbox:
                raise ValueError(
                    "DEBUG_LOCAL_OUTBOX=true is strictly forbidden in ENV=production."
                )
            if "*" in self.cors_origins:
                raise ValueError(
                    "Wildcard '*' CORS_ORIGINS is forbidden in ENV=production with credentials."
                )

        if self.auth_mode == "dev_bypass" and (
            self.env != "development" or not self.allow_dev_auth_bypass
        ):
            raise ValueError(
                "AUTH_MODE=dev_bypass requires ENV=development and explicit ALLOW_DEV_AUTH_BYPASS=true."
            )

        if self.env != "test" and uses_mock and not self.allow_mock_providers:
            raise ValueError(
                "Mock providers outside ENV=test require explicit ALLOW_MOCK_PROVIDERS=true."
            )

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
