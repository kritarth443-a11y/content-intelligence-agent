from __future__ import annotations

from httpx import ASGITransport, AsyncClient
import pytest

from app.core.exceptions import AppError
from app.main import create_app


@pytest.mark.asyncio
async def test_app_error_handler_returns_structured_json() -> None:
    app = create_app()

    @app.get("/_test/app-error")
    async def trigger_app_error() -> None:
        raise AppError(code="bad_input", message="Invalid project parameter.", status_code=400)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/_test/app-error", headers={"X-Request-ID": "err-req-1"})

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "bad_input"
    assert body["error"]["message"] == "Invalid project parameter."
    assert body["error"]["request_id"] == "err-req-1"


@pytest.mark.asyncio
async def test_unhandled_error_does_not_leak_internals() -> None:
    app = create_app()

    @app.get("/_test/crash")
    async def trigger_crash() -> None:
        raise RuntimeError("secret-db-password-must-never-leak")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/_test/crash", headers={"X-Request-ID": "crash-req-1"})

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_server_error"
    assert body["error"]["request_id"] == "crash-req-1"
    assert "secret-db-password-must-never-leak" not in response.text
