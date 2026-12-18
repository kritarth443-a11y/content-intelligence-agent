from __future__ import annotations

from functools import lru_cache
from typing import Literal

from arq.connections import RedisSettings
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerConfig(BaseSettings):
    """Typed environment settings for the ARQ worker process."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    env: Literal["development", "test", "production"] = Field(default="development")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(default="INFO")
    database_url: str = Field(
        default="postgresql+asyncpg://cia_user:change_me_local_only@localhost:5432/content_intelligence"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    storage_root: str = Field(default="./storage", min_length=1)
    arq_max_tries: int = Field(default=3, ge=1, le=10)
    arq_job_timeout_seconds: int = Field(default=300, ge=5, le=3600)
    ffprobe_timeout_seconds: float = Field(default=30.0, gt=1.0, le=300.0)
    ffmpeg_timeout_seconds: float = Field(default=120.0, gt=1.0, le=3600.0)
    min_free_disk_mb: int = Field(default=256, ge=0)
    media_temp_root: str | None = Field(default=None)
    stale_workspace_max_age_seconds: float = Field(default=3600.0, ge=60.0)
    max_video_duration_seconds: int = Field(default=7200, ge=1)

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

    def to_redis_settings(self) -> RedisSettings:
        return RedisSettings.from_dsn(self.redis_url)


@lru_cache(maxsize=1)
def get_worker_config() -> WorkerConfig:
    return WorkerConfig()
