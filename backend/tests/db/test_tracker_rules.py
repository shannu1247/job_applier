"""The spec's §13 rules for recording applications, tested at the service layer."""

import uuid

import pytest
from sqlalchemy import func, select

from app.core.errors import InvalidStateError
from app.models import Application, Job
from app.models.enums import (
    ApplicationMethod,
    AttemptStatus,
    Outcome,
    PipelineStatus,
    SubmissionConfirmation,
)
from app.schemas.application import OutcomeUpdate
from app.services import applications as svc


@pytest.fixture
def job(db, user) -> Job:
    j = Job(user_id=user.id, company_name="Acme", company_norm="acme", title="SWE Intern",
            title_norm="software engineer intern", fingerprint=uuid.uuid4().hex)  # fmt: skip
    db.add(j)
    db.commit()
    return j


def _count(db) -> int:
    return db.scalar(select(func.count()).select_from(Application))


def test_1_sending_a_cold_email_creates_exactly_one_record(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    svc.mark_email_sent(db, app, gmail_message_id="gm-1")
    # Retries / repeated confirmations must not add records or change the send time.
    again = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    first_sent_at = again.email_sent_at
    svc.mark_email_sent(db, again, gmail_message_id="gm-1")
    assert again.id == app.id
    assert again.email_sent_at == first_sent_at
    assert _count(db) == 1
    assert app.email_sent and app.pipeline_status == PipelineStatus.EMAIL_SENT
    assert app.date_applied is not None


def test_2_submitting_a_website_application_creates_exactly_one_record(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.WEBSITE)
    svc.mark_submitted(db, app, confirmation=SubmissionConfirmation.SITE_SIGNAL)
    svc.mark_submitted(db, app, confirmation=SubmissionConfirmation.SITE_SIGNAL)
    assert _count(db) == 1
    assert app.submitted and app.pipeline_status == PipelineStatus.APPLICATION_SUBMITTED
    assert app.submission_confirmation == SubmissionConfirmation.SITE_SIGNAL


def test_3_failed_email_is_not_marked_sent(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    svc.record_attempt(db, app, AttemptStatus.FAILED, "Gmail 500")
    assert app.email_sent is False
    assert app.pipeline_status == PipelineStatus.INTERESTED
    assert app.attempt_status == AttemptStatus.FAILED
    with pytest.raises(InvalidStateError):
        svc.mark_email_sent(db, app, gmail_message_id="")  # no proof, no "sent"
    with pytest.raises(ValueError):
        svc.record_attempt(db, app, AttemptStatus.NONE)


def test_4_failed_or_unclear_submission_is_not_marked_submitted(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.WEBSITE)
    for status in (AttemptStatus.FAILED, AttemptStatus.UNCONFIRMED, AttemptStatus.NEEDS_CHECK):
        svc.record_attempt(db, app, status, "no confirmation page")
        assert app.submitted is False and app.submitted_at is None
    assert app.pipeline_status == PipelineStatus.INTERESTED


def test_success_after_failure_clears_attempt_error(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    svc.record_attempt(db, app, AttemptStatus.FAILED, "timeout")
    svc.mark_email_sent(db, app, gmail_message_id="gm-2")
    assert app.attempt_status == AttemptStatus.NONE and app.attempt_error is None


def test_methods_cannot_be_mixed_up(db, user, job):
    email_app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    web_app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.WEBSITE)
    with pytest.raises(InvalidStateError):
        svc.mark_submitted(db, email_app, confirmation=SubmissionConfirmation.USER_CONFIRMED)
    with pytest.raises(InvalidStateError):
        svc.mark_email_sent(db, web_app, gmail_message_id="gm-3")
    assert _count(db) == 2  # same company + job via two methods = two records


def test_6_7_agent_actions_never_touch_user_outcome(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    svc.update_outcome(db, user.id, app.id, OutcomeUpdate(
        outcome=Outcome.REJECTED, recruiter_response="Not hiring interns now", notes="Try in May",
    ))  # fmt: skip
    svc.record_attempt(db, app, AttemptStatus.FAILED, "x")
    svc.mark_email_sent(db, app, gmail_message_id="gm-4")
    db.expire_all()
    app = svc.get_application(db, user.id, app.id)
    assert app.outcome.outcome == Outcome.REJECTED
    assert app.outcome.recruiter_response == "Not hiring interns now"
    assert app.outcome.notes == "Try in May"
    assert app.display_status == "rejected"


def test_pipeline_never_moves_backwards(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.WEBSITE)
    svc.mark_submitted(db, app, confirmation=SubmissionConfirmation.USER_CONFIRMED)
    with pytest.raises(InvalidStateError):
        svc.set_stage(db, user.id, app.id, PipelineStatus.READY_TO_APPLY)
    assert app.pipeline_status == PipelineStatus.APPLICATION_SUBMITTED


def test_events_are_recorded_in_order(db, user, job):
    app = svc.get_or_create_application(db, user.id, job.id, ApplicationMethod.COLD_EMAIL)
    svc.record_attempt(db, app, AttemptStatus.FAILED, "x")
    svc.mark_email_sent(db, app, gmail_message_id="gm-5")
    types = [e.type for e in svc.list_events(db, user.id, app.id)]
    assert types == ["created", "attempt_failed", "email_sent"]
