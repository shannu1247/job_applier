"""Application tracking agent (deterministic, no LLM).

Rules from the spec, enforced here:
- An application counts as "email sent" only with proof from Gmail (a message id),
  and as "submitted" only with a site signal or the user's explicit confirmation.
- A failed or unclear attempt is recorded in `attempt_status`, never as success.
- One record per (job, method); repeating an action never creates a second record.
- Agent code never writes user-owned outcome fields. Only `update_outcome` does,
  and it is called from the outcome API and (Phase 10) the Excel import.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidStateError, NotFoundError
from app.models import (
    Application,
    ApplicationEvent,
    ApplicationOutcome,
    Job,
    Resume,
)
from app.models.enums import (
    ApplicationMethod,
    AttemptStatus,
    EventActor,
    Outcome,
    PipelineStatus,
    SubmissionConfirmation,
)
from app.schemas.application import DisplayStatus, OutcomeUpdate

_PIPELINE_ORDER = list(PipelineStatus)


def _advance(current: PipelineStatus, target: PipelineStatus) -> PipelineStatus:
    """Pipeline status only moves forward."""
    return max(current, target, key=_PIPELINE_ORDER.index)


def _event(db: Session, app: Application, type_: str, actor: EventActor, **payload: Any) -> None:
    db.add(ApplicationEvent(application_id=app.id, type=type_, actor=actor, payload=payload))


def _owned_resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID | None) -> Resume | None:
    if resume_id is None:
        return None
    resume = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
    if resume is None:
        raise NotFoundError("Resume not found")
    return resume


def get_application(db: Session, user_id: uuid.UUID, app_id: uuid.UUID) -> Application:
    app = db.scalar(
        select(Application).where(Application.id == app_id, Application.user_id == user_id)
    )
    if app is None:
        raise NotFoundError("Application not found")
    return app


def find_application(
    db: Session, user_id: uuid.UUID, job_id: uuid.UUID, method: ApplicationMethod
) -> Application | None:
    return db.scalar(
        select(Application).where(
            Application.user_id == user_id,
            Application.job_id == job_id,
            Application.method == method,
        )
    )


def create_application(
    db: Session,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    method: ApplicationMethod,
    resume_id: uuid.UUID | None = None,
    actor: EventActor = EventActor.USER,
) -> Application:
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user_id))
    if job is None:
        raise NotFoundError("Job not found")
    if existing := find_application(db, user_id, job_id, method):
        raise ConflictError(
            "An application for this job and method already exists",
            existing_application_id=str(existing.id),
        )
    resume = _owned_resume(db, user_id, resume_id)

    app = Application(
        user_id=user_id,
        job_id=job.id,
        method=method,
        resume_id=resume.id if resume else None,
        resume_filename=resume.original_filename if resume else None,
        outcome=ApplicationOutcome(outcome=Outcome.PENDING),
    )
    db.add(app)
    try:
        db.flush()
    except IntegrityError as e:  # concurrent create of the same (job, method)
        db.rollback()
        existing = find_application(db, user_id, job_id, method)
        raise ConflictError(
            "An application for this job and method already exists",
            existing_application_id=str(existing.id) if existing else None,
        ) from e
    _event(db, app, "created", actor, method=method.value)
    db.commit()
    db.refresh(app)
    return app


def get_or_create_application(
    db: Session,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    method: ApplicationMethod,
    resume_id: uuid.UUID | None = None,
) -> Application:
    """Used by the email and website flows: reuse the record if it exists."""
    if existing := find_application(db, user_id, job_id, method):
        return existing
    try:
        return create_application(db, user_id, job_id, method, resume_id, EventActor.AGENT)
    except ConflictError:
        existing = find_application(db, user_id, job_id, method)
        if existing is None:
            raise
        return existing


def set_stage(
    db: Session, user_id: uuid.UUID, app_id: uuid.UUID, stage: PipelineStatus
) -> Application:
    app = get_application(db, user_id, app_id)
    if stage not in (PipelineStatus.INTERESTED, PipelineStatus.READY_TO_APPLY):
        raise InvalidStateError("Sent/submitted can only be set by a confirmed action")
    if app.email_sent or app.submitted:
        raise InvalidStateError("This application was already sent or submitted")
    if app.pipeline_status != stage:
        _event(db, app, "stage_changed", EventActor.USER, old=app.pipeline_status.value,
               new=stage.value)  # fmt: skip
        app.pipeline_status = stage
        db.commit()
        db.refresh(app)
    return app


# ---- Agent-recorded results (called by the email and browser flows) ---------------------


def mark_email_sent(
    db: Session,
    app: Application,
    *,
    gmail_message_id: str,
    sent_at: datetime | None = None,
    email_id: uuid.UUID | None = None,
) -> Application:
    """Record a send that Gmail accepted. Requires Gmail's message id as proof."""
    if app.method != ApplicationMethod.COLD_EMAIL:
        raise InvalidStateError("Only cold-email applications can be marked as email sent")
    if not gmail_message_id or not gmail_message_id.strip():
        raise InvalidStateError("Cannot mark as sent without Gmail's message id")
    if app.email_sent:
        return app  # idempotent: a repeated confirmation changes nothing

    sent_at = sent_at or datetime.now(UTC)
    app.email_sent = True
    app.email_sent_at = sent_at
    app.date_applied = app.date_applied or sent_at.date()
    app.pipeline_status = _advance(app.pipeline_status, PipelineStatus.EMAIL_SENT)
    app.attempt_status = AttemptStatus.NONE
    app.attempt_error = None
    _event(db, app, "email_sent", EventActor.AGENT, gmail_message_id=gmail_message_id,
           email_id=str(email_id) if email_id else None)  # fmt: skip
    db.commit()
    db.refresh(app)
    return app


