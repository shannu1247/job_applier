"""All status vocabularies in one place, shared by models, schemas and the UI."""

from enum import StrEnum


class SkillCategory(StrEnum):
    LANGUAGE = "language"
    FRAMEWORK = "framework"
    TOOL = "tool"
    CONCEPT = "concept"
    OTHER = "other"


class ExperienceKind(StrEnum):
    INTERNSHIP = "internship"
    JOB = "job"


class DataSource(StrEnum):
    MANUAL = "manual"
    RESUME = "resume"


class JobType(StrEnum):
    INTERNSHIP = "internship"
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    UNKNOWN = "unknown"


class ApplicationMethod(StrEnum):
    COLD_EMAIL = "cold_email"
    WEBSITE = "website"


class PipelineStatus(StrEnum):
    """Agent-owned progress. Only moves forward after a confirmed action."""

    INTERESTED = "interested"
    READY_TO_APPLY = "ready_to_apply"
    EMAIL_SENT = "email_sent"
    APPLICATION_SUBMITTED = "application_submitted"


class AttemptStatus(StrEnum):
    """Result of the latest send/submit attempt, kept apart from success flags."""

    NONE = "none"
    IN_PROGRESS = "in_progress"
    FAILED = "failed"
    NEEDS_CHECK = "needs_check"  # outcome unknown (e.g. timeout); never auto-retried
    UNCONFIRMED = "unconfirmed"  # website gave no clear success signal


class SubmissionConfirmation(StrEnum):
    SITE_SIGNAL = "site_signal"
    USER_CONFIRMED = "user_confirmed"


class Outcome(StrEnum):
    """User-owned. The agent never sets these."""

    PENDING = "pending"
    RECRUITER_REPLIED = "recruiter_replied"
    ASSESSMENT_RECEIVED = "assessment_received"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    REJECTED = "rejected"
    SELECTED = "selected"
    NO_RESPONSE = "no_response"


class EventActor(StrEnum):
    AGENT = "agent"
    USER = "user"
    SYSTEM = "system"


class EmailKind(StrEnum):
    COLD = "cold"
    FOLLOWUP = "followup"


class EmailStyle(StrEnum):
    NATURAL = "natural"
    DIRECT = "direct"
    TECHNICAL = "technical"


class EmailStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    NEEDS_CHECK = "needs_check"


class FollowupStatus(StrEnum):
    SCHEDULED = "scheduled"
    DRAFTED = "drafted"
    SENT = "sent"
    CANCELLED = "cancelled"


class ParseStatus(StrEnum):
    PENDING = "pending"
    PARSED = "parsed"
    FAILED = "failed"


class AutomationStatus(StrEnum):
    STARTED = "started"
    FILLING = "filling"
    AWAITING_APPROVAL = "awaiting_approval"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    UNCONFIRMED = "unconfirmed"
    BLOCKED_CAPTCHA = "blocked_captcha"
    BLOCKED_LOGIN = "blocked_login"
    FAILED = "failed"
    MANUAL = "manual"
    CANCELLED = "cancelled"


class SyncDirection(StrEnum):
    EXPORT = "export"
    IMPORT = "import"


class SyncStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    PREVIEW = "preview"  # import parsed, waiting for the user to apply
