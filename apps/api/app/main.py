from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.lifespan import app_lifespan
from app.middleware.security import (
    RateLimitMiddleware,
    RequestCorrelationMiddleware,
    SecurityHeadersMiddleware,
)


def create_app() -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.api_version,
        lifespan=app_lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[origin for origin in settings.cors_origins if origin.strip() != "*"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Accept",
            "Authorization",
            "Content-Type",
            "Range",
            "X-CSRF-Token",
            "X-Correlation-ID",
            "X-Request-ID",
            "X-Workspace-Id",
        ],
    )

    application.add_middleware(
        RateLimitMiddleware,
        enabled=settings.rate_limit_enabled,
        fail_closed_on_redis_error=(
            settings.env in {"staging", "production"} and settings.rate_limit_fail_closed_in_prod
        ),
        trusted_proxy_ips=tuple(settings.trusted_proxy_ips),
    )
    application.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=settings.enable_hsts or settings.env == "production",
    )
    application.add_middleware(RequestCorrelationMiddleware)

    register_exception_handlers(application)
    application.include_router(api_v1_router)
    return application


app = create_app()
