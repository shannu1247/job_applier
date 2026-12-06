import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Evidence = Literal["skill", "project", "experience", "text", "implied", "related", "missing"]


class SkillEvidence(BaseModel):
    skill: str  # as written in the job post
    required: bool
    credit: float  # 1 = shown, 0.5 = related skill only, 0 = missing
    how: Evidence
    source: str | None = None  # e.g. 'project "Heisenbug"', 'via FastAPI'


class ScoreComponent(BaseModel):
    key: str
    label: str
    weight: int  # weight in the formula (out of 100)
    applicable: bool  # False when the post does not ask for this
    value: float  # 0..1
    max_points: float  # weight after re-scaling over the applicable parts
    points: float
    reason: str


class MatchResult(BaseModel):
    score: int
    components: list[ScoreComponent]
    skills: list[SkillEvidence]
    matched_skills: list[str]
    missing_skills: list[str]  # required skills with no evidence at all
    suggestions: list[str]
    note: str | None = None


class MatchResultOut(MatchResult):
    resume_id: uuid.UUID | None  # None = your full profile
    label: str
    is_default: bool = False


class MatchReport(BaseModel):
    job_id: uuid.UUID
    scorer_version: str
    computed_at: datetime
    stale: bool = False  # profile, resumes or job changed since it was computed
    recommended_resume_id: uuid.UUID | None
    results: list[MatchResultOut]  # resumes by score (best first), then the full profile
