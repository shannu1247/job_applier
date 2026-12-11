"""FastAPI application factory."""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import (
    applications,
    auth,
    emails,
    excel,
    health,
    integrations,
    jobs,
    profile,
    resumes,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        # Hide interactive docs in production.
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Idempotency-Key", "X-CSRF-Token"],
    )

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.detail, **exc.extra}
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        # Never leak internals to the client; log the type and path only.
        logger.error(
            "unhandled error",
            extra={"path": request.url.path, "error": type(exc).__name__},
            exc_info=settings.environment != "production",
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    routers = (health, auth, profile, resumes, jobs, applications, emails, integrations, excel)
    for router in (m.router for m in routers):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
