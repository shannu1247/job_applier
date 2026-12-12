"""Approve-and-send a draft through Gmail, safely (PLAN R8).

Never sent twice:
- The request needs an `Idempotency-Key`. Repeating a key returns the saved result and
  never calls Gmail again (double click, network retry).
- The draft row is locked while its state moves to `sending`, and a partial unique
  index allows only one cold email per (job, recipient) in `sending`/`sent`.
- If Gmail's answer is unclear (timeout after the request went out, 5xx), the email
  becomes `needs_check` and is never retried automatically. You look in your Gmail
  Sent folder and say whether it is there.
- A `sending` row older than STALE_AFTER (the app stopped mid-send) becomes `needs_check`.

Sent only with proof: `sent` needs Gmail's message id, or your own confirmation after
a `needs_check`. Email text, addresses and tokens are never logged.
"""

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, InvalidStateError, NotFoundError
from app.domain.mime import MimeError, build_message, full_text, new_message_id
from app.integrations import google
from app.integrations.google import SendError
from app.models import Email, EmailAttachment, Resume, User
from app.models.enums import ApplicationMethod, AttemptStatus, EmailKind, EmailStatus
from app.services import applications as apps
from app.services import followups, gmail
from app.services.emails import recheck
from app.services.profile import get_or_create_profile
from app.services.resumes import file_path

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=5)
_KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{8,100}$")
SENDABLE = {EmailStatus.DRAFT, EmailStatus.FAILED}


class BadIdempotencyKeyError(AppError):
    status_code = 400


