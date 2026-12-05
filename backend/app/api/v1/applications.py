import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbDep
from app.models import Application, ApplicationEvent
from app.models.enums import ApplicationMethod
from app.schemas.application import (
    ApplicationCreate,
    ApplicationOut,
    DisplayStatus,
    EventOut,
    OutcomeUpdate,
    StageUpdate,
)
from app.schemas.common import Page
from app.services import applications as svc

router = APIRouter(prefix="/applications", tags=["applications"])


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(body: ApplicationCreate, user: CurrentUser, db: DbDep) -> Application:
    return svc.create_application(db, user.id, body.job_id, body.method, body.resume_id)


@router.get("", response_model=Page[ApplicationOut])
def list_applications(
    user: CurrentUser,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    company: Annotated[str | None, Query(max_length=100)] = None,
    role: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[DisplayStatus | None, Query(alias="status")] = None,
    method: ApplicationMethod | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ApplicationOut]:
    rows, total = svc.list_applications(
        db, user.id, q=q, company=company, role=role, status=status_, method=method,
        date_from=date_from, date_to=date_to, limit=limit, offset=offset,
    )  # fmt: skip
    return Page(items=[ApplicationOut.model_validate(a) for a in rows], total=total,
                limit=limit, offset=offset)  # fmt: skip


@router.get("/{app_id}", response_model=ApplicationOut)
def get_application(app_id: uuid.UUID, user: CurrentUser, db: DbDep) -> Application:
    return svc.get_application(db, user.id, app_id)


@router.get("/{app_id}/events", response_model=list[EventOut])
def get_events(app_id: uuid.UUID, user: CurrentUser, db: DbDep) -> list[ApplicationEvent]:
    return svc.list_events(db, user.id, app_id)


@router.patch("/{app_id}/outcome", response_model=ApplicationOut)
def patch_outcome(
    app_id: uuid.UUID, body: OutcomeUpdate, user: CurrentUser, db: DbDep
) -> Application:
    return svc.update_outcome(db, user.id, app_id, body, source="ui")


@router.patch("/{app_id}/stage", response_model=ApplicationOut)
def patch_stage(app_id: uuid.UUID, body: StageUpdate, user: CurrentUser, db: DbDep) -> Application:
    return svc.set_stage(db, user.id, app_id, body.stage)
