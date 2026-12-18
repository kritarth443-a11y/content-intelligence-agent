from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


EnvironmentName = Literal["development", "test", "production"]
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

        if self.env == "production":
            if self.allow_mock_providers or uses_mock:
                raise ValueError(
                    "Mock providers and ALLOW_MOCK_PROVIDERS=true are strictly forbidden in ENV=production."
                )
            if "change_me_local_only" in self.database_url:
                raise ValueError(
                    "Default placeholder DATABASE_URL credentials are forbidden in ENV=production."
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
