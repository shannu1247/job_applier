"""FastAPI application factory."""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import (
    analytics,
    applications,
    auth,
    automation,
    emails,
    excel,
    followups,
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

# Sent on every API response. The API only serves JSON (and files you download), so
# it may never be framed, sniffed or cached by shared caches.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
DOCS_PATHS = ("/docs", "/openapi.json")  # Swagger UI needs scripts; dev only


def check_production(settings: Settings) -> None:
    """Refuse to start in production with unsafe settings."""
    if settings.environment != "production":
        return
    problems = []
    secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
    if len(secret) < 32:
        problems.append("JWT_SECRET must be at least 32 characters")
    if any(o.strip() == "*" for o in settings.cors_origins):
        problems.append("CORS_ORIGINS must list your site, not '*'")
    if not settings.rate_limit_enabled:
        problems.append("RATE_LIMIT_ENABLED must be true")
    if problems:
        raise RuntimeError("Unsafe production settings: " + "; ".join(problems))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    check_production(settings)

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

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN202
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            if k == "Content-Security-Policy" and request.url.path.startswith(DOCS_PATHS):
                continue
            response.headers.setdefault(k, v)
        if settings.environment == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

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

    routers = (health, auth, profile, resumes, jobs, applications, emails, integrations, excel,
               automation, followups, analytics)  # fmt: skip
    for router in (m.router for m in routers):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()
