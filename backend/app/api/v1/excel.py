"""Excel tracker: download (always rebuilt first), rebuild, upload edits, preview, apply."""

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Response, UploadFile, status

from app.api.deps import CurrentUser, DbDep, LimitUpload
from app.domain import excel_book as xb
from app.schemas.excel import ApplyIn, ExcelStatus, ImportOut, SyncRunOut
from app.services import excel as svc

router = APIRouter(prefix="/excel", tags=["excel"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/status", response_model=ExcelStatus)
def excel_status(user: CurrentUser, db: DbDep) -> dict:
    return svc.status(db, user.id)


@router.get("/download")
def download(user: CurrentUser, db: DbDep) -> Response:
    """The workbook, rebuilt from the database right now, so it is never out of date."""
    _, data = svc.export(db, user.id)
    return Response(
        data,
        media_type=XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{xb.FILENAME}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/sync", response_model=SyncRunOut)
def rebuild(user: CurrentUser, db: DbDep) -> object:
    run, _ = svc.export(db, user.id)
    return run


@router.post(
    "/upload",
    response_model=ImportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[LimitUpload],
)
async def upload(user: CurrentUser, db: DbDep, file: Annotated[UploadFile, File()]) -> dict:
    """Read your edited workbook and show what would change. Nothing is saved yet."""
    data = await file.read(xb.MAX_UPLOAD_BYTES + 1)
    run = svc.preview_import(db, user.id, data)
    return svc.import_out(db, run)


@router.get("/imports/{run_id}", response_model=ImportOut)
def get_import(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> dict:
    return svc.import_out(db, svc.get_run(db, user.id, run_id))


@router.post("/imports/{run_id}/apply", response_model=ImportOut)
def apply(run_id: uuid.UUID, body: ApplyIn, user: CurrentUser, db: DbDep) -> dict:
    return svc.import_out(db, svc.apply_import(db, user.id, run_id, body.resolutions))


@router.post("/imports/{run_id}/cancel", response_model=ImportOut)
def cancel(run_id: uuid.UUID, user: CurrentUser, db: DbDep) -> dict:
    return svc.import_out(db, svc.cancel_import(db, user.id, run_id))


@router.get("/sync-runs", response_model=list[SyncRunOut])
def sync_runs(user: CurrentUser, db: DbDep) -> list:
    return svc.list_runs(db, user.id)
