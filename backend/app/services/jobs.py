"""Jobs: create, update, list, delete, with duplicate detection by fingerprint."""

import uuid
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, InvalidStateError, NotFoundError
from app.domain.normalize import (
    job_fingerprint,
    normalize_company,
    normalize_title,
    normalize_url,
)
from app.models import Application, Job, JobDescription
from app.schemas.job import JobIn, JobPatch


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
    values: dict[str, Any] = data.model_dump(mode="json", exclude={"description"})
    job = Job(user_id=user_id, **values)
    _apply_normalized(job)
    if existing := find_duplicate(db, user_id, job.fingerprint):
        raise ConflictError("This job already exists", existing_job_id=str(existing.id))
    if data.description:
        job.descriptions.append(JobDescription(raw_text=data.description))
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


def latest_description(db: Session, job_id: uuid.UUID) -> str | None:
    return db.scalar(
        select(JobDescription.raw_text)
        .where(JobDescription.job_id == job_id)
        .order_by(JobDescription.created_at.desc())
        .limit(1)
    )