def confirm_email_sent_by_user(
    db: Session, app: Application, *, email_id: uuid.UUID, sent_at: datetime | None = None
) -> Application:
    """You checked your Gmail Sent folder after an unclear send and saw the email there.

    Gmail gave no message id in this case, so the proof is your confirmation, recorded
    as a user event (like a website submission you confirm yourself).
    """
    if app.method != ApplicationMethod.COLD_EMAIL:
        raise InvalidStateError("Only cold-email applications can be marked as email sent")
    if app.email_sent:
        return app
    sent_at = sent_at or datetime.now(UTC)
    app.email_sent = True
    app.email_sent_at = sent_at
    app.date_applied = app.date_applied or sent_at.date()
    app.pipeline_status = _advance(app.pipeline_status, PipelineStatus.EMAIL_SENT)
    app.attempt_status = AttemptStatus.NONE
    app.attempt_error = None
    _event(db, app, "email_sent", EventActor.USER, confirmation="user_confirmed",
           email_id=str(email_id))  # fmt: skip
    db.commit()
    db.refresh(app)
    return app


def mark_submitted(
    db: Session,
    app: Application,
    *,
    confirmation: SubmissionConfirmation,
    submitted_at: datetime | None = None,
    evidence: str | None = None,
) -> Application:
    """Record a website submission confirmed by the site or by the user."""
    if app.method != ApplicationMethod.WEBSITE:
        raise InvalidStateError("Only website applications can be marked as submitted")
    if app.submitted:
        return app

    submitted_at = submitted_at or datetime.now(UTC)
    app.submitted = True
    app.submitted_at = submitted_at
    app.submission_confirmation = confirmation
    app.date_applied = app.date_applied or submitted_at.date()
    app.pipeline_status = _advance(app.pipeline_status, PipelineStatus.APPLICATION_SUBMITTED)
    app.attempt_status = AttemptStatus.NONE
    app.attempt_error = None
    actor = (
        EventActor.USER
        if confirmation == SubmissionConfirmation.USER_CONFIRMED
        else EventActor.AGENT
    )
    _event(db, app, "submitted", actor, confirmation=confirmation.value, evidence=evidence)
    db.commit()
    db.refresh(app)
    return app


