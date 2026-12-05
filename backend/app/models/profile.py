"""Candidate profile: the single source of truth for every fact the AI may use."""

import uuid
from datetime import date

from sqlalchemy import ARRAY, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk, str_enum
from app.models.enums import DataSource, ExperienceKind, SkillCategory


class CandidateProfile(UUIDPk, Timestamps, Base):
    __tablename__ = "candidate_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    full_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str | None] = mapped_column(String(200))
    college: Mapped[str | None] = mapped_column(String(300))
    degree: Mapped[str | None] = mapped_column(String(200))
    specialization: Mapped[str | None] = mapped_column(String(200))
    graduation_year: Mapped[int | None] = mapped_column(Integer)
    github_url: Mapped[str | None] = mapped_column(String(500))
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    portfolio_url: Mapped[str | None] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)

    skills: Mapped[list["Skill"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="Skill.name"
    )
    projects: Mapped[list["Project"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="Project.created_at"
    )
    experiences: Mapped[list["Experience"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="Experience.start_date"
    )
    educations: Mapped[list["Education"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="Education.end_year"
    )
    achievements: Mapped[list["Achievement"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="Achievement.created_at"
    )


class _ProfileChild(UUIDPk, Timestamps):
    profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidate_profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    source: Mapped[DataSource] = mapped_column(
        str_enum(DataSource, "data_source"), default=DataSource.MANUAL, nullable=False
    )


class Skill(_ProfileChild, Base):
    __tablename__ = "skills"
    __table_args__ = (UniqueConstraint("profile_id", "canonical_name"),)

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    canonical_name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[SkillCategory] = mapped_column(
        str_enum(SkillCategory, "skill_category"), default=SkillCategory.OTHER, nullable=False
    )
    proficiency: Mapped[str | None] = mapped_column(String(40))

    profile: Mapped[CandidateProfile] = relationship(back_populates="skills")


class Project(_ProfileChild, Base):
    __tablename__ = "projects"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    tech_stack: Mapped[list[str]] = mapped_column(ARRAY(String(100)), default=list, nullable=False)
    url: Mapped[str | None] = mapped_column(String(500))
    highlights: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)

    profile: Mapped[CandidateProfile] = relationship(back_populates="projects")


class Experience(_ProfileChild, Base):
    __tablename__ = "experiences"

    kind: Mapped[ExperienceKind] = mapped_column(
        str_enum(ExperienceKind, "experience_kind"), nullable=False
    )
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str | None] = mapped_column(String(200))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)  # NULL = current
    description: Mapped[str | None] = mapped_column(Text)
    tech_stack: Mapped[list[str]] = mapped_column(ARRAY(String(100)), default=list, nullable=False)

    profile: Mapped[CandidateProfile] = relationship(back_populates="experiences")


class Education(_ProfileChild, Base):
    __tablename__ = "educations"

    institution: Mapped[str] = mapped_column(String(300), nullable=False)
    degree: Mapped[str | None] = mapped_column(String(200))
    field: Mapped[str | None] = mapped_column(String(200))
    start_year: Mapped[int | None] = mapped_column(Integer)
    end_year: Mapped[int | None] = mapped_column(Integer)
    grade: Mapped[str | None] = mapped_column(String(50))

    profile: Mapped[CandidateProfile] = relationship(back_populates="educations")


class Achievement(_ProfileChild, Base):
    __tablename__ = "achievements"

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    achieved_on: Mapped[date | None] = mapped_column(Date)

    profile: Mapped[CandidateProfile] = relationship(back_populates="achievements")
