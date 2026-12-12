"""Website applications through the browser helper (Phase 9).

Flow: start -> the helper opens the page in a visible browser and fills what it can ->
you review every field (and change any) -> you approve -> submit is pressed ONCE ->
the result is recorded. Rules enforced here:
- Submit is never pressed without your approval, and never retried. A run is locked
  (SELECT ... FOR UPDATE) and moved to `submitting` before the helper is called.
- "Submitted" needs a confirmation signal from the site or your own confirmation.
  A timeout or unclear result is recorded as needing a check, never as success.
- LinkedIn and Workday are not filled automatically: the run is marked manual.
- CAPTCHA and login pages are never bypassed: you finish in the browser window.
"""

import base64
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import form_answer
from app.core.errors import ConflictError, InvalidStateError, NotFoundError
from app.integrations import browser_worker as worker
from app.llm.base import LLMProvider
from app.models import Application, AutomationRun, CandidateProfile, Job, Resume, User
from app.models.enums import (
    ApplicationMethod,
    AttemptStatus,
    AutomationStatus,
    SubmissionConfirmation,
)
from app.services import applications as apps
from app.services.emails import facts_for
from app.services.jobs import get_job
from app.services.profile import get_or_create_profile
from app.services.resumes import file_path, storage_root

logger = logging.getLogger(__name__)

SESSION_TTL = timedelta(minutes=20)  # same as the helper's
SUBMIT_STALE_AFTER = timedelta(minutes=5)
MAX_SCREENSHOTS = 10
MAX_RESUME_BYTES = 5 * 1024 * 1024

S = AutomationStatus
ACTIVE = {S.STARTED, S.FILLING, S.AWAITING_APPROVAL}
# After these, you can tell the app you submitted it yourself in the browser.
CONFIRMABLE = {S.AWAITING_APPROVAL, S.UNCONFIRMED, S.BLOCKED_CAPTCHA, S.BLOCKED_LOGIN,
               S.FAILED, S.MANUAL}  # fmt: skip
FINAL = {S.SUBMITTED, S.CANCELLED}

MANUAL_SITES = {
    "linkedin.com": "LinkedIn is never filled automatically (their rules forbid it). "
    "Open the job on LinkedIn and apply there yourself, then mark it submitted here.",
    "myworkdayjobs.com": "Workday needs an account for every company and is not filled "
    "automatically yet. Apply on the site yourself, then mark it submitted here.",
    "myworkday.com": "Workday needs an account for every company and is not filled "
    "automatically yet. Apply on the site yourself, then mark it submitted here.",
}


def manual_reason(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    for domain, reason in MANUAL_SITES.items():
        if host == domain or host.endswith("." + domain):
            return reason
    return None


# ---------------------------------------------------------------- payload


def _split_name(full: str | None) -> tuple[str | None, str | None]:
    parts = (full or "").split()
    if not parts:
        return None, None
    if len(parts) == 1:
        return parts[0], None
    return " ".join(parts[:-1]), parts[-1]


def profile_payload(p: CandidateProfile) -> dict[str, str | None]:
    """Only the values the helper may type into a form. Nothing sensitive."""
    first, last = _split_name(p.full_name)
    edu = max(p.educations, key=lambda e: e.end_year or 0) if p.educations else None
    current = next((x for x in reversed(p.experiences) if x.end_date is None), None)
    grad = (edu.end_year if edu else None) or p.graduation_year
    return {
        "first_name": first,
        "last_name": last,
        "full_name": p.full_name,
        "email": p.email,
        "phone": p.phone,
        "linkedin": p.linkedin_url,
        "github": p.github_url,
        "portfolio": p.portfolio_url,
        "location": p.location,
        "city": (p.location or "").split(",")[0].strip() or None,
        "college": (edu.institution if edu else None) or p.college,
        "degree": (edu.degree if edu else None) or p.degree,
        "discipline": (edu.field if edu else None) or p.specialization,
        "graduation_year": str(grad) if grad else None,
        "current_company": current.company if current else None,
        "current_title": current.role if current else None,
    }


def _resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID | None) -> Resume | None:
    if resume_id is not None:
        r = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
        if r is None:
            raise NotFoundError("Resume not found")
        return r
    return db.scalar(select(Resume).where(Resume.user_id == user_id, Resume.is_default))


def _resume_payload(r: Resume | None) -> dict[str, str] | None:
    if r is None:
        return None
    data = file_path(r).read_bytes()
    if len(data) > MAX_RESUME_BYTES:
        raise InvalidStateError("This resume is larger than 5 MB; most job sites refuse it.")
    return {"filename": r.original_filename, "content_b64": base64.b64encode(data).decode()}


