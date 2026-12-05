import uuid
from typing import Any

from sqlalchemy import ARRAY, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Owned, Timestamps, UUIDPk, str_enum
from app.models.enums import JobType


class Job(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "jobs"
    # Same company + role + URL/location = same opportunity. Different roles stay separate.
    __table_args__ = (UniqueConstraint("user_id", "fingerprint"),)

    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    company_norm: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    title_norm: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    job_type: Mapped[JobType] = mapped_column(
        str_enum(JobType, "job_type"), default=JobType.UNKNOWN, nullable=False
    )
    location: Mapped[str | None] = mapped_column(String(200))
    source_platform: Mapped[str | None] = mapped_column(String(50))
    application_url: Mapped[str | None] = mapped_column(String(2000))
    url_norm: Mapped[str | None] = mapped_column(String(2000))
    recruiter_name: Mapped[str | None] = mapped_column(String(200))
    recruiter_email: Mapped[str | None] = mapped_column(String(320))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    descriptions: Mapped[list["JobDescription"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", order_by="JobDescription.created_at"
    )


class JobDescription(UUIDPk, Timestamps, Base):
    __tablename__ = "job_descriptions"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    extracted: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    required_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), default=list, nullable=False
    )
    preferred_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), default=list, nullable=False
    )
    min_years: Mapped[float | None] = mapped_column()
    education_req: Mapped[str | None] = mapped_column(String(300))
    extractor_model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))

    job: Mapped[Job] = relationship(back_populates="descriptions")


class JobMatch(UUIDPk, Timestamps, Base):
    __tablename__ = "job_matches"
    __table_args__ = (UniqueConstraint("job_id", "resume_id", "scorer_version"),)

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    matched_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), default=list, nullable=False
    )
    missing_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), default=list, nullable=False
    )
    suggestions: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    scorer_version: Mapped[str] = mapped_column(String(20), nullable=False)
