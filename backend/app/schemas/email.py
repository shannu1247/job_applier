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
    created_at: datetime
    updated_at: datetime