# ---------------------------------------------------------------- state


def _screens_dir(run: AutomationRun) -> Path:
    return storage_root() / "screenshots" / str(run.user_id) / str(run.id)


def _save_screenshot(run: AutomationRun, b64: str | None) -> None:
    if not b64:
        return
    try:
        data = base64.b64decode(b64, validate=True)
    except ValueError:
        return
    folder = _screens_dir(run)
    folder.mkdir(parents=True, exist_ok=True)
    n = len(run.screenshots) + 1
    path = folder / f"{n:03d}.png"
    path.write_bytes(data)
    shots = [*run.screenshots, path.relative_to(storage_root()).as_posix()]
    for old in shots[:-MAX_SCREENSHOTS]:
        (storage_root() / old).unlink(missing_ok=True)
    run.screenshots = shots[-MAX_SCREENSHOTS:]


def _apply_state(run: AutomationRun, state: dict[str, Any]) -> None:
    """Copy what the helper reported into the run."""
    try:
        run.status = AutomationStatus(state.get("status") or "failed")
    except ValueError:
        run.status = S.FAILED
    run.worker_session_id = state.get("session_id") or run.worker_session_id
    run.adapter = state.get("adapter") or run.adapter
    run.message = state.get("message")
    run.page_title = (state.get("page_title") or "")[:500] or None
    if isinstance(state.get("fields"), list):
        run.fields = state["fields"]
    if state.get("errors"):
        run.error = "\n".join(str(e) for e in state["errors"])[:2000]
    if state.get("evidence"):
        run.evidence = str(state["evidence"])[:2000]
    _save_screenshot(run, state.get("screenshot_b64"))


def _application(db: Session, run: AutomationRun) -> Application | None:
    return db.get(Application, run.application_id) if run.application_id else None


def _expire(db: Session, run: AutomationRun) -> None:
    """Runs left open past the helper's 20 minutes, or stuck in submitting."""
    now = datetime.now(UTC)
    if run.status in ACTIVE and now - run.updated_at > SESSION_TTL:
        run.status = S.CANCELLED
        run.message = "The browser session timed out after 20 minutes. Start again."
        run.worker_session_id = None
        db.commit()
    elif run.status == S.SUBMITTING and now - (run.submit_pressed_at or run.updated_at) > (
        SUBMIT_STALE_AFTER
    ):
        run.status = S.UNCONFIRMED
        run.message = ("We lost track of this submission. Check the site (or your email for a "
                       "confirmation), then tell the app whether it went through.")  # fmt: skip
        app = _application(db, run)
        if app is not None and not app.submitted:
            apps.record_attempt(db, app, AttemptStatus.NEEDS_CHECK, run.message)
        db.commit()


# ---------------------------------------------------------------- queries


def get_run(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, *, lock: bool = False
) -> AutomationRun:
    q = select(AutomationRun).where(AutomationRun.id == run_id, AutomationRun.user_id == user_id)
    if lock:
        q = q.with_for_update()
    run = db.scalar(q)
    if run is None:
        raise NotFoundError("Automation run not found")
    return run


def list_runs(db: Session, user_id: uuid.UUID, limit: int = 50) -> list[AutomationRun]:
    runs = list(db.scalars(
        select(AutomationRun).where(AutomationRun.user_id == user_id)
        .order_by(AutomationRun.created_at.desc()).limit(limit)
    ))  # fmt: skip
    for r in runs:
        _expire(db, r)
    return runs


def screenshot_path(run: AutomationRun) -> Path:
    if not run.screenshots:
        raise NotFoundError("No screenshot for this run")
    path = (storage_root() / run.screenshots[-1]).resolve()
    if storage_root() not in path.parents or not path.is_file():
        raise NotFoundError("Screenshot not found")
    return path


def helper_status() -> dict[str, Any]:
    try:
        h = worker.health()
    except (worker.WorkerNotConfiguredError, worker.WorkerUnavailableError) as e:
        return {"configured": not isinstance(e, worker.WorkerNotConfiguredError),
                "reachable": False, "headless": None, "detail": e.detail}  # fmt: skip
    return {"configured": True, "reachable": True, "headless": bool(h.get("headless")),
            "detail": None}  # fmt: skip


# ---------------------------------------------------------------- actions


