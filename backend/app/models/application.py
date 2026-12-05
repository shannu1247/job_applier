"""Applications.

Agent-owned facts live in `applications`. User-owned outcome fields live in
`application_outcomes`, a separate table, so nothing that syncs or records agent
actions can overwrite them by accident.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.status import display_status
from app.models.base import Base, Owned, Timestamps, UUIDPk, str_enum
from app.models.enums import (
    ApplicationMethod,
    AttemptStatus,
    EventActor,
    Outcome,
    PipelineStatus,
    SubmissionConfirmation,
)
from app.models.job import Job

application_public_seq = Sequence("application_public_seq", start=1, metadata=Base.metadata)


class Application(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "applications"
    # One record per job per method: a cold email and a website application to the
    # same job are two records; the same job twice by the same method is a duplicate.
    __table_args__ = (UniqueConstraint("user_id", "job_id", "method"),)

    # Stable human-readable id used in Excel (never row numbers).
    public_id: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
        server_default=text("'APP-' || lpad(nextval('application_public_seq')::text, 6, '0')"),
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), index=True, nullable=False)
    method: Mapped[ApplicationMethod] = mapped_column(
        str_enum(ApplicationMethod, "application_method"), nullable=False
    )
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL")
    )
    resume_filename: Mapped[str | None] = mapped_column(String(255))  # kept if resume deleted

    pipeline_status: Mapped[PipelineStatus] = mapped_column(
        str_enum(PipelineStatus, "pipeline_status"),
        default=PipelineStatus.INTERESTED,
        index=True,
        nullable=False,
    )
    attempt_status: Mapped[AttemptStatus] = mapped_column(
        str_enum(AttemptStatus, "attempt_status"), default=AttemptStatus.NONE, nullable=False
    )
    attempt_error: Mapped[str | None] = mapped_column(Text)

    email_sent: Mapped[bool] = mapped_column(default=False, nullable=False)
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted: Mapped[bool] = mapped_column(default=False, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submission_confirmation: Mapped[SubmissionConfirmation | None] = mapped_column(
        str_enum(SubmissionConfirmation, "submission_confirmation")
    )
    date_applied: Mapped[date | None] = mapped_column(Date, index=True)

    short_description: Mapped[str | None] = mapped_column(String(500))
    match_score: Mapped[int | None] = mapped_column(Integer)

    job: Mapped[Job] = relationship(lazy="joined")
    outcome: Mapped["ApplicationOutcome"] = relationship(
        back_populates="application", cascade="all, delete-orphan", uselist=False, lazy="joined"
    )
    events: Mapped[list["ApplicationEvent"]] = relationship(
        cascade="all, delete-orphan", order_by="ApplicationEvent.created_at"
    )

    @property
    def display_status(self) -> str:
        return display_status(self.pipeline_status, self.outcome.outcome if self.outcome else None)


class ApplicationOutcome(UUIDPk, Timestamps, Base):
    """User-owned fields only. Written by the outcome API and the Excel import, nothing else."""

    __tablename__ = "application_outcomes"

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    outcome: Mapped[Outcome] = mapped_column(
        str_enum(Outcome, "outcome"), default=Outcome.PENDING, index=True, nullable=False
    )
    recruiter_response: Mapped[str | None] = mapped_column(Text)
    interview_date: Mapped[date | None] = mapped_column(Date)
    assessment_details: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    followup_info: Mapped[str | None] = mapped_column(Text)
    updated_by_user_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[Application] = relationship(back_populates="outcome")


class ApplicationEvent(UUIDPk, Base):
    """Append-only history of everything that happened to an application."""

    __tablename__ = "application_events"

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True, nullable=False
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor: Mapped[EventActor] = mapped_column(str_enum(EventActor, "event_actor"), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )
