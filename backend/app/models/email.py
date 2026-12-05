import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Owned, Timestamps, UUIDPk, str_enum
from app.models.enums import EmailKind, EmailStatus, EmailStyle, FollowupStatus


class Email(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "emails"
    __table_args__ = (
        # Never two cold emails to the same recipient for the same job once sending starts.
        Index(
            "uq_emails_one_cold_send_per_job_recipient",
            "user_id",
            "job_id",
            func.lower(text("to_email")),
            unique=True,
            postgresql_where=text("kind = 'cold' AND status IN ('sending', 'sent')"),
        ),
    )

    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), index=True, nullable=False)
    parent_email_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("emails.id", ondelete="SET NULL")
    )
    kind: Mapped[EmailKind] = mapped_column(str_enum(EmailKind, "email_kind"), nullable=False)
    style: Mapped[EmailStyle | None] = mapped_column(str_enum(EmailStyle, "email_style"))
    status: Mapped[EmailStatus] = mapped_column(
        str_enum(EmailStatus, "email_status"), default=EmailStatus.DRAFT, nullable=False
    )
    to_email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    gmail_message_id: Mapped[str | None] = mapped_column(String(100))
    gmail_thread_id: Mapped[str | None] = mapped_column(String(100))
    rfc_message_id: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


class EmailAttachment(UUIDPk, Timestamps, Base):
    __tablename__ = "email_attachments"

    email_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emails.id", ondelete="CASCADE"), index=True, nullable=False
    )
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL")
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)


class Followup(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "followups"

    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), index=True, nullable=False
    )
    original_email_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("emails.id", ondelete="CASCADE"), nullable=False
    )
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    status: Mapped[FollowupStatus] = mapped_column(
        str_enum(FollowupStatus, "followup_status"),
        default=FollowupStatus.SCHEDULED,
        nullable=False,
    )
    followup_email_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("emails.id", ondelete="SET NULL")
    )