def start_run(
    db: Session,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    url: str | None = None,
    resume_id: uuid.UUID | None = None,
) -> AutomationRun:
    job: Job = get_job(db, user_id, job_id)
    url = (url or job.application_url or "").strip()
    if not url:
        raise InvalidStateError("This job has no application link. Add one to the job first.")
    if urlsplit(url).scheme not in ("http", "https"):
        raise InvalidStateError("The application link must start with http:// or https://")

    resume = _resume(db, user_id, resume_id)
    app = apps.get_or_create_application(db, user_id, job.id, ApplicationMethod.WEBSITE,
                                         resume.id if resume else None)  # fmt: skip
    if app.submitted:
        raise InvalidStateError("This application is already marked as submitted.")

    run = AutomationRun(user_id=user_id, application_id=app.id, url=url, status=S.STARTED)
    db.add(run)

    if reason := manual_reason(url):
        run.status = S.MANUAL
        run.adapter = "manual"
        run.message = reason
        db.commit()
        db.refresh(run)
        return run
    db.commit()
    db.refresh(run)

    profile = get_or_create_profile(db, user_id)
    try:
        state = worker.start(url, profile_payload(profile), _resume_payload(resume))
    except worker.WorkerError as e:
        run.status = S.MANUAL if e.status_code == 422 else S.FAILED
        run.message = e.detail
        db.commit()
        if e.status_code == 409:
            raise ConflictError(e.detail) from e
        db.refresh(run)
        return run
    except worker.WorkerTimeoutError as e:
        run.status = S.FAILED
        run.message = ("The page took too long to open. It may still be open in the browser: "
                       "apply there yourself, or try again.")  # fmt: skip
        db.commit()
        db.refresh(run)
        raise worker.WorkerTimeoutError(run.message) from e
    except (worker.WorkerUnavailableError, worker.WorkerNotConfiguredError):
        run.status = S.FAILED
        run.message = "The browser helper is not running."
        db.commit()
        raise
    _apply_state(run, state)
    db.commit()
    db.refresh(run)
    return run


def refresh(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    """Re-read the page (e.g. after you changed something in the browser window)."""
    run = get_run(db, user_id, run_id)
    _expire(db, run)
    if run.status not in ACTIVE or not run.worker_session_id:
        return run
    try:
        state = worker.get(run.worker_session_id)
    except worker.WorkerError as e:
        if e.status_code in (404, 410):
            _session_gone(db, run, e.detail)
            return run
        raise
    _apply_state(run, state)
    db.commit()
    db.refresh(run)
    return run


def _session_gone(db: Session, run: AutomationRun, detail: str) -> None:
    run.status = S.CANCELLED
    run.message = detail
    run.worker_session_id = None
    db.commit()
    db.refresh(run)


def update_fields(
    db: Session, user_id: uuid.UUID, run_id: uuid.UUID, values: dict[str, str]
) -> AutomationRun:
    run = get_run(db, user_id, run_id)
    _expire(db, run)
    if run.status != S.AWAITING_APPROVAL or not run.worker_session_id:
        raise InvalidStateError("Fields can be changed only while the form waits for approval.")
    try:
        state = worker.update(run.worker_session_id, values)
    except worker.WorkerError as e:
        if e.status_code in (404, 410):
            _session_gone(db, run, e.detail)
        raise
    _apply_state(run, state)
    db.commit()
    db.refresh(run)
    return run


def write_answer(
    db: Session, user: User, llm: LLMProvider, run_id: uuid.UUID, field_id: str
) -> form_answer.WrittenAnswer:
    """An AI-written suggestion for one open question. Nothing is typed into the page:
    you edit it in the review screen and save it yourself."""
    run = get_run(db, user.id, run_id)
    _expire(db, run)
    if run.status != S.AWAITING_APPROVAL:
        raise InvalidStateError("Answers can be written only while the form waits for approval.")
    field = next((f for f in run.fields if f.get("id") == field_id), None)
    if field is None:
        raise NotFoundError("This field is not on the form.")
    if not form_answer.writable(field):
        raise InvalidStateError(
            "The app does not write this one: it asks for a fact or choice only you know."
        )
    app = _application(db, run)
    if app is None or app.job is None:
        raise InvalidStateError("This application is not linked to a job.")
    resume = db.get(Resume, app.resume_id) if app.resume_id else None
    _, facts = facts_for(db, user, app.job, resume, datetime.now(UTC).date())
    return form_answer.write_answer(
        llm, facts, str(field.get("label") or ""), form_answer.word_limit(field)
    )


def approve_and_submit(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    """Your approval. Presses submit once; a second click gets a 409, never a second submit."""
    run = get_run(db, user_id, run_id, lock=True)
    if run.status != S.AWAITING_APPROVAL or not run.worker_session_id:
        if run.status in (S.SUBMITTING, S.SUBMITTED, S.UNCONFIRMED):
            raise ConflictError("Submit was already pressed for this application.")
        raise InvalidStateError("Only a filled form waiting for your approval can be submitted.")
    if datetime.now(UTC) - run.updated_at > SESSION_TTL:
        _expire(db, run)
        raise InvalidStateError(run.message or "The browser session timed out.")
    missing = [f.get("label") for f in run.fields if f.get("required") and not f.get("filled")]
    if missing:
        raise InvalidStateError(
            "Fill the required fields first: " + ", ".join(str(m) for m in missing[:5])
        )

    app = _application(db, run)
    run.status = S.SUBMITTING
    run.submit_pressed_at = datetime.now(UTC)
    if app is not None:
        app.attempt_status = AttemptStatus.IN_PROGRESS
    db.commit()  # releases the lock; a parallel click now sees `submitting`

    try:
        result = worker.submit(run.worker_session_id)
    except (worker.WorkerTimeoutError, worker.WorkerUnavailableError) as e:
        run.status = S.UNCONFIRMED
        run.message = ("We could not tell whether the site received your application. Look at "
                       "the browser window (or your email), then tell the app.")  # fmt: skip
        run.error = e.detail
        db.commit()
        if app is not None:
            apps.record_attempt(db, app, AttemptStatus.NEEDS_CHECK, run.message)
        db.refresh(run)
        return run
    except worker.WorkerError as e:
        if e.status_code in (404, 410):  # session ended before the press: nothing was sent
            run.status = S.FAILED
            run.worker_session_id = None
            attempt = AttemptStatus.FAILED
        else:  # e.g. 409 "already pressed": unknown
            run.status = S.UNCONFIRMED
            attempt = AttemptStatus.NEEDS_CHECK
        run.message = e.detail
        db.commit()
        if app is not None:
            apps.record_attempt(db, app, attempt, e.detail)
        db.refresh(run)
        return run

    _apply_state(run, result)
    outcome = result.get("result")
    db.commit()
    if app is not None:
        if outcome == "submitted":
            apps.mark_submitted(db, app, confirmation=SubmissionConfirmation.SITE_SIGNAL,
                                evidence=run.evidence)  # fmt: skip
        elif outcome == "failed":
            apps.record_attempt(db, app, AttemptStatus.FAILED, run.error or run.message)
        else:
            apps.record_attempt(db, app, AttemptStatus.UNCONFIRMED, run.message)
    db.refresh(run)
    return run


def confirm_submitted(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    """You checked the site (or finished in the browser yourself) and it went through."""
    run = get_run(db, user_id, run_id, lock=True)
    _expire(db, run)
    if run.status == S.SUBMITTED:
        return run
    if run.status not in CONFIRMABLE and run.status != S.CANCELLED:
        raise InvalidStateError("This run cannot be confirmed in its current state.")
    app = _application(db, run)
    if app is None:
        raise InvalidStateError("This run is no longer linked to an application.")
    run.status = S.SUBMITTED
    run.message = "You confirmed the application was submitted."
    db.commit()
    apps.mark_submitted(db, app, confirmation=SubmissionConfirmation.USER_CONFIRMED,
                        evidence="confirmed by you")  # fmt: skip
    _close_quietly(run)
    run.worker_session_id = None
    db.commit()
    db.refresh(run)
    return run


def mark_not_submitted(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    """You checked and it did NOT go through. Recorded as failed (you can start again)."""
    run = get_run(db, user_id, run_id, lock=True)
    _expire(db, run)
    if run.status == S.SUBMITTED:
        raise InvalidStateError("This run was recorded as submitted.")
    app = _application(db, run)
    run.status = S.FAILED
    run.message = "You said the application was not submitted."
    _close_quietly(run)
    run.worker_session_id = None
    db.commit()
    if app is not None and not app.submitted:
        apps.record_attempt(db, app, AttemptStatus.FAILED, run.message)
    db.refresh(run)
    return run


def cancel(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> AutomationRun:
    run = get_run(db, user_id, run_id, lock=True)
    if run.status == S.SUBMITTING:
        raise InvalidStateError("Submit is in progress; wait for the result.")
    if run.status in FINAL:
        return run
    _close_quietly(run)
    run.worker_session_id = None
    if run.status in ACTIVE or run.status in (S.BLOCKED_CAPTCHA, S.BLOCKED_LOGIN, S.MANUAL):
        run.status = S.CANCELLED
        run.message = "Cancelled. Nothing was submitted by the app."
    db.commit()
    db.refresh(run)
    return run


def _close_quietly(run: AutomationRun) -> None:
    if not run.worker_session_id:
        return
    try:
        worker.close(run.worker_session_id)
    except Exception as e:  # noqa: BLE001 (the window may already be gone)
        logger.info("close session failed", extra={"error": type(e).__name__})
