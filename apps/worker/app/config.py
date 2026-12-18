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
    redis_url: str = Field(default="redis://localhost:6379/0")
    arq_max_tries: int = Field(default=3, ge=1, le=10)
    arq_job_timeout_seconds: int = Field(default=60, ge=5, le=3600)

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
