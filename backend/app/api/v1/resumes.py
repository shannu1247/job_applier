import re
import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, DbDep, LimitUpload
from app.schemas.resume import (
    ApplyResult,
    ApplyToProfile,
    ResumeDetail,
    ResumeOut,
    ResumeUpdate,
)
from app.services import resumes as svc

router = APIRouter(prefix="/resumes", tags=["resumes"])


@router.post(
    "", response_model=ResumeDetail, status_code=status.HTTP_201_CREATED, dependencies=[LimitUpload]
)
async def upload(
    user: CurrentUser,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    label: Annotated[str | None, Form(max_length=200)] = None,
) -> ResumeDetail:
    # Read one byte past the limit so an oversized file is rejected without
    # loading all of it.
    data = await file.read(svc.MAX_BYTES + 1)
    resume = svc.upload_resume(db, user.id, file.filename or "resume.pdf", data, label)
    return ResumeDetail.from_model(resume)


@router.get("", response_model=list[ResumeOut])
def list_resumes(user: CurrentUser, db: DbDep) -> list[ResumeOut]:
    return [ResumeOut.from_model(r) for r in svc.list_resumes(db, user.id)]


@router.get("/{resume_id}", response_model=ResumeDetail)
def get_resume(resume_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ResumeDetail:
    return ResumeDetail.from_model(svc.get_resume(db, user.id, resume_id))


@router.patch("/{resume_id}", response_model=ResumeOut)
def rename(resume_id: uuid.UUID, body: ResumeUpdate, user: CurrentUser, db: DbDep) -> ResumeOut:
    return ResumeOut.from_model(svc.rename_resume(db, user.id, resume_id, body.label))


@router.get("/{resume_id}/download")
def download(resume_id: uuid.UUID, user: CurrentUser, db: DbDep) -> FileResponse:
    r = svc.get_resume(db, user.id, resume_id)
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", r.original_filename) or "resume.pdf"
    return FileResponse(
        svc.file_path(r),
        media_type="application/pdf",
        filename=safe_name,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(resume_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    svc.delete_resume(db, user.id, resume_id)


@router.post("/{resume_id}/default", response_model=ResumeOut)
def make_default(resume_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ResumeOut:
    return ResumeOut.from_model(svc.set_default(db, user.id, resume_id))


@router.post("/{resume_id}/parse", response_model=ResumeDetail)
def parse_again(resume_id: uuid.UUID, user: CurrentUser, db: DbDep) -> ResumeDetail:
    return ResumeDetail.from_model(svc.reparse(db, user.id, resume_id))


@router.post("/{resume_id}/apply-to-profile", response_model=ApplyResult)
def apply_to_profile(
    resume_id: uuid.UUID, body: ApplyToProfile, user: CurrentUser, db: DbDep
) -> ApplyResult:
    return svc.apply_to_profile(db, user.id, resume_id, body)
