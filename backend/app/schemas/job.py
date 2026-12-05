import uuid
from datetime import datetime

from pydantic import EmailStr, Field, HttpUrl, field_validator

from app.models.enums import JobType
from app.schemas.common import ORMModel, StrictInput


class JobIn(StrictInput):
    company_name: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    job_type: JobType = JobType.UNKNOWN
    location: str | None = Field(None, max_length=200)
    source_platform: str | None = Field(None, max_length=50)
    application_url: HttpUrl | None = None
    recruiter_name: str | None = Field(None, max_length=200)
    recruiter_email: EmailStr | None = None
    description: str | None = Field(None, max_length=50_000)

    @field_validator("application_url", "recruiter_email", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        return None if v == "" else v


class JobPatch(StrictInput):
    company_name: str | None = Field(None, min_length=1, max_length=200)
    title: str | None = Field(None, min_length=1, max_length=200)
    job_type: JobType | None = None
    location: str | None = Field(None, max_length=200)
    source_platform: str | None = Field(None, max_length=50)
    application_url: HttpUrl | None = None
    recruiter_name: str | None = Field(None, max_length=200)
    recruiter_email: EmailStr | None = None


class JobOut(ORMModel):
    id: uuid.UUID
    company_name: str
    title: str
    job_type: JobType
    location: str | None
    source_platform: str | None
    application_url: str | None
    recruiter_name: str | None
    recruiter_email: str | None
    created_at: datetime
    latest_description: str | None = None
