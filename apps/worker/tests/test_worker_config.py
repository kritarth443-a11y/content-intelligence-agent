from __future__ import annotations

from pydantic import ValidationError
import pytest

from app.config import WorkerConfig
from app.main import WorkerSettings


def test_worker_config_parses_redis_settings() -> None:
    cfg = WorkerConfig(env="test", redis_url="redis://redis:6379/2", arq_max_tries=4)
    redis_settings = cfg.to_redis_settings()
    assert redis_settings.host == "redis"
    assert redis_settings.port == 6379
    assert redis_settings.database == 2


def test_worker_config_rejects_invalid_redis_url() -> None:
    with pytest.raises(ValidationError):
        WorkerConfig(env="test", redis_url="http://localhost:6379")


def test_worker_settings_registers_ping_job() -> None:
    func_names = [fn.__name__ for fn in WorkerSettings.functions]
    assert "ping_job" in func_names
    assert WorkerSettings.max_tries >= 1
    assert WorkerSettings.job_timeout >= 5
    assert WorkerSettings.poll_delay >= 0.2


def test_worker_config_arq_poll_delay_validation() -> None:
    default_cfg = WorkerConfig(env="test")
    assert default_cfg.arq_poll_delay_seconds == 1.0

    custom_cfg = WorkerConfig(env="test", arq_poll_delay_seconds=2.5)
    assert custom_cfg.arq_poll_delay_seconds == 2.5

    with pytest.raises(ValidationError):
        WorkerConfig(env="test", arq_poll_delay_seconds=0.1)

    with pytest.raises(ValidationError):
        WorkerConfig(env="test", arq_poll_delay_seconds=30.1)
