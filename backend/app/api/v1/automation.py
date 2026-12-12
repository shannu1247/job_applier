"""Website applications through the browser helper. Submit happens only on approve."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, DbDep, LimitLLM, LimitSend
from app.llm.base import LLMProvider, get_llm
from app.models import Application
from app.schemas.automation import (
    AnswerCheck,
    AnswerIn,
    AnswerOut,
    FieldsIn,
    HelperStatus,
    RunOut,
    StartRunIn,
    run_out,
)
from app.services import automation as svc

router = APIRouter(prefix="/automation", tags=["automation"])
LLMDep = Annotated[LLMProvider, Depends(get_llm)]


def _out(db: DbDep, run) -> RunOut:  # noqa: ANN001
    app = db.get(Application, run.application_id) if run.application_id else None
    return run_out(run, app)


@router.get("/helper", response_model=HelperStatus)
def helper(user: CurrentUser) -> dict:
    """Is the browser helper running on this computer?"""
    return svc.helper_status()


@router.post(
    "/runs", response_model=RunOut, status_code=status.HTTP_201_CREATED, dependencies=[LimitSend]
)
def start(body: StartRunIn, user: CurrentUser, db: DbDep) -> RunOut:
    """Open the job's application page in the browser and fill what can be filled."""
    url = str(body.url) if body.url else None
    return _out(db, svc.start_run(db, user.id, body.job_id, url, body.resume_id))


@router.get("/runs", response_model=list[RunOut])
def runs(user: CurrentUser, db: DbDep) -> list[RunOut]:
    return [_out(db, r) for r in svc.list_runs(db, user.id)]


@router.get("/runs/{run_id}", response_model=RunOut)
def get(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return _out(db, svc.refresh(db, user.id, run_id))


@router.get("/runs/{run_id}/screenshot")
def screenshot(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> FileResponse:
    path = svc.screenshot_path(svc.get_run(db, user.id, run_id))
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.patch("/runs/{run_id}/fields", response_model=RunOut)
def fields(run_id: uuid.UUID, body: FieldsIn, user: CurrentUser, db: DbDep) -> RunOut:
    """Your changes from the review screen; they are typed into the page."""
    return _out(db, svc.update_fields(db, user.id, run_id, body.values))


@router.post("/runs/{run_id}/answer", response_model=AnswerOut, dependencies=[LimitLLM])
def answer(
    run_id: uuid.UUID, body: AnswerIn, user: CurrentUser, db: DbDep, llm: LLMDep
) -> AnswerOut:
    """An AI-written suggestion for one open question. Not typed into the page."""
    w = svc.write_answer(db, user, llm, run_id, body.field_id)
    return AnswerOut(
        field_id=body.field_id,
        answer=w.answer,
        note=w.note,
        checks=[AnswerCheck(key=c.key, ok=c.ok, message=c.message) for c in w.checks],
    )


@router.post("/runs/{run_id}/approve-submit", response_model=RunOut, dependencies=[LimitSend])
def approve(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    """Your approval: press submit once and record what the site says."""
    return _out(db, svc.approve_and_submit(db, user.id, run_id))


@router.post("/runs/{run_id}/confirm-submitted", response_model=RunOut)
def confirm(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return _out(db, svc.confirm_submitted(db, user.id, run_id))


@router.post("/runs/{run_id}/not-submitted", response_model=RunOut)
def not_submitted(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return _out(db, svc.mark_not_submitted(db, user.id, run_id))


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> RunOut:
    return _out(db, svc.cancel(db, user.id, run_id))
