import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.domain.email_rules import Check
from app.models.enums import EmailKind, EmailStatus, EmailStyle
from app.schemas.common import StrictInput


class DraftIn(StrictInput):
    job_id: uuid.UUID
    to_email: EmailStr
    style: EmailStyle = EmailStyle.NATURAL
    # Resume to attach; its content is what the email may talk about. None = default resume.
    resume_id: uuid.UUID | None = None


class DraftPatch(StrictInput):
    to_email: EmailStr | None = None
    subject: str | None = Field(None, min_length=1, max_length=300)
    message: str | None = Field(None, min_length=1, max_length=5000)
    signature: str | None = Field(None, max_length=1000)


class RegenerateIn(StrictInput):
    style: EmailStyle | None = None


class AttachedResume(BaseModel):
    id: uuid.UUID | None
    label: str | None
    filename: str


class EmailOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    company_name: str
    job_title: str
    kind: EmailKind
    style: EmailStyle | None
    status: EmailStatus
    to_email: str
    subject: str
    message: str  # greeting + body + sign-off (the part that is word-counted)
    signature: str
    word_count: int
    checks: list[Check]
    facts: list[str]  # what the writer was allowed to say about you
    resume: AttachedResume | None
    rounds: int
    model: str | None
    edited: bool
    # Sending (Phase 8)
    error: str | None = None
    application_id: uuid.UUID | None = None
    sent_from: str | None = None  # the Gmail account it went out from
    approved_at: datetime | None = None
    sent_at: datetime | None = None
    confirmed_by_user: bool = False  # sent status from your check after an unclear send
    created_at: datetime
    updated_at: datetime


class ResolveIn(StrictInput):
    was_sent: bool  # is the email in your Gmail Sent folder?


class GoogleStatus(BaseModel):
    configured: bool  # client id + secret present in .env
    connected: bool
    account_email: str | None
    can_send: bool
    connected_at: datetime | None
    redirect_uri: str


class ConnectOut(BaseModel):
    url: str


class DisconnectOut(BaseModel):
    revoked_at_google: bool
