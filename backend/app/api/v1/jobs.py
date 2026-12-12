import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, DbDep, LimitLLM
from app.llm.base import LLMProvider, get_llm
from app.models import Job
from app.schemas.common import Page
from app.schemas.job import AnalyzeIn, AnalyzeOut, JobAnalysis, JobIn, JobOut, JobPatch
from app.schemas.match import MatchReport
from app.services import jobs as svc
from app.services import matching

router = APIRouter(prefix="/jobs", tags=["jobs"])

LLMDep = Annotated[LLMProvider, Depends(get_llm)]


def _out(db: DbDep, job: Job) -> JobOut:
    out = JobOut.model_validate(job)
    if desc := svc.latest_description(db, job.id):
        out.latest_description = desc.raw_text
        out.analysis = JobAnalysis.model_validate(desc.extracted) if desc.extracted else None
    out.match_score = matching.best_scores(db, [job.id]).get(job.id)
    return out


# Declared before "/{job_id}" routes so "analyze" is never read as an id.
@router.post("/analyze", response_model=AnalyzeOut, dependencies=[LimitLLM])
def analyze_job(body: AnalyzeIn, user: CurrentUser, db: DbDep, llm: LLMDep) -> AnalyzeOut:
    """Extract the job's details for review. Saves nothing."""
    return svc.analyze(db, user.id, llm, body)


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
    scores = matching.best_scores(db, [j.id for j in rows])
    items = [JobOut.model_validate(j).model_copy(update={"match_score": scores.get(j.id)})
             for j in rows]  # fmt: skip
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> JobOut:
    return _out(db, svc.get_job(db, user.id, job_id))


@router.post("/{job_id}/analyze", response_model=JobOut, dependencies=[LimitLLM])
def reanalyze_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep, llm: LLMDep) -> JobOut:
    return _out(db, svc.reanalyze(db, user.id, llm, job_id))


@router.post("/{job_id}/match", response_model=MatchReport)
def match_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> MatchReport:
    """Score the job against every readable resume and the full profile (no AI, free)."""
    return matching.compute_match(db, user.id, job_id)


@router.get("/{job_id}/match", response_model=MatchReport)
def get_job_match(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> MatchReport:
    return matching.get_match(db, user.id, job_id)


@router.patch("/{job_id}", response_model=JobOut)
def patch_job(job_id: uuid.UUID, body: JobPatch, user: CurrentUser, db: DbDep) -> JobOut:
    return _out(db, svc.update_job(db, user.id, job_id, body))


@router.delete("/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    svc.delete_job(db, user.id, job_id)