def record_attempt(
    db: Session, app: Application, status: AttemptStatus, error: str | None = None
) -> Application:
    """Record an attempt that did NOT succeed (or is still unclear). Never sets success flags."""
    if status == AttemptStatus.NONE:
        raise ValueError("Use mark_email_sent / mark_submitted for success")
    app.attempt_status = status
    app.attempt_error = (error or "")[:2000] or None
    _event(db, app, f"attempt_{status.value}", EventActor.AGENT, error=app.attempt_error)
    db.commit()
    db.refresh(app)
    return app


# ---- User-owned outcome ----------------------------------------------------------------


def update_outcome(
    db: Session,
    user_id: uuid.UUID,
    app_id: uuid.UUID,
    data: OutcomeUpdate,
    source: str = "ui",
) -> Application:
    app = get_application(db, user_id, app_id)
    outcome = app.outcome
    if outcome is None:  # defensive: every application gets one at creation
        outcome = ApplicationOutcome(application_id=app.id, outcome=Outcome.PENDING)
        app.outcome = outcome

    changes: dict[str, dict[str, Any]] = {}
    for key, new in data.model_dump(exclude_unset=True).items():
        if key == "outcome" and new is None:
            raise InvalidStateError("Outcome cannot be empty; use 'pending'")
        old = getattr(outcome, key)
        if old != new:
            changes[key] = {"old": _jsonable(old), "new": _jsonable(new)}
            setattr(outcome, key, new)

    if changes:
        outcome.updated_by_user_at = datetime.now(UTC)
        _event(db, app, "outcome_changed", EventActor.USER, source=source, changes=changes)
        db.commit()
        db.refresh(app)
    return app


def _jsonable(v: Any) -> Any:
    if isinstance(v, date):
        return v.isoformat()
    return v.value if hasattr(v, "value") else v


# ---- Queries ---------------------------------------------------------------------------


def _status_condition(status: DisplayStatus) -> Any:
    outcome_values = {o.value for o in Outcome}
    if status.value in outcome_values:
        return ApplicationOutcome.outcome == Outcome(status.value)
    return and_(
        ApplicationOutcome.outcome == Outcome.PENDING,
        Application.pipeline_status == PipelineStatus(status.value),
    )


def list_applications(
    db: Session,
    user_id: uuid.UUID,
    *,
    q: str | None = None,
    company: str | None = None,
    role: str | None = None,
    status: DisplayStatus | None = None,
    method: ApplicationMethod | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Application], int]:
    stmt = (
        select(Application)
        .join(Job, Job.id == Application.job_id)
        .join(ApplicationOutcome, ApplicationOutcome.application_id == Application.id)
        .where(Application.user_id == user_id)
    )
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Job.company_name).like(like),
                func.lower(Job.title).like(like),
                func.lower(Application.public_id).like(like),
            )
        )
    if company:
        stmt = stmt.where(func.lower(Job.company_name).like(f"%{company.lower()}%"))
    if role:
        stmt = stmt.where(func.lower(Job.title).like(f"%{role.lower()}%"))
    if status:
        stmt = stmt.where(_status_condition(status))
    if method:
        stmt = stmt.where(Application.method == method)
    if date_from:
        stmt = stmt.where(Application.date_applied >= date_from)
    if date_to:
        stmt = stmt.where(Application.date_applied <= date_to)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Application.date_applied.desc().nulls_last(), Application.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).unique()
    return list(rows), total


def list_events(db: Session, user_id: uuid.UUID, app_id: uuid.UUID) -> list[ApplicationEvent]:
    app = get_application(db, user_id, app_id)
    return list(
        db.scalars(
            select(ApplicationEvent)
            .where(ApplicationEvent.application_id == app.id)
            .order_by(ApplicationEvent.created_at)
        )
    )
