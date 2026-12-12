import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import EmailStatus, FollowupStatus
from app.schemas.common import StrictInput


class CandidateOut(BaseModel):
    application_id: uuid.UUID
    app_public_id: str
    company: str
    title: str
    to_email: str
    original_email_id: uuid.UUID
    last_sent_at: datetime
    days_since: int
    followups_sent: int


class ScheduleIn(StrictInput):
    application_id: uuid.UUID
    interval_days: int = Field(7, ge=1, le=60)


class FollowupOut(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    app_public_id: str | None
    company: str | None
    title: str | None
    to_email: str | None
    original_email_id: uuid.UUID
    interval_days: int
    due_at: datetime
    due: bool
    status: FollowupStatus
    followup_email_id: uuid.UUID | None
    email_status: EmailStatus | None
    created_at: datetime
