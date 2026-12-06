"""Jobs: analyze, create, update, list, delete, with duplicate detection by fingerprint."""

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.jd_analyzer import analyze_job_text, clean_skills
from app.core.errors import ConflictError, InvalidStateError, NotFoundError
from app.domain.job_page import fetch_job_page
from app.domain.normalize import (
    job_fingerprint,
    normalize_company,
    normalize_title,
    normalize_url,
)
from app.llm.base import LLMProvider
from app.models import Application, Job, JobDescription
from app.schemas.job import AnalyzeIn, AnalyzeOut, DuplicateInfo, JobAnalysis, JobIn, JobPatch


def _apply_normalized(job: Job) -> None:
    job.company_norm = normalize_company(job.company_name)
    job.title_norm = normalize_title(job.title)
    job.url_norm = normalize_url(job.application_url) or None
    job.fingerprint = job_fingerprint(
        job.company_name, job.title, job.application_url, job.location
    )


def find_duplicate(
    db: Session, user_id: uuid.UUID, fingerprint: str, exclude_id: uuid.UUID | None = None
) -> Job | None:
    stmt = select(Job).where(Job.user_id == user_id, Job.fingerprint == fingerprint)
    if exclude_id:
        stmt = stmt.where(Job.id != exclude_id)
    return db.scalar(stmt)


def get_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user_id))
    if job is None:
        raise NotFoundError("Job not found")
    return job


def create_job(db: Session, user_id: uuid.UUID, data: JobIn) -> Job:
    values: dict[str, Any] = data.model_dump(mode="json", exclude={"description", "analysis"})
    job = Job(user_id=user_id, **values)
    _apply_normalized(job)
    if existing := find_duplicate(db, user_id, job.fingerprint):
        raise ConflictError("This job already exists", existing_job_id=str(existing.id))
    if data.description:
        desc = JobDescription(raw_text=data.description)
        if data.analysis:
            _store_analysis(desc, data.analysis)
        job.descriptions.append(desc)
    db.add(job)
    try:
        db.commit()
    except IntegrityError as e:  # lost a race with an identical insert
        db.rollback()
        raise ConflictError("This job already exists") from e
    db.refresh(job)
    return job


def update_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID, data: JobPatch) -> Job:
    job = get_job(db, user_id, job_id)
    for key, value in data.model_dump(mode="json", exclude_unset=True).items():
        setattr(job, key, value)
    _apply_normalized(job)
    # no_autoflush: don't write the edited row before we know it is not a duplicate.
    with db.no_autoflush:
        existing = find_duplicate(db, user_id, job.fingerprint, exclude_id=job.id)
    if existing:
        db.rollback()
        raise ConflictError(
            "Another saved job has the same company, role and link",
            existing_job_id=str(existing.id),
        )
    try:
        db.commit()
    except IntegrityError as e:  # lost a race with an identical update
        db.rollback()
        raise ConflictError("Another saved job has the same company, role and link") from e
    db.refresh(job)
    return job


def delete_job(db: Session, user_id: uuid.UUID, job_id: uuid.UUID) -> None:
    job = get_job(db, user_id, job_id)
    has_apps = db.scalar(select(func.count()).where(Application.job_id == job.id))
    if has_apps:
        raise InvalidStateError("This job has applications; delete them first")
    from app.services.emails import delete_job_drafts  # avoid an import cycle

    delete_job_drafts(db, job.id)  # unsent drafts go with the job; sent emails block it
    db.delete(job)
    db.commit()


def list_jobs(
    db: Session, user_id: uuid.UUID, q: str | None, limit: int, offset: int
) -> tuple[list[Job], int]:
    stmt = select(Job).where(Job.user_id == user_id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(func.lower(Job.company_name).like(like), func.lower(Job.title).like(like))
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Job.created_at.desc()).limit(limit).offset(offset)).all()
    return list(rows), total


def latest_description(db: Session, job_id: uuid.UUID) -> JobDescription | None:
    return db.scalar(
        select(JobDescription)
        .where(JobDescription.job_id == job_id)
        .order_by(JobDescription.created_at.desc())
        .limit(1)
    )


# ------------------------------------------------------------------ analysis


def _store_analysis(desc: JobDescription, analysis: JobAnalysis) -> None:
    """Save the reviewed analysis. Skills are cleaned again: the user may have edited them."""
    analysis = analysis.model_copy(deep=True)
    analysis.required_skills = clean_skills(analysis.required_skills)
    analysis.preferred_skills = clean_skills(
        analysis.preferred_skills, exclude=analysis.required_skills
    )
    desc.extracted = analysis.model_dump(mode="json")
    desc.required_skills = analysis.required_skills
    desc.preferred_skills = analysis.preferred_skills
    desc.min_years = analysis.min_years
    desc.education_req = analysis.education_req
    desc.extractor_model = analysis.model
    desc.prompt_version = analysis.prompt_version


def duplicate_for(db: Session, user_id: uuid.UUID, a: JobAnalysis) -> DuplicateInfo | None:
    if not a.company_name or not a.title:
        return None
    fp = job_fingerprint(a.company_name, a.title, a.application_url, a.location)
    if (job := find_duplicate(db, user_id, fp)) is None:
        return None
    return DuplicateInfo(
        job_id=job.id, company_name=job.company_name, title=job.title, created_at=job.created_at
    )


def analyze(db: Session, user_id: uuid.UUID, llm: LLMProvider, data: AnalyzeIn) -> AnalyzeOut:
    """Preview only: nothing is saved until the user saves the job (POST /jobs)."""
    url = str(data.url) if data.url else None
    # Pasted text wins; the link is then only kept as the apply link.
    text = data.text or fetch_job_page(url or "")
    analysis = analyze_job_text(llm, text, source_url=url)
    return AnalyzeOut(analysis=analysis, description=text,
                      duplicate=duplicate_for(db, user_id, analysis))  # fmt: skip


def reanalyze(db: Session, user_id: uuid.UUID, llm: LLMProvider, job_id: uuid.UUID) -> Job:
    """Run the analyzer again on a saved job's latest description (e.g. a newer prompt)."""
    job = get_job(db, user_id, job_id)
    desc = latest_description(db, job.id)
    if desc is None:
        raise InvalidStateError("This job has no description to analyze. Add the job text first.")
    analysis = analyze_job_text(llm, desc.raw_text, source_url=job.application_url)
    _store_analysis(desc, analysis)
    db.commit()
    db.refresh(job)
    return job
