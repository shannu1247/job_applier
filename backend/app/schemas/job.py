import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator, model_validator

from app.models.enums import JobType
from app.schemas.common import ORMModel, StrictInput

WorkMode = Literal["onsite", "remote", "hybrid", "unknown"]


class JDExtraction(BaseModel):
    """What the LLM must return (strict schema). Kept flat and simple on purpose;
    limits and fact checks are applied afterwards in code (agents/jd_analyzer.py)."""

    company_name: str | None
    title: str | None
    job_type: JobType
    work_mode: WorkMode
    location: str | None
    required_skills: list[str]
    preferred_skills: list[str]
    min_years: float | None
    education_req: str | None
    responsibilities: list[str]
    recruiter_name: str | None
    recruiter_email: str | None
    application_url: str | None
    salary: str | None
    summary: str | None


class JobAnalysis(BaseModel):
    """Checked analysis of a job post. Shown for review, then saved with the job."""

    company_name: str | None = Field(None, max_length=200)
    title: str | None = Field(None, max_length=200)
    job_type: JobType = JobType.UNKNOWN
    work_mode: WorkMode = "unknown"
    location: str | None = Field(None, max_length=200)
    required_skills: list[str] = Field(default_factory=list, max_length=60)
    preferred_skills: list[str] = Field(default_factory=list, max_length=60)
    min_years: float | None = Field(None, ge=0, le=50)
    education_req: str | None = Field(None, max_length=300)
    responsibilities: list[str] = Field(default_factory=list, max_length=12)
    recruiter_name: str | None = Field(None, max_length=200)
    recruiter_email: str | None = Field(None, max_length=320)
    application_url: str | None = Field(None, max_length=2000)
    salary: str | None = Field(None, max_length=200)
    summary: str | None = Field(None, max_length=1000)
    warnings: list[str] = Field(default_factory=list, max_length=20)
    model: str | None = Field(None, max_length=100)
    prompt_version: str | None = Field(None, max_length=50)

    @field_validator("required_skills", "preferred_skills", "responsibilities", "warnings")
    @classmethod
    def _item_length(cls, v: list[str]) -> list[str]:
        if any(len(s) > 300 for s in v):
            raise ValueError("an item is too long")
        return v


class AnalyzeIn(StrictInput):
    text: str | None = Field(None, max_length=50_000)
    url: HttpUrl | None = None

    @field_validator("text", "url", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @model_validator(mode="after")
    def _need_something(self) -> "AnalyzeIn":
        if not self.text and not self.url:
            raise ValueError("Paste the job text or give a link")
        if self.text and len(self.text) < 50:
            raise ValueError("The job text is too short to analyze (at least 50 characters)")
        return self


class DuplicateInfo(BaseModel):
    job_id: uuid.UUID
    company_name: str
    title: str
    created_at: datetime


class AnalyzeOut(BaseModel):
    analysis: JobAnalysis
    # The text that was analyzed (fetched from the link when no text was pasted).
    description: str
    duplicate: DuplicateInfo | None = None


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
    # The reviewed result of POST /jobs/analyze, stored with the description.
    analysis: JobAnalysis | None = None

    @model_validator(mode="after")
    def _analysis_needs_text(self) -> "JobIn":
        if self.analysis is not None and not self.description:
            raise ValueError("An analysis can only be saved together with the job description")
        return self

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
    analysis: JobAnalysis | None = None
    match_score: int | None = None  # best stored match score (Phase 6)
