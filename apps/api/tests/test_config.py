from __future__ import annotations

from pydantic import ValidationError
import pytest

from app.core.config import Settings


def test_default_settings_valid() -> None:
    settings = Settings(env="development")
    assert settings.env == "development"
    assert settings.allow_mock_providers is False
    assert settings.llm_provider == "unconfigured"


def test_invalid_database_url_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(env="test", database_url="sqlite:///./local.db")


def test_invalid_redis_url_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(env="test", redis_url="http://localhost:6379")


_PROD_DB = "postgresql+asyncpg://prod_user:strong_prod_pass@db:5432/content_intelligence"


def test_production_rejects_default_placeholder_database_url() -> None:
    with pytest.raises(ValidationError, match="placeholder DATABASE_URL"):
        Settings(
            env="production",
            storage_backend="s3",
            llm_provider="gemini",
            transcription_provider="faster_whisper",
        )


def test_production_rejects_allow_mock_providers() -> None:
    with pytest.raises(ValidationError, match="forbidden in ENV=production"):
        Settings(env="production", database_url=_PROD_DB, allow_mock_providers=True)


def test_production_rejects_mock_llm_provider() -> None:
    with pytest.raises(ValidationError, match="forbidden in ENV=production"):
        Settings(env="production", database_url=_PROD_DB, llm_provider="mock")


def test_production_rejects_mock_transcription_provider() -> None:
    with pytest.raises(ValidationError, match="forbidden in ENV=production"):
        Settings(env="production", database_url=_PROD_DB, transcription_provider="mock")


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("DEBUG", "true", "DEBUG=true"),
        ("STORAGE_BACKEND", "local", "STORAGE_BACKEND=local"),
    ],
)
def test_environment_name_alias_enforces_production_guards(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
    message: str,
) -> None:
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOW_MOCK_PROVIDERS", "false")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "faster_whisper")
    monkeypatch.setenv("DATABASE_URL", _PROD_DB)
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None)


def test_development_rejects_implicit_mock_providers() -> None:
    with pytest.raises(ValidationError, match="ALLOW_MOCK_PROVIDERS=true"):
        Settings(env="development", llm_provider="mock", allow_mock_providers=False)
    with pytest.raises(ValidationError, match="ALLOW_MOCK_PROVIDERS=true"):
        Settings(env="development", transcription_provider="mock", allow_mock_providers=False)
