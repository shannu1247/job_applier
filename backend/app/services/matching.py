"""Match a saved job against each readable resume and the full profile.

Results are stored in `job_matches` (one row per resume, plus resume_id NULL for
the full profile). Each row keeps a hash of the inputs it was computed from, so
the API can tell when the profile, a resume or the job changed since
(`stale`), without trusting timestamps.
"""

import hashlib
import json
import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agents.matcher import (
    SCORER_VERSION,
    Candidate,
    EducationFact,
    ExperienceFact,
    JobFacts,
    ProjectFact,
    score_match,
)
from app.core.errors import InvalidStateError, NotFoundError
from app.domain.skills import canonical_skill
from app.models import CandidateProfile, Job, JobMatch, Resume
from app.models.enums import ParseStatus
from app.schemas.job import JobAnalysis
from app.schemas.match import MatchReport, MatchResult, MatchResultOut
from app.schemas.resume import ResumeExtraction
from app.services.jobs import get_job, latest_description
from app.services.profile import get_or_create_profile

PROFILE_LABEL = "Your full profile"


# ------------------------------------------------------------------ inputs


def _text(*parts: Any) -> str:
    out: list[str] = []
    for p in parts:
        if isinstance(p, list):
            out.extend(str(x) for x in p if x)
        elif p:
            out.append(str(p))
    return "\n".join(out)


def _grad_year(profile: CandidateProfile) -> int | None:
    return profile.graduation_year


def candidate_from_profile(p: CandidateProfile) -> Candidate:
    educations = [EducationFact(e.degree, e.field, e.end_year) for e in p.educations]
    if not educations and (p.degree or p.specialization):
        educations = [EducationFact(p.degree, p.specialization, p.graduation_year)]
    return Candidate(
        skills=[s.name for s in p.skills],
        projects=[
            ProjectFact(pr.title, list(pr.tech_stack), _text(pr.description, pr.highlights))
            for pr in p.projects
        ],
        experiences=[
            ExperienceFact(
                x.role, x.company, x.start_date, x.end_date, list(x.tech_stack), x.description or ""
            )
            for x in p.experiences
        ],
        educations=educations,
        text=p.summary or "",
        location=p.location,
        graduation_year=_grad_year(p),
    )


def candidate_from_resume(r: Resume, p: CandidateProfile) -> Candidate | None:
    data = r.parsed_json or {}
    if r.parse_status != ParseStatus.PARSED or not data.get("extraction"):
        return None
    x = ResumeExtraction.model_validate(data["extraction"])
    return Candidate(
        skills=[s.name for s in x.skills],
        projects=[
            ProjectFact(pr.title, pr.tech_stack, _text(pr.description, pr.highlights))
            for pr in x.projects
        ],
        experiences=[
            ExperienceFact(
                e.role, e.company, e.start_date, e.end_date, e.tech_stack, e.description or ""
            )
            for e in x.experiences
        ],
        educations=[EducationFact(e.degree, e.field, e.end_year) for e in x.educations],
        text=data.get("text") or "",
        # A resume does not say where you live now; the profile does.
        location=p.location,
        graduation_year=_grad_year(p),
        profile_skills={canonical_skill(s.name) for s in p.skills},
    )


def job_facts(db: Session, job: Job) -> JobFacts:
    desc = latest_description(db, job.id)
    if desc is None or not desc.extracted:
        raise InvalidStateError("This job has not been analyzed yet. Analyze it first, then match.")
    a = JobAnalysis.model_validate(desc.extracted)
    return JobFacts(
        required_skills=a.required_skills,
        preferred_skills=a.preferred_skills,
        min_years=a.min_years,
        education_req=a.education_req,
        job_type=str(a.job_type),
        work_mode=a.work_mode,
        location=a.location or job.location,
    )


