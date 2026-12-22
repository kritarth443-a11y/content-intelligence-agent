from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import request_id_ctx
from app.infrastructure.storage.base import InvalidStorageKeyError, PresignedUrlUnsupportedError

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base domain/application error mapped cleanly to structured HTTP responses."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class ServiceUnavailableError(AppError):
    """Raised when a required backing dependency (DB, Redis) is unavailable."""

    def __init__(self, message: str = "Required service dependency is unavailable.") -> None:
        super().__init__(
            code="service_unavailable",
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, code: str = "not_found", message: str = "Resource not found.") -> None:
        super().__init__(code=code, message=message, status_code=status.HTTP_404_NOT_FOUND)


class ConflictError(AppError):
    """Raised when an operation conflicts with existing state (e.g., duplicate SHA256)."""

    def __init__(
        self,
        code: str = "conflict",
        message: str = "Resource conflict.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=code,
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            details=details,
        )


class PayloadTooLargeError(AppError):
    """Raised when an upload exceeds configured byte limits."""

    def __init__(self, message: str = "Uploaded payload exceeds size limit.") -> None:
        super().__init__(
            code="payload_too_large",
            message=message,
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )


def _resolve_request_id(request: Request) -> str | None:
    return request_id_ctx.get() or getattr(request.state, "request_id", None)


def _error_payload(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id if request_id is not None else request_id_ctx.get(),
        }
    }
    if details:
        body["error"]["details"] = details
    return body


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        req_id = _resolve_request_id(request)
        logger.warning(
            "Application error handled",
            extra={
                "extra_fields": {
                    "code": exc.code,
                    "status_code": exc.status_code,
                    "request_id": req_id,
                }
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.details, request_id=req_id),
        )

    @app.exception_handler(PresignedUrlUnsupportedError)
    async def handle_presigned_unsupported(
        request: Request,
        exc: PresignedUrlUnsupportedError,
    ) -> JSONResponse:
        req_id = _resolve_request_id(request)
        return JSONResponse(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            content=_error_payload("presigned_url_unsupported", str(exc), request_id=req_id),
        )

    @app.exception_handler(InvalidStorageKeyError)
    async def handle_invalid_storage_key(
        request: Request,
        exc: InvalidStorageKeyError,
    ) -> JSONResponse:
        req_id = _resolve_request_id(request)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_payload("invalid_storage_key", str(exc), request_id=req_id),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        req_id = _resolve_request_id(request)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_error_payload(
                "validation_error",
                "Request validation failed.",
                {"errors": jsonable_encoder(exc.errors(), custom_encoder={BaseException: str})},
                request_id=req_id,
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = _resolve_request_id(request)
        logger.exception(
            "Unhandled server exception",
            exc_info=exc,
            extra={"extra_fields": {"request_id": req_id}},
        )
        tracker = getattr(request.app.state, "error_tracker", None)
        if tracker is not None:
            tracker.capture_exception(exc, context={"path": request.url.path, "method": request.method})
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(
                "internal_server_error",
                "An unexpected internal error occurred.",
                request_id=req_id,
            ),
        )