def _locked(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> Email:
    e = db.scalar(
        select(Email).where(Email.id == email_id, Email.user_id == user_id).with_for_update()
    )
    if e is None:
        raise NotFoundError("Email not found")
    return e


def _attachment(db: Session, email: Email) -> tuple[str, bytes] | None:
    att = db.scalar(select(EmailAttachment).where(EmailAttachment.email_id == email.id))
    if att is None:
        return None
    resume = db.get(Resume, att.resume_id) if att.resume_id else None
    if resume is None:
        raise InvalidStateError(
            "The resume attached to this draft was deleted. Write a new draft to attach another."
        )
    path = file_path(resume)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != att.sha256:
        raise InvalidStateError("The attached resume file changed on disk; write a new draft")
    return att.filename, data


def expire_stale_sending(db: Session, user_id: uuid.UUID, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    res = db.execute(
        update(Email)
        .where(
            Email.user_id == user_id,
            Email.status == EmailStatus.SENDING,
            Email.approved_at < now - STALE_AFTER,
        )
        .values(
            status=EmailStatus.NEEDS_CHECK,
            error="The app stopped while sending. Check your Gmail Sent folder.",
        )
    )
    if res.rowcount:
        logger.warning("stale sending emails marked needs_check", extra={"count": res.rowcount})
        db.commit()


def approve_and_send(
    db: Session, user: User, email_id: uuid.UUID, key: str | None, now: datetime | None = None
) -> Email:
    if not key or not _KEY_RE.match(key):
        raise BadIdempotencyKeyError(
            "Idempotency-Key header is required (8-100 letters, digits, - or _)"
        )
    now = now or datetime.now(UTC)

    # Repeat of a request we already handled: answer with the saved result, send nothing.
    email = _locked(db, user.id, email_id)
    if (email.generation_meta or {}).get("send_key") == key:
        db.commit()
        return email
    if email.status not in SENDABLE:
        db.commit()
        raise InvalidStateError(_not_sendable(email.status))
    db.commit()  # release the lock while we talk to Google about tokens

    conn = gmail.active_connection(db, user.id)
    if conn is None:
        raise InvalidStateError("Connect Gmail in Settings first.")
    token = gmail.access_token(db, conn, now)  # may refresh; raises if access is gone

    email = _locked(db, user.id, email_id)
    if (email.generation_meta or {}).get("send_key") == key:  # lost a race with itself
        db.commit()
        return email
    if email.status not in SENDABLE:
        db.commit()
        raise InvalidStateError(_not_sendable(email.status))
    is_followup = email.kind == EmailKind.FOLLOWUP
    if is_followup:
        try:
            followups.check_can_send(db, email)
        except InvalidStateError:
            db.commit()
            raise

    failed = [c for c in recheck(db, email) if not c.ok]
    if failed:
        db.commit()
        raise InvalidStateError(
            "Fix these checks before sending: " + "; ".join(c.message for c in failed),
            failed_checks=[c.key for c in failed],
        )
    attachment = _attachment(db, email)
    profile = get_or_create_profile(db, user.id)
    meta = dict(email.generation_meta or {})
    domain = (conn.account_email or "").partition("@")[2] or "job-applier.local"
    rfc_id = new_message_id(domain)
    in_reply_to, references, thread_id = (
        followups.thread_headers(db, email) if is_followup else (None, [], None)
    )
    try:
        mime = build_message(
            to=email.to_email,
            subject=email.subject,
            text=full_text(email.body, meta.get("signature", "")),
            message_id=rfc_id,
            sender=conn.account_email,
            sender_name=profile.full_name,
            attachment=attachment,
            in_reply_to=in_reply_to,
            references=references,
        )
    except MimeError as e:
        db.commit()
        raise InvalidStateError(f"This email cannot be sent: {e}") from e

    # Claim the send. The unique index stops a second email to this recipient for this job.
    email.status = EmailStatus.SENDING
    email.approved_at = now
    email.rfc_message_id = rfc_id
    email.error = None
    meta.update(send_key=key, sent_from=conn.account_email)
    email.generation_meta = meta
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError(
            "An email to this address for this job was already sent (or is being sent)."
        ) from e

    app = apps.get_or_create_application(
        db, user.id, email.job_id, ApplicationMethod.COLD_EMAIL, _resume_id(db, email)
    )
    email.application_id = app.id
    db.commit()

    try:
        msg_id, new_thread_id = google.send_raw(token, mime, thread_id)
    except SendError as e:
        email.status = EmailStatus.NEEDS_CHECK if e.unknown else EmailStatus.FAILED
        email.error = e.message
        db.commit()
        if not is_followup:  # a follow-up never changes the application's send state
            apps.record_attempt(
                db, app, AttemptStatus.NEEDS_CHECK if e.unknown else AttemptStatus.FAILED,
                e.message,
            )  # fmt: skip
        logger.info("email send not confirmed", extra={"email_id": str(email.id),
                    "result": email.status.value, "http_status": e.status})  # fmt: skip
        db.refresh(email)
        return email
    except Exception:
        # Anything unexpected after the claim: we cannot know, so never retry by itself.
        email.status = EmailStatus.NEEDS_CHECK
        email.error = "Something went wrong while sending. Check your Gmail Sent folder."
        db.commit()
        if not is_followup:
            apps.record_attempt(db, app, AttemptStatus.NEEDS_CHECK, email.error)
        logger.exception("email send crashed", extra={"email_id": str(email.id)})
        db.refresh(email)
        return email

    sent_at = datetime.now(UTC)
    email.status = EmailStatus.SENT
    email.gmail_message_id = msg_id
    email.gmail_thread_id = new_thread_id or thread_id or None
    email.sent_at = sent_at
    db.commit()
    if is_followup:
        followups.mark_sent(db, email)
    else:
        apps.mark_email_sent(db, app, gmail_message_id=msg_id, sent_at=sent_at,
                             email_id=email.id)  # fmt: skip
    logger.info("email sent", extra={"email_id": str(email.id)})
    db.refresh(email)
    return email


def resolve_needs_check(
    db: Session, user: User, email_id: uuid.UUID, was_sent: bool, now: datetime | None = None
) -> Email:
    """After an unclear send, you say whether the email is in your Gmail Sent folder."""
    now = now or datetime.now(UTC)
    email = _locked(db, user.id, email_id)
    if email.status != EmailStatus.NEEDS_CHECK:
        db.commit()
        raise InvalidStateError("Only emails marked 'check needed' can be resolved")
    app = apps.get_or_create_application(
        db, user.id, email.job_id, ApplicationMethod.COLD_EMAIL, _resume_id(db, email)
    )
    email = _locked(db, user.id, email_id)
    email.application_id = app.id
    meta = dict(email.generation_meta or {})
    meta["resolved_by_user"] = {"was_sent": was_sent, "at": now.isoformat()}
    email.generation_meta = meta
    is_followup = email.kind == EmailKind.FOLLOWUP
    if was_sent:
        email.status = EmailStatus.SENT
        email.sent_at = email.approved_at or now
        email.error = None
        try:
            db.commit()
        except IntegrityError as e:
            db.rollback()
            raise ConflictError("Another email to this address for this job is already sent") from e
        if is_followup:
            followups.mark_sent(db, email)
        else:
            apps.confirm_email_sent_by_user(db, app, email_id=email.id, sent_at=email.sent_at)
    else:
        email.status = EmailStatus.FAILED
        email.error = "Not in your Sent folder (you checked). You can send it again."
        db.commit()
        if not is_followup:
            apps.record_attempt(db, app, AttemptStatus.FAILED, email.error)
    db.refresh(email)
    return email


def _resume_id(db: Session, email: Email) -> uuid.UUID | None:
    return db.scalar(select(EmailAttachment.resume_id).where(EmailAttachment.email_id == email.id))


def _not_sendable(status: EmailStatus) -> str:
    return {
        EmailStatus.SENT: "This email was already sent.",
        EmailStatus.SENDING: "This email is being sent right now.",
        EmailStatus.NEEDS_CHECK: "Check your Gmail Sent folder first and tell us if it went out.",
    }.get(status, "This email cannot be sent in its current state.")