def _input_hash(c: Candidate, job: JobFacts, today: date) -> str:
    raw = json.dumps(
        {"c": asdict(c), "j": asdict(job), "v": SCORER_VERSION, "d": today.isoformat()},
        sort_keys=True,
        default=lambda o: sorted(o) if isinstance(o, set) else str(o),
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def _inputs(
    db: Session, user_id: uuid.UUID, job: Job, today: date
) -> list[tuple[Resume | None, Candidate, str]]:
    facts = job_facts(db, job)
    profile = get_or_create_profile(db, user_id)
    resumes = db.scalars(
        select(Resume).where(Resume.user_id == user_id).order_by(Resume.created_at)
    ).all()
    rows: list[tuple[Resume | None, Candidate, str]] = []
    for r in resumes:
        if (c := candidate_from_resume(r, profile)) is not None:
            rows.append((r, c, _input_hash(c, facts, today)))
    c = candidate_from_profile(profile)
    rows.append((None, c, _input_hash(c, facts, today)))
    return rows


# ------------------------------------------------------------------ compute / read


def compute_match(
    db: Session, user_id: uuid.UUID, job_id: uuid.UUID, today: date | None = None
) -> MatchReport:
    today = today or date.today()
    job = get_job(db, user_id, job_id)
    facts = job_facts(db, job)
    db.execute(delete(JobMatch).where(JobMatch.job_id == job.id))
    for resume, cand, digest in _inputs(db, user_id, job, today):
        result = score_match(cand, facts, today)
        db.add(
            JobMatch(
                job_id=job.id,
                resume_id=resume.id if resume else None,
                score=result.score,
                breakdown={
                    **result.model_dump(mode="json", include={"components", "skills", "note"}),
                    "input_hash": digest,
                },
                matched_skills=result.matched_skills,
                missing_skills=result.missing_skills,
                suggestions=result.suggestions,
                scorer_version=SCORER_VERSION,
            )
        )
    db.commit()
    return get_match(db, user_id, job_id, today)


def get_match(
    db: Session, user_id: uuid.UUID, job_id: uuid.UUID, today: date | None = None
) -> MatchReport:
    today = today or date.today()
    job = get_job(db, user_id, job_id)
    rows = db.scalars(
        select(JobMatch).where(JobMatch.job_id == job.id, JobMatch.scorer_version == SCORER_VERSION)
    ).all()
    if not rows:
        raise NotFoundError("This job has not been matched yet")
    resumes = {r.id: r for r in db.scalars(select(Resume).where(Resume.user_id == user_id))}

    try:
        inputs = _inputs(db, user_id, job, today)
        current = {(r.id if r else None, digest) for r, _, digest in inputs}
    except InvalidStateError:  # the analysis was removed since
        current = set()
    stored = {(m.resume_id, m.breakdown.get("input_hash")) for m in rows}

    results: list[MatchResultOut] = []
    for m in rows:
        resume = resumes.get(m.resume_id) if m.resume_id else None
        if m.resume_id and resume is None:
            continue
        base = MatchResult(
            score=m.score,
            components=m.breakdown["components"],
            skills=m.breakdown["skills"],
            matched_skills=m.matched_skills,
            missing_skills=m.missing_skills,
            suggestions=m.suggestions,
            note=m.breakdown.get("note"),
        )
        results.append(
            MatchResultOut(
                **base.model_dump(),
                resume_id=m.resume_id,
                label=resume.label if resume else PROFILE_LABEL,
                is_default=bool(resume and resume.is_default),
            )
        )

    resume_results = sorted(
        (r for r in results if r.resume_id),
        key=lambda r: (-r.score, not r.is_default, r.label.lower()),
    )
    profile_results = [r for r in results if r.resume_id is None]
    computed_at: datetime = min(m.created_at for m in rows)
    return MatchReport(
        job_id=job.id,
        scorer_version=SCORER_VERSION,
        computed_at=computed_at,
        stale=current != stored,
        recommended_resume_id=resume_results[0].resume_id if resume_results else None,
        results=resume_results + profile_results,
    )


def best_scores(db: Session, job_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Best stored score per job (resumes first; the profile only when there is no resume)."""
    if not job_ids:
        return {}
    rows = db.execute(
        select(JobMatch.job_id, JobMatch.resume_id.is_(None), func.max(JobMatch.score))
        .where(JobMatch.job_id.in_(job_ids), JobMatch.scorer_version == SCORER_VERSION)
        .group_by(JobMatch.job_id, JobMatch.resume_id.is_(None))
    ).all()
    best: dict[uuid.UUID, int] = {}
    for job_id, _is_profile, score in sorted(rows, key=lambda r: r[1], reverse=True):
        # Profile rows come first, then resume rows overwrite them.
        best[job_id] = score
    return best
