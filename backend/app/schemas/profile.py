import uuid
from datetime import date

from pydantic import EmailStr, Field, HttpUrl, field_validator, model_validator

from app.models.enums import DataSource, ExperienceKind, SkillCategory
from app.schemas.common import ORMModel, StrictInput

Url = HttpUrl


def _url_or_none(v: object) -> object:
    return None if v == "" else v


class ProfileUpdate(StrictInput):
    """Full replace of the scalar profile fields (PUT)."""

    full_name: str | None = Field(None, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=40, pattern=r"^[0-9+()\-\s.]*$")
    location: str | None = Field(None, max_length=200)
    college: str | None = Field(None, max_length=300)
    degree: str | None = Field(None, max_length=200)
    specialization: str | None = Field(None, max_length=200)
    graduation_year: int | None = Field(None, ge=1950, le=2100)
    github_url: Url | None = None
    linkedin_url: Url | None = None
    portfolio_url: Url | None = None
    summary: str | None = Field(None, max_length=3000)

    _blank_urls = field_validator("github_url", "linkedin_url", "portfolio_url", mode="before")(
        _url_or_none
    )


class SkillIn(StrictInput):
    name: str = Field(min_length=1, max_length=100)
    category: SkillCategory = SkillCategory.OTHER
    proficiency: str | None = Field(None, max_length=40)


class SkillOut(ORMModel):
    id: uuid.UUID
    name: str
    canonical_name: str
    category: SkillCategory
    proficiency: str | None
    source: DataSource


class ProjectIn(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    tech_stack: list[str] = Field(default_factory=list, max_length=50)
    url: Url | None = None
    highlights: list[str] = Field(default_factory=list, max_length=20)

    _blank_url = field_validator("url", mode="before")(_url_or_none)


class ProjectOut(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None
    tech_stack: list[str]
    url: str | None
    highlights: list[str]
    source: DataSource


class ExperienceIn(StrictInput):
    kind: ExperienceKind
    company: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=200)
    location: str | None = Field(None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = Field(None, max_length=5000)
    tech_stack: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _dates_in_order(self) -> "ExperienceIn":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        return self


class ExperienceOut(ORMModel):
    id: uuid.UUID
    kind: ExperienceKind
    company: str
    role: str
    location: str | None
    start_date: date | None
    end_date: date | None
    description: str | None
    tech_stack: list[str]
    source: DataSource


class EducationIn(StrictInput):
    institution: str = Field(min_length=1, max_length=300)
    degree: str | None = Field(None, max_length=200)
    field: str | None = Field(None, max_length=200)
    start_year: int | None = Field(None, ge=1950, le=2100)
    end_year: int | None = Field(None, ge=1950, le=2100)
    grade: str | None = Field(None, max_length=50)

    @model_validator(mode="after")
    def _years_in_order(self) -> "EducationIn":
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValueError("end_year is before start_year")
        return self


class EducationOut(ORMModel):
    id: uuid.UUID
    institution: str
    degree: str | None
    field: str | None
    start_year: int | None
    end_year: int | None
    grade: str | None
    source: DataSource


class AchievementIn(StrictInput):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(None, max_length=3000)
    achieved_on: date | None = None


class AchievementOut(ORMModel):
    id: uuid.UUID
    title: str
    description: str | None
    achieved_on: date | None
    source: DataSource


class ProfileOut(ORMModel):
    id: uuid.UUID
    full_name: str | None
    email: str | None
    phone: str | None
    location: str | None
    college: str | None
    degree: str | None
    specialization: str | None
    graduation_year: int | None
    github_url: str | None
    linkedin_url: str | None
    portfolio_url: str | None
    summary: str | None
    skills: list[SkillOut]
    projects: list[ProjectOut]
    experiences: list[ExperienceOut]
    educations: list[EducationOut]
    achievements: list[AchievementOut]
