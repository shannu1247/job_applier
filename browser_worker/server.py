"""The browser helper's small HTTP API. Only the Job Applier API talks to it.

Listens on 127.0.0.1 only and needs the shared token (BROWSER_WORKER_TOKEN) on every
call. It keeps no data: profile values and the resume arrive per session and the
session's temp folder is deleted when it ends. It never logs field values.
"""

import asyncio
import contextlib
import ipaddress
import logging
import secrets
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from browser_worker.config import Settings
from browser_worker.field_mapper import PROFILE_KEYS
from browser_worker.sessions import SessionError, SessionManager

logger = logging.getLogger(__name__)

MAX_RESUME_B64 = 7_000_000  # about 5 MB of PDF


class ResumeIn(BaseModel):
    filename: str = Field(max_length=255)
    content_b64: str = Field(max_length=MAX_RESUME_B64)


class StartIn(BaseModel):
    url: str = Field(max_length=2000)
    profile: dict[str, str | None] = {}
    resume: ResumeIn | None = None


class UpdateIn(BaseModel):
    values: dict[str, Annotated[str, Field(max_length=5000)]]


def _check_url(url: str, allow_local: bool) -> None:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise HTTPException(422, "Only http and https pages can be opened.")
    if allow_local:
        return
    host = p.hostname
    try:
        if not ipaddress.ip_address(host).is_global:
            raise HTTPException(422, "Local network addresses are not allowed.")
    except ValueError:
        if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
            raise HTTPException(422, "Local network addresses are not allowed.") from None


def create_app(settings: Settings) -> FastAPI:
    manager = SessionManager(settings)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        async def reaper() -> None:
            while True:
                await asyncio.sleep(30)
                await manager.reap()

        task = asyncio.create_task(reaper())
        try:
            yield
        finally:
            task.cancel()
            await manager.shutdown()

    app = FastAPI(title="Job Applier browser helper", docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)  # fmt: skip
    app.state.manager = manager

    def auth(x_worker_token: Annotated[str, Header()] = "") -> None:
        if not secrets.compare_digest(x_worker_token, settings.token):
            raise HTTPException(401, "Bad token")

    @app.exception_handler(SessionError)
    async def session_error(request: Request, exc: SessionError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": exc.message})

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "headless": settings.headless}

    @app.post("/sessions", dependencies=[Depends(auth)])
    async def start(body: StartIn) -> dict:
        _check_url(body.url, settings.allow_local)
        profile = {k: v for k, v in body.profile.items() if k in PROFILE_KEYS}
        resume = body.resume.model_dump() if body.resume else None
        result = await manager.start(body.url, profile, resume)
        logger.info("session started", extra={"adapter": result["adapter"],
                    "status": result["status"], "fields": len(result["fields"])})  # fmt: skip
        return result

    @app.get("/sessions/{session_id}", dependencies=[Depends(auth)])
    async def get(session_id: str) -> dict:
        return await manager.get(session_id)

    @app.patch("/sessions/{session_id}/fields", dependencies=[Depends(auth)])
    async def update(session_id: str, body: UpdateIn) -> dict:
        return await manager.update(session_id, body.values)

    @app.post("/sessions/{session_id}/submit", dependencies=[Depends(auth)])
    async def submit(session_id: str) -> dict:
        result = await manager.submit(session_id)
        logger.info("submit", extra={"result": result["result"]})
        return result

    @app.delete("/sessions/{session_id}", dependencies=[Depends(auth)], status_code=204)
    async def close(session_id: str) -> None:
        await manager.close(session_id)

    return app
