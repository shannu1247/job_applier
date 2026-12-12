from datetime import date

from pydantic import BaseModel


class Summary(BaseModel):
    tracked: int
    applied: int
    applied_last_7_days: int
    cold_emails_sent: int
    websites_submitted: int
    responded: int
    response_rate: int | None
    interviews: int
    interview_rate: int | None
    selected: int
    rejected: int
    awaiting: int
    followups_due: int
    needs_check: int


class WeekPoint(BaseModel):
    week_start: date
    cold_email: int
    website: int
    responded: int


class StatusCount(BaseModel):
    status: str
    count: int


class MethodStats(BaseModel):
    method: str
    applied: int
    responded: int
    response_rate: int | None
