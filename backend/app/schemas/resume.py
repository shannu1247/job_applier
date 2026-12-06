import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ParseStatus
from app.schemas.common import ORMModel, StrictInput
from app.schemas.profile import (
    AchievementIn,
    EducationIn,
    ExperienceIn,
    ProfileUpdate,
    ProjectIn,
    SkillIn,
)


class ResumeOut(ORMModel):
    id: uuid.UUID
    label: str
    original_filename: str
    size_bytes: int
    is_default: bool
    parse_status: ParseStatus
    parse_error: str | None = None
    created_at: datetime

    @classmethod
    def from_model(cls, r: Any) -> "ResumeOut":
        out = cls.model_validate(r)
        out.parse_error = (r.parsed_json or {}).get("error")
        return out


# The draft read from a PDF. Fields are loose on purpose: the parser may find
# half an entry, and you fix it in the review screen before anything is saved.


class DraftPersonal(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    github_url: str | None = None
    linkedin_url: str | None = None
    portfolio_url: str | None = None
    summary: str | None = None


class DraftSkill(BaseModel):
    name: str
    category: str = "other"
    proficiency: str | None = None


class DraftProject(BaseModel):
    title: str = ""
    description: str | None = None
    tech_stack: list[str] = []
    url: str | None = None
    highlights: list[str] = []


class DraftExperience(BaseModel):
    kind: str = "internship"
    company: str = ""
    role: str = ""
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    description: str | None = None
    tech_stack: list[str] = []


class DraftEducation(BaseModel):
    institution: str = ""
    degree: str | None = None
    field: str | None = None
    start_year: int | None = None
    end_year: int | None = None
    grade: str | None = None


class DraftAchievement(BaseModel):
    title: str = ""
    description: str | None = None
    achieved_on: date | None = None


class ResumeExtraction(BaseModel):
    parser_version: str
    personal: DraftPersonal = DraftPersonal()
    skills: list[DraftSkill] = []
    projects: list[DraftProject] = []
    experiences: list[DraftExperience] = []
    educations: list[DraftEducation] = []
    achievements: list[DraftAchievement] = []
    sections_found: list[str] = []
    warnings: list[str] = []


class ResumeDetail(ResumeOut):
    extraction: ResumeExtraction | None = None

    @classmethod
    def from_model(cls, r: Any) -> "ResumeDetail":
        out = cls.model_validate(r)
        data = r.parsed_json or {}
        out.parse_error = data.get("error")
        if data.get("extraction"):
            out.extraction = ResumeExtraction.model_validate(data["extraction"])
        return out


class ResumeUpdate(StrictInput):
    label: str = Field(min_length=1, max_length=200)


class PersonalPatch(ProfileUpdate):
    """Only the fields you ticked are sent; the rest of your profile is untouched."""


class ApplyToProfile(StrictInput):
    personal: PersonalPatch = PersonalPatch()
    skills: list[SkillIn] = Field(default_factory=list, max_length=200)
    projects: list[ProjectIn] = Field(default_factory=list, max_length=50)
    experiences: list[ExperienceIn] = Field(default_factory=list, max_length=50)
    educations: list[EducationIn] = Field(default_factory=list, max_length=20)
    achievements: list[AchievementIn] = Field(default_factory=list, max_length=100)


class ApplyResult(BaseModel):
    personal_updated: list[str]
    added: dict[str, int]
    skipped: dict[str, int]
