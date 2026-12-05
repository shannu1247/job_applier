"""Import every model so Base.metadata knows all tables (Alembic needs this)."""

from app.models.application import Application, ApplicationEvent, ApplicationOutcome
from app.models.automation import AutomationRun
from app.models.base import Base
from app.models.email import Email, EmailAttachment, Followup
from app.models.excel import ExcelImportChange, ExcelSyncRun
from app.models.job import Job, JobDescription, JobMatch
from app.models.profile import (
    Achievement,
    CandidateProfile,
    Education,
    Experience,
    Project,
    Skill,
)
from app.models.resume import Resume
from app.models.user import OAuthConnection, User

__all__ = [
    "Achievement",
    "Application",
    "ApplicationEvent",
    "ApplicationOutcome",
    "AutomationRun",
    "Base",
    "CandidateProfile",
    "Education",
    "Email",
    "EmailAttachment",
    "ExcelImportChange",
    "ExcelSyncRun",
    "Experience",
    "Followup",
    "Job",
    "JobDescription",
    "JobMatch",
    "OAuthConnection",
    "Project",
    "Resume",
    "Skill",
    "User",
]
