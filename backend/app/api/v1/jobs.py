import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbDep
from app.models import Job
from app.schemas.common import Page
from app.schemas.job import JobIn, JobOut, JobPatch
from app.services import jobs as svc

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _out(db: DbDep, job: Job) -> JobOut:
    out = JobOut.model_validate(job)
    out.latest_description = svc.latest_description(db, job.id)
    return out


@router.post("", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def create_job(body: JobIn, user: CurrentUser, db: DbDep) -> JobOut:
    return _out(db, svc.create_job(db, user.id, body))


@router.get("", response_model=Page[JobOut])
def list_jobs(
    user: CurrentUser,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[JobOut]:
    rows, total = svc.list_jobs(db, user.id, q, limit, offset)
    return Page(items=[JobOut.model_validate(j) for j in rows], total=total, limit=limit,
                offset=offset)  # fmt: skip


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> JobOut:
    return _out(db, svc.get_job(db, user.id, job_id))


@router.patch("/{job_id}", response_model=JobOut)
def patch_job(job_id: uuid.UUID, body: JobPatch, user: CurrentUser, db: DbDep) -> JobOut:
    return _out(db, svc.update_job(db, user.id, job_id, body))


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    svc.delete_job(db, user.id, job_id)
