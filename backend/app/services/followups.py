"""Follow-up emails (Phase 11): candidates, schedule, draft, then the normal approve-and-send.

Rules:
- A candidate is a cold email that Gmail sent, whose outcome is still "pending", older
  than N days, with fewer than MAX_FOLLOWUPS follow-ups sent and none open right now.
- The draft is a short, fixed, polite template (no AI): it repeats only facts already
  in the first email (role, company, date). You can edit it; the rules are checked again.
- It goes out only when you approve, in the same Gmail conversation as the first email
  (threadId + In-Reply-To/References, subject "Re: ...").
- If the recruiter has replied (you changed the outcome), the follow-up is refused.
- Nothing is sent automatically when a follow-up becomes due: it is only listed as due.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidStateError, NotFoundError
from app.domain.email_rules import count_words
from app.models import Application, Email, Followup, Job, User
from app.models.enums import (
    ApplicationMethod,
    EmailKind,
    EmailStatus,
    EventActor,
    FollowupStatus,
    Outcome,
)
from app.services import applications as apps
from app.services.emails import recheck

DEFAULT_DAYS = 7
MAX_FOLLOWUPS = 2
OPEN = (FollowupStatus.SCHEDULED, FollowupStatus.DRAFTED)


@dataclass
class Candidate:
    application_id: uuid.UUID
    app_public_id: str
    company: str
    title: str
    to_email: str
    original_email_id: uuid.UUID
    last_sent_at: datetime
    days_since: int
    followups_sent: int


# ---------------------------------------------------------------- helpers


def _thread(db: Session, original: Email) -> list[Email]:
    """The first email and every follow-up already sent after it, oldest first."""
    later = db.scalars(
        select(Email)
        .where(Email.parent_email_id == original.id, Email.status == EmailStatus.SENT)
        .order_by(Email.sent_at)
    )
    return [original, *later]


def _sent_count(db: Session, original_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count()).select_from(Email).where(
            Email.parent_email_id == original_id,
            Email.kind == EmailKind.FOLLOWUP,
            Email.status == EmailStatus.SENT,
        )
    ) or 0  # fmt: skip


def _original(db: Session, app: Application) -> Email | None:
    return db.scalar(
        select(Email)
        .where(
            Email.application_id == app.id,
            Email.kind == EmailKind.COLD,
            Email.status == EmailStatus.SENT,
        )  # fmt: skip
        .order_by(Email.sent_at)
        .limit(1)
    )


def _pending(app: Application) -> bool:
    return app.outcome is None or app.outcome.outcome == Outcome.PENDING


def _has_open(db: Session, app_id: uuid.UUID) -> bool:
    return db.scalar(
        select(Followup.id).where(Followup.application_id == app_id, Followup.status.in_(OPEN))
    ) is not None  # fmt: skip


def get_followup(db: Session, user_id: uuid.UUID, fid: uuid.UUID) -> Followup:
    f = db.scalar(select(Followup).where(Followup.id == fid, Followup.user_id == user_id))
    if f is None:
        raise NotFoundError("Follow-up not found")
    return f


# ---------------------------------------------------------------- queries


def candidates(
    db: Session, user_id: uuid.UUID, min_days: int = DEFAULT_DAYS, now: datetime | None = None
) -> list[Candidate]:
    now = now or datetime.now(UTC)
    apps_ = db.scalars(
        select(Application).where(
            Application.user_id == user_id,
            Application.method == ApplicationMethod.COLD_EMAIL,
            Application.email_sent.is_(True),
        )
    ).unique()
    out: list[Candidate] = []
    for app in apps_:
        if not _pending(app) or _has_open(db, app.id):
            continue
        original = _original(db, app)
        if original is None or original.sent_at is None:
            continue
        thread = _thread(db, original)
        sent = len(thread) - 1
        if sent >= MAX_FOLLOWUPS:
            continue
        last = max(e.sent_at for e in thread if e.sent_at)
        days = (now - last).days
        if days < min_days:
            continue
        job = app.job
        out.append(Candidate(app.id, app.public_id, job.company_name, job.title,
                             original.to_email, original.id, last, days, sent))  # fmt: skip
    out.sort(key=lambda c: c.last_sent_at)
    return out


def list_followups(db: Session, user_id: uuid.UUID) -> list[Followup]:
    return list(db.scalars(
        select(Followup).where(Followup.user_id == user_id)
        .order_by(Followup.due_at.desc()).limit(200)
    ))  # fmt: skip


def due_count(db: Session, user_id: uuid.UUID, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    return db.scalar(
        select(func.count()).select_from(Followup).where(
            Followup.user_id == user_id, Followup.status.in_(OPEN), Followup.due_at <= now
        )
    ) or 0  # fmt: skip


# ---------------------------------------------------------------- actions


def schedule(
    db: Session,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    interval_days: int = DEFAULT_DAYS,
    now: datetime | None = None,
) -> Followup:
    now = now or datetime.now(UTC)
    app = apps.get_application(db, user_id, application_id)
    if app.method != ApplicationMethod.COLD_EMAIL or not app.email_sent:
        raise InvalidStateError("Follow-ups are for cold emails that were sent.")
    if not _pending(app):
        raise InvalidStateError("This application already has an outcome; no follow-up needed.")
    if _has_open(db, app.id):
        raise ConflictError("A follow-up is already planned for this application.")
    original = _original(db, app)
    if original is None or original.sent_at is None:
        raise InvalidStateError("The first email was not found (or its send was not confirmed).")
    thread = _thread(db, original)
    if len(thread) - 1 >= MAX_FOLLOWUPS:
        raise InvalidStateError(f"Already {MAX_FOLLOWUPS} follow-ups sent; better to stop here.")
    last = max(e.sent_at for e in thread if e.sent_at)
    f = Followup(
        user_id=user_id,
        application_id=app.id,
        original_email_id=original.id,
        interval_days=interval_days,
        due_at=max(last + timedelta(days=interval_days), now),
        status=FollowupStatus.SCHEDULED,
    )
    db.add(f)
    apps._event(db, app, "followup_scheduled", EventActor.USER, interval_days=interval_days)
    db.commit()
    db.refresh(f)
    return f


def _greeting(job: Job) -> str:
    name = (job.recruiter_name or "").strip().split()
    return f"Hi {name[0]}," if name else f"Hi {job.company_name} team,"


def _day(d: datetime) -> str:
    return f"{d.day} {d.strftime('%B')}"


def template(job: Job, first_sent: datetime, n: int) -> str:
    """The follow-up message (greeting + body + sign-off). n = 1 for the first follow-up."""
    if n <= 1:
        body = (
            f"I am following up on my email of {_day(first_sent)} about the {job.title} role "
            f"at {job.company_name}. I am still very interested in the role and would be happy "
            "to share more about my work or answer any questions.\n\n"
            "If the role has already been filled, I would be grateful to be considered for "
            "similar openings."
        )
    else:
        body = (
            f"I wanted to check in once more about the {job.title} role at {job.company_name}. "
            "I remain very interested and would welcome a short conversation whenever it suits "
            "you."
        )
    return f"{_greeting(job)}\n\n{body}\n\nThank you for your time.\n\nRegards,"


def _subject(original_subject: str) -> str:
    s = original_subject.strip()
    return s if s.lower().startswith("re:") else f"Re: {s}"


def draft(db: Session, user: User, fid: uuid.UUID, now: datetime | None = None) -> Email:
    """Write the follow-up draft (or return the one already written)."""
    now = now or datetime.now(UTC)
    f = get_followup(db, user.id, fid)
    if f.status == FollowupStatus.DRAFTED and f.followup_email_id:
        existing = db.get(Email, f.followup_email_id)
        if existing is not None:
            return existing
    if f.status != FollowupStatus.SCHEDULED and f.status != FollowupStatus.DRAFTED:
        raise InvalidStateError("This follow-up was already sent or cancelled.")
    app = apps.get_application(db, user.id, f.application_id)
    if not _pending(app):
        raise InvalidStateError("The recruiter already answered (outcome set); no follow-up.")
    original = db.get(Email, f.original_email_id)
    if original is None or original.sent_at is None:
        raise InvalidStateError("The first email was not found.")
    thread = _thread(db, original)
    job = app.job
    meta = original.generation_meta or {}
    message = template(job, original.sent_at, len(thread))
    email = Email(
        user_id=user.id,
        application_id=app.id,
        job_id=original.job_id,
        parent_email_id=original.id,
        kind=EmailKind.FOLLOWUP,
        status=EmailStatus.DRAFT,
        to_email=original.to_email,
        subject=_subject(original.subject),
        body=message,
        word_count=count_words(message),
        idempotency_key=uuid.uuid4().hex,
        generation_meta={
            "signature": meta.get("signature", ""),
            # The follow-up may repeat what the first email said, nothing new.
            "facts": [
                *meta.get("facts", []),
                f"First email: {original.body}",
                f"First email sent on: {_day(original.sent_at)}",
            ],
            "job_block": meta.get("job_block", ""),
            "allowed_skills": meta.get("allowed_skills", []),
            "followup_id": str(f.id),
            "model": "template",
        },
    )
    db.add(email)
    db.flush()
    email.generation_meta = {
        **email.generation_meta,
        "checks": [c.model_dump() for c in recheck(db, email)],
    }
    f.status = FollowupStatus.DRAFTED
    f.followup_email_id = email.id
    db.commit()
    db.refresh(email)
    return email


def cancel(db: Session, user_id: uuid.UUID, fid: uuid.UUID) -> Followup:
    f = get_followup(db, user_id, fid)
    if f.status == FollowupStatus.SENT:
        raise InvalidStateError("This follow-up was already sent.")
    if f.status == FollowupStatus.CANCELLED:
        return f
    if f.followup_email_id:
        e = db.get(Email, f.followup_email_id)
        if e is not None and e.status in (EmailStatus.SENDING, EmailStatus.NEEDS_CHECK):
            raise InvalidStateError("The follow-up is being sent or needs a check first.")
        if e is not None and e.status in (EmailStatus.DRAFT, EmailStatus.FAILED):
            f.followup_email_id = None
            db.delete(e)
    f.status = FollowupStatus.CANCELLED
    db.commit()
    db.refresh(f)
    return f


# ---------------------------------------------------------------- called by sending


def thread_headers(db: Session, email: Email) -> tuple[str | None, list[str], str | None]:
    """(In-Reply-To, References, Gmail threadId) for a follow-up."""
    original = db.get(Email, email.parent_email_id) if email.parent_email_id else None
    if original is None:
        return None, [], None
    ids = [e.rfc_message_id for e in _thread(db, original) if e.rfc_message_id]
    return (ids[-1] if ids else None), ids, original.gmail_thread_id


def check_can_send(db: Session, email: Email) -> None:
    app = db.get(Application, email.application_id) if email.application_id else None
    if app is not None and not _pending(app):
        raise InvalidStateError("The recruiter already answered (outcome set); not sending.")
    if email.parent_email_id and _sent_count(db, email.parent_email_id) >= MAX_FOLLOWUPS:
        raise InvalidStateError(f"Already {MAX_FOLLOWUPS} follow-ups sent for this email.")


def mark_sent(db: Session, email: Email) -> None:
    f = db.scalar(select(Followup).where(Followup.followup_email_id == email.id))
    if f is not None and f.status != FollowupStatus.SENT:
        f.status = FollowupStatus.SENT
    app = db.get(Application, email.application_id) if email.application_id else None
    if app is not None:
        apps._event(db, app, "followup_sent", EventActor.AGENT,
                    gmail_message_id=email.gmail_message_id, email_id=str(email.id))  # fmt: skip
    db.commit()
