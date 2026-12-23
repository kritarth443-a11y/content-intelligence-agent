from __future__ import annotations

from functools import lru_cache
from typing import Literal

from arq.connections import RedisSettings
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerConfig(BaseSettings):
    """Typed environment settings for the ARQ worker process."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    env: Literal["development", "test", "staging", "production"] = Field(default="development")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(default="INFO")
    database_url: str = Field(
        default="postgresql+asyncpg://cia_user:change_me_local_only@localhost:5432/content_intelligence"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    storage_root: str = Field(default="./storage", min_length=1)
    arq_max_tries: int = Field(default=3, ge=1, le=10)
    arq_job_timeout_seconds: int = Field(default=600, ge=5, le=3600)
    arq_poll_delay_seconds: float = Field(default=1.0, ge=0.2, le=30.0)
    ffprobe_timeout_seconds: float = Field(default=30.0, gt=1.0, le=300.0)
    ffmpeg_timeout_seconds: float = Field(default=120.0, gt=1.0, le=3600.0)
    min_free_disk_mb: int = Field(default=256, ge=0)
    media_temp_root: str | None = Field(default=None)
    stale_workspace_max_age_seconds: float = Field(default=3600.0, ge=60.0)
    max_video_duration_seconds: int = Field(default=7200, ge=1)

    transcription_provider: Literal["faster_whisper", "fake", "mock"] = Field(
        default="faster_whisper"
    )
    transcription_model_size: Literal["tiny", "base", "small", "medium"] = Field(default="base")
    transcription_device: Literal["cpu", "cuda", "auto"] = Field(default="cpu")
    transcription_compute_type: Literal["int8", "float16", "float32", "default"] = Field(
        default="int8"
    )
    transcription_cpu_threads: int = Field(default=0, ge=0, le=128)
    transcription_download_root: str | None = Field(default=None)
    transcription_vad_filter: bool = Field(default=True)
    transcription_timeout_seconds: float = Field(default=600.0, gt=5.0, le=3600.0)

    llm_provider: Literal["fake", "mock", "gemini", "openai", "openai_compatible"] = Field(
        default="gemini"
    )
    llm_model_id: str | None = Field(default=None)
    llm_timeout_seconds: float = Field(default=60.0, gt=1.0, le=600.0)
    llm_max_repair_attempts: int = Field(default=2, ge=0, le=5)
    max_llm_calls_per_analysis: int = Field(default=24, ge=1, le=200)
    max_estimated_cost_usd_per_analysis: float = Field(default=0.50, gt=0.0, le=50.0)
    clip_prompt_version: str = Field(default="p7-v1", min_length=1, max_length=32)
    max_clip_llm_calls_per_run: int = Field(default=12, ge=1, le=100)
    max_clip_estimated_cost_usd_per_run: float = Field(default=0.35, gt=0.0, le=50.0)
    publishing_prompt_version: str = Field(default="p8-v1", min_length=1, max_length=32)
    max_publishing_llm_calls_per_run: int = Field(default=6, ge=1, le=50)
    max_publishing_estimated_cost_usd_per_run: float = Field(default=0.25, gt=0.0, le=50.0)
    style_prompt_version: str = Field(default="p11.5-v1", min_length=1, max_length=32)
    max_style_llm_calls_per_run: int = Field(default=4, ge=1, le=20)
    max_style_estimated_cost_usd_per_run: float = Field(default=0.35, gt=0.0, le=50.0)
    style_reference_max_duration_seconds: int = Field(default=300, ge=10, le=1800)
    export_ffmpeg_timeout_seconds: float = Field(default=600.0, gt=5.0, le=3600.0)

    # Phase 12: Production Security, Worker Scaling, Threads, Storage & Reliability
    storage_backend: Literal["local", "s3"] = Field(default="local")
    integration_encryption_key: str | None = Field(default=None)
    allow_non_tls_db_in_private_vpc: bool = Field(default=False)
    allow_non_tls_redis_in_private_vpc: bool = Field(default=False)
    ffmpeg_threads: int = Field(default=2, ge=1, le=32)
    worker_profile: Literal["all", "io", "media"] = Field(default="all")
    worker_concurrency_max_per_workspace: int = Field(default=4, ge=1, le=64)
    worker_heartbeat_ttl_seconds: int = Field(default=45, ge=10, le=300)
    db_statement_timeout_ms: int = Field(default=15000, ge=1000, le=120000)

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
    def reject_mock_providers_in_production(self) -> WorkerConfig:
        if self.env in {"staging", "production"} and self.transcription_provider in {"fake", "mock"}:
            raise ValueError(
                "TRANSCRIPTION_PROVIDER cannot use mock/fake providers when ENV=production."
            )
        if self.env in {"staging", "production"} and self.llm_provider in {"fake", "mock"}:
            raise ValueError(
                "LLM_PROVIDER cannot use mock/fake providers when ENV=production."
            )
        return self

    def to_redis_settings(self) -> RedisSettings:
        return RedisSettings.from_dsn(self.redis_url)


@lru_cache(maxsize=1)
def get_worker_config() -> WorkerConfig:
    return WorkerConfig()
