import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from app.models.enums import (
    ApplicationMethod,
    AttemptStatus,
    EventActor,
    Outcome,
    PipelineStatus,
    SubmissionConfirmation,
)
from app.schemas.common import ORMModel, StrictInput
from app.schemas.job import JobOut


class DisplayStatus(StrEnum):
    """One status for the dashboard: the user's outcome wins over agent progress."""

    INTERESTED = "interested"
    READY_TO_APPLY = "ready_to_apply"
    EMAIL_SENT = "email_sent"
    APPLICATION_SUBMITTED = "application_submitted"
    RECRUITER_REPLIED = "recruiter_replied"
    ASSESSMENT_RECEIVED = "assessment_received"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    REJECTED = "rejected"
    SELECTED = "selected"
    NO_RESPONSE = "no_response"


class ApplicationCreate(StrictInput):
    job_id: uuid.UUID
    method: ApplicationMethod
    resume_id: uuid.UUID | None = None


class StageUpdate(StrictInput):
    """The only pipeline moves a user may make by hand; sent/submitted need proof."""

    stage: Literal[PipelineStatus.INTERESTED, PipelineStatus.READY_TO_APPLY]


class OutcomeUpdate(StrictInput):
    """PATCH semantics: only fields present in the body change."""

    outcome: Outcome | None = None
    recruiter_response: str | None = Field(None, max_length=5000)
    interview_date: date | None = None
    assessment_details: str | None = Field(None, max_length=5000)
    notes: str | None = Field(None, max_length=10_000)
    followup_info: str | None = Field(None, max_length=5000)


class OutcomeOut(ORMModel):
    outcome: Outcome
    recruiter_response: str | None
    interview_date: date | None
    assessment_details: str | None
    notes: str | None
    followup_info: str | None
    updated_by_user_at: datetime | None


class ApplicationOut(ORMModel):
    id: uuid.UUID
    public_id: str
    method: ApplicationMethod
    pipeline_status: PipelineStatus
    attempt_status: AttemptStatus
    attempt_error: str | None
    display_status: DisplayStatus
    email_sent: bool
    email_sent_at: datetime | None
    submitted: bool
    submitted_at: datetime | None
    submission_confirmation: SubmissionConfirmation | None
    date_applied: date | None
    resume_id: uuid.UUID | None
    resume_filename: str | None
    short_description: str | None
    match_score: int | None
    created_at: datetime
    updated_at: datetime
    job: JobOut
    outcome: OutcomeOut


class EventOut(ORMModel):
    id: uuid.UUID
    type: str
    actor: EventActor
    payload: dict[str, Any]
    created_at: datetime
