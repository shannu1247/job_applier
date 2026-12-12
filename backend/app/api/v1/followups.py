"""Follow-up emails: candidates, schedule, draft (then the normal approve-and-send), cancel."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbDep
from app.models import Application, Email, Followup
from app.schemas.email import EmailOut
from app.schemas.followup import CandidateOut, FollowupOut, ScheduleIn
from app.services import emails as email_svc
from app.services import followups as svc

router = APIRouter(prefix="/followups", tags=["followups"])


def _out(db: Session, f: Followup, now: datetime) -> FollowupOut:
    app = db.get(Application, f.application_id)
    original = db.get(Email, f.original_email_id)
    fu = db.get(Email, f.followup_email_id) if f.followup_email_id else None
    return FollowupOut(
        id=f.id,
        application_id=f.application_id,
        app_public_id=app.public_id if app else None,
        company=app.job.company_name if app else None,
        title=app.job.title if app else None,
        to_email=original.to_email if original else None,
        original_email_id=f.original_email_id,
        interval_days=f.interval_days,
        due_at=f.due_at,
        due=f.status in svc.OPEN and f.due_at <= now,
        status=f.status,
        followup_email_id=f.followup_email_id,
        email_status=fu.status if fu else None,
        created_at=f.created_at,
    )


@router.get("/candidates", response_model=list[CandidateOut])
def candidates(
    user: CurrentUser, db: DbDep, min_days: Annotated[int, Query(ge=0, le=90)] = svc.DEFAULT_DAYS
) -> list:
    """Sent cold emails with no answer yet, at least `min_days` old."""
    return svc.candidates(db, user.id, min_days)


@router.get("", response_model=list[FollowupOut])
def list_followups(user: CurrentUser, db: DbDep) -> list[FollowupOut]:
    now = datetime.now(UTC)
    return [_out(db, f, now) for f in svc.list_followups(db, user.id)]


@router.post("", response_model=FollowupOut, status_code=status.HTTP_201_CREATED)
def schedule(body: ScheduleIn, user: CurrentUser, db: DbDep) -> FollowupOut:
    f = svc.schedule(db, user.id, body.application_id, body.interval_days)
    return _out(db, f, datetime.now(UTC))


@router.post("/{followup_id}/draft", response_model=EmailOut)
def draft(followup_id: uuid.UUID, user: CurrentUser, db: DbDep) -> EmailOut:
    """Write the follow-up; review it, then send with /emails/drafts/{id}/approve-and-send."""
    return email_svc.to_out(db, svc.draft(db, user, followup_id))


@router.post("/{followup_id}/cancel", response_model=FollowupOut)
def cancel(followup_id: uuid.UUID, user: CurrentUser, db: DbDep) -> FollowupOut:
    return _out(db, svc.cancel(db, user.id, followup_id), datetime.now(UTC))
