import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, HttpUrl

from app.agents.form_answer import writable
from app.models.enums import AutomationStatus
from app.schemas.common import StrictInput


class StartRunIn(StrictInput):
    job_id: uuid.UUID
    url: HttpUrl | None = None  # defaults to the job's application link
    resume_id: uuid.UUID | None = None


class FieldsIn(StrictInput):
    values: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=5000)]] = (
        Field(max_length=200)
    )


class FormField(BaseModel):
    id: str
    type: str
    label: str
    required: bool = False
    options: list[str] = []
    value: str = ""
    profile_key: str | None = None
    source: str = "needs_you"
    note: str = ""
    filled: bool = False
    ai_writable: bool = False  # the review screen offers "Write with AI"


class AnswerIn(StrictInput):
    field_id: str = Field(max_length=40)


class AnswerCheck(BaseModel):
    key: str
    ok: bool
    message: str


class AnswerOut(BaseModel):
    field_id: str
    answer: str | None
    note: str
    checks: list[AnswerCheck]


class RunOut(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID | None
    app_public_id: str | None
    job_id: uuid.UUID | None
    company: str | None
    title: str | None
    url: str
    adapter: str | None
    status: AutomationStatus
    message: str | None
    error: str | None
    evidence: str | None
    page_title: str | None
    fields: list[FormField]
    has_screenshot: bool
    screenshot_count: int
    submitted: bool
    submit_pressed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class HelperStatus(BaseModel):
    configured: bool
    reachable: bool
    headless: bool | None
    detail: str | None


def run_out(run: Any, app: Any | None) -> RunOut:
    job = app.job if app is not None else None
    return RunOut(
        id=run.id,
        application_id=run.application_id,
        app_public_id=app.public_id if app is not None else None,
        job_id=job.id if job is not None else None,
        company=job.company_name if job is not None else None,
        title=job.title if job is not None else None,
        url=run.url,
        adapter=run.adapter,
        status=run.status,
        message=run.message,
        error=run.error,
        evidence=run.evidence,
        page_title=run.page_title,
        fields=[
            FormField.model_validate({**f, "ai_writable": writable(f)}) for f in run.fields or []
        ],
        has_screenshot=bool(run.screenshots),
        screenshot_count=len(run.screenshots or []),
        submitted=bool(app.submitted) if app is not None else False,
        submit_pressed_at=run.submit_pressed_at,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )
