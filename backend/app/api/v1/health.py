"""Health endpoints.

- `/health`        liveness: the API process is up. Never touches other services.
- `/health/ready`  readiness: Postgres and Redis both answer. Returns 503 if not.
"""

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.redis_client import check_redis
from app.db.session import check_database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

CheckStatus = Literal["ok", "error"]


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    app: str
    environment: str


class ReadinessResponse(BaseModel):
    status: CheckStatus
    checks: dict[str, CheckStatus]


def get_checks() -> dict[str, Callable[[], None]]:
    """Dependency so tests can swap in fake checks."""
    return {"database": check_database, "redis": check_redis}


SettingsDep = Annotated[Settings, Depends(get_settings)]
ChecksDep = Annotated[dict[str, Callable[[], None]], Depends(get_checks)]


@router.get("/health", response_model=LivenessResponse)
def liveness(settings: SettingsDep) -> LivenessResponse:
    return LivenessResponse(status="ok", app=settings.app_name, environment=settings.environment)


@router.get("/health/ready", response_model=ReadinessResponse)
def readiness(
    response: Response,
    checks: ChecksDep,
) -> ReadinessResponse:
    results: dict[str, CheckStatus] = {}
    for name, check in checks.items():
        try:
            check()
            results[name] = "ok"
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
            # Log only the error type: connection strings can hold passwords.
            logger.warning(
                "readiness check failed",
                extra={"check": name, "error": type(exc).__name__},
            )
            results[name] = "error"

    overall: CheckStatus = "ok" if all(v == "ok" for v in results.values()) else "error"
    if overall != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status=overall, checks=results)
