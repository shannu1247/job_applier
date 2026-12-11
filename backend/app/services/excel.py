"""Excel tracker: rebuild the workbook from the database, and import your edits back.

The database is the only source of truth (PLAN §0.1). Export rebuilds the whole file;
import reads only your columns (Outcome, Recruiter Response, Interview Date, Assessment
Details, Notes), shows a preview, and writes nothing until you press Apply. Writes go
through `applications.update_outcome`, the one function allowed to change outcomes.

Files: STORAGE_DIR/excel/<user>/Job_Application_Tracker.xlsx, previous versions in
.../backups/ (the last 20, kept only when the content changed).
"""

import logging
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, InvalidStateError, NotFoundError
from app.domain import excel_book as xb
from app.domain.excel_book import COLUMNS, EDITABLE, STATUS_LABELS, Column
from app.models import (
    Application,
    Email,
    ExcelImportChange,
    ExcelSyncRun,
    JobMatch,
    Resume,
)
from app.models.enums import (
    ApplicationMethod,
    EmailKind,
    EmailStatus,
    Outcome,
    SyncDirection,
    SyncStatus,
)
from app.schemas.application import OutcomeUpdate
from app.services.applications import update_outcome
from app.services.matching import SCORER_VERSION, best_scores
from app.services.resumes import storage_root

logger = logging.getLogger(__name__)

KEEP_BACKUPS = 20
PREVIEW_TTL = timedelta(hours=24)


class BadWorkbookError(AppError):
    status_code = 422


# ------------------------------------------------------------------ rows


def _exported_apps(db: Session, user_id: uuid.UUID) -> list[Application]:
    """Only applications that really went out: an email Gmail accepted or a confirmed
    submission. Failed or unclear attempts stay in the app, not in Excel."""
    stmt = (
        select(Application)
        .where(Application.user_id == user_id)
        .where(or_(Application.email_sent, Application.submitted))
        .order_by(Application.date_applied.asc().nulls_last(), Application.created_at.asc())
    )
    return list(db.scalars(stmt).unique())


def _row(db: Session, app: Application, s_no: int | None, scores: dict) -> dict[str, Any]:
    job = app.job
    out = app.outcome
    resume = db.get(Resume, app.resume_id) if app.resume_id else None
    sent_to = None
    if app.method == ApplicationMethod.COLD_EMAIL:
        sent_to = db.scalar(
            select(Email.to_email)
            .where(Email.application_id == app.id, Email.kind == EmailKind.COLD,
                   Email.status == EmailStatus.SENT)
            .order_by(Email.sent_at.asc())
            .limit(1)
        )  # fmt: skip
    score = app.match_score
    if score is None and app.resume_id:
        score = db.scalar(
            select(JobMatch.score).where(
                JobMatch.job_id == job.id,
                JobMatch.resume_id == app.resume_id,
                JobMatch.scorer_version == SCORER_VERSION,
            )
        )
    if score is None:
        score = scores.get(job.id)
    return {
        "app_id": app.public_id,
        "s_no": s_no,
        "date_applied": app.date_applied,
        "company": job.company_name,
        "title": job.title,
        "job_type": job.job_type.value.replace("_", " ").title() if job.job_type else None,
        "location": job.location,
        "method": "Cold Email" if app.method == ApplicationMethod.COLD_EMAIL else "Website",
        "job_link": job.application_url,
        "recruiter_name": job.recruiter_name,
        "recruiter_email": sent_to or job.recruiter_email,
        "resume": (resume.label if resume else None) or app.resume_filename,
        "match_score": score,
        "email_sent": "Yes" if app.email_sent else "No",
        "submitted": "Yes" if app.submitted else "No",
        "status": STATUS_LABELS.get(app.display_status, app.display_status),
        "outcome": out.outcome if out else Outcome.PENDING,
        "recruiter_response": out.recruiter_response if out else None,
        "interview_date": out.interview_date if out else None,
        "assessment_details": out.assessment_details if out else None,
        "notes": out.notes if out else None,
    }


def export_rows(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    apps = _exported_apps(db, user_id)
    scores = best_scores(db, list({a.job_id for a in apps}))
    return [_row(db, a, i, scores) for i, a in enumerate(apps, start=1)]


# ------------------------------------------------------------------ export


def tracker_path(user_id: uuid.UUID) -> Path:
    return storage_root() / "excel" / str(user_id) / xb.FILENAME


def _backup(path: Path, now: datetime) -> Path | None:
    if not path.exists():
        return None
    folder = path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Job_Application_Tracker_{now.strftime('%Y%m%d_%H%M%S_%f')}.xlsx"
    target.write_bytes(path.read_bytes())
    old = sorted(folder.glob("Job_Application_Tracker_*.xlsx"))
    for extra in old[:-KEEP_BACKUPS]:
        extra.unlink(missing_ok=True)
    return target


def _current_checksum(path: Path) -> str | None:
    if not path.exists():
        return None
    try:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True)
        try:
            if xb.META_SHEET not in wb.sheetnames:
                return None
            for k, v, *_ in wb[xb.META_SHEET].iter_rows(values_only=True):
                if k == "checksum":
                    return str(v)
        finally:
            wb.close()
    except Exception:  # noqa: BLE001 (a damaged file is simply replaced)
        return None
    return None


def export(
    db: Session, user_id: uuid.UUID, now: datetime | None = None
) -> tuple[ExcelSyncRun, bytes]:
    """Rebuild the workbook from the database and save it (temp file + atomic rename).

    Returns the run and the file bytes. If the file cannot be written (e.g. it is open
    in Excel on Windows), the run is recorded as failed and the bytes are still returned,
    so a download always works. The database is never affected.
    """
    now = now or datetime.now(UTC)
    rows = export_rows(db, user_id)
    data = xb.build_workbook(rows, now)
    run = ExcelSyncRun(user_id=user_id, direction=SyncDirection.EXPORT, status=SyncStatus.RUNNING,
                       rows_written=len(rows))  # fmt: skip
    path = tracker_path(user_id)
    tmp = path.with_name(f".{xb.FILENAME}.{uuid.uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        changed = _current_checksum(path) != xb.snapshot_checksum(rows)
        backup = _backup(path, now) if changed else None
        tmp.write_bytes(data)
        os.replace(tmp, path)
        run.status = SyncStatus.SUCCESS
        run.backup_path = str(backup.relative_to(storage_root())) if backup else None
    except OSError as e:
        tmp.unlink(missing_ok=True)
        run.status = SyncStatus.FAILED
        run.error = (
            "The tracker file could not be saved. If it is open in Excel, close it and "
            "press Rebuild. Your data is safe in the app."
        )
        logger.warning("excel export failed", extra={"error": type(e).__name__})
    run.finished_at = datetime.now(UTC)
    db.add(run)
    db.commit()
    db.refresh(run)
    logger.info("excel export", extra={"rows": len(rows), "status": run.status.value})
    return run, data


# ------------------------------------------------------------------ import preview


def _typed(col: Column, text: str) -> Any:
    """Back from the normalised string kept in excel_import_changes."""
    if col.kind == "outcome":
        return Outcome(text) if text else Outcome.PENDING
    if col.kind == "date":
        return date.fromisoformat(text) if text else None
    return text or None


def _add(db: Session, run: ExcelSyncRun, kind: str, field: str, **kw: Any) -> None:
    db.add(ExcelImportChange(sync_run_id=run.id, kind=kind, field=field, **kw))


def preview_import(db: Session, user_id: uuid.UUID, data: bytes) -> ExcelSyncRun:
    try:
        book = xb.read_workbook(data)
    except xb.WorkbookError as e:
        raise BadWorkbookError(str(e)) from e

    run = ExcelSyncRun(user_id=user_id, direction=SyncDirection.IMPORT, status=SyncStatus.PREVIEW)
    db.add(run)
    db.flush()

    apps = {
        a.public_id: a
        for a in db.scalars(select(Application).where(Application.user_id == user_id)).unique()
    }
    scores = best_scores(db, list({a.job_id for a in apps.values()}))
    seen: set[str] = set()
    no_id = "No App ID: new rows cannot be added from Excel. Add applications in the app."
    for n in book.rows_without_id:
        _add(db, run, "ignored", "row", row_number=n, reason=no_id)

    for r in book.rows:
        if r.app_id in seen:
            _add(db, run, "invalid", "App ID", row_number=r.row_number, app_public_id=r.app_id,
                 reason="This App ID appears twice; only the first row is read.")  # fmt: skip
            continue
        seen.add(r.app_id)
        app = apps.get(r.app_id)
        if app is None:
            _add(db, run, "invalid", "App ID", row_number=r.row_number, app_public_id=r.app_id,
                 reason="No application with this App ID in your account.")  # fmt: skip
            continue
        current = _row(db, app, None, scores)
        snap = book.snapshot.get(r.app_id)
        common = {"row_number": r.row_number, "app_public_id": r.app_id, "application_id": app.id}

        for col in COLUMNS:
            if col.editable or col.key not in r.cells or col.key == "s_no":
                continue
            file_n = xb.norm(col, r.cells[col.key])
            base = snap.get(col.key, "") if snap else xb.norm(col, current.get(col.key))
            if file_n != base:
                _add(db, run, "ignored", col.key, old_value=base, new_value=file_n,
                     reason=f"{col.header} is kept by the app; edits there are not saved.",
                     **common)  # fmt: skip

        for col in EDITABLE:
            if col.key not in r.cells:
                continue
            try:
                file_n = xb.norm(col, xb.parse_user_value(col, r.cells[col.key]))
            except ValueError as e:
                _add(db, run, "invalid", col.key, new_value=xb.norm(col, r.cells[col.key])[:500],
                     reason=str(e), **common)  # fmt: skip
                continue
            db_n = xb.norm(col, current.get(col.key))
            base = snap.get(col.key, "") if snap else db_n
            if file_n == db_n or file_n == base:
                continue  # same as the app, or not edited in Excel (the app may be newer)
            if db_n == base:
                _add(db, run, "change", col.key, old_value=db_n, new_value=file_n, **common)
            else:
                _add(db, run, "conflict", col.key, old_value=db_n, new_value=file_n,
                     reason=f"Also changed in the app since this file was made "
                            f"(it was “{_display(col, base) or 'empty'}”).", **common)  # fmt: skip

    db.flush()
    run.rows_changed = len([c for c in _changes(db, run.id) if c.kind in ("change", "conflict")])
    db.commit()
    db.refresh(run)
    logger.info("excel import preview", extra={"changes": run.rows_changed})
    return run


def _display(col: Column, text: str) -> str:
    if col.kind == "outcome" and text:
        try:
            return xb.OUTCOME_LABELS[Outcome(text)]
        except ValueError:
            return text
    return text


# ------------------------------------------------------------------ apply


def _changes(db: Session, run_id: uuid.UUID) -> list[ExcelImportChange]:
    return list(
        db.scalars(
            select(ExcelImportChange)
            .where(ExcelImportChange.sync_run_id == run_id)
            .order_by(
                ExcelImportChange.row_number.asc().nulls_first(), ExcelImportChange.created_at
            )
        )
    )


def get_run(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> ExcelSyncRun:
    run = db.scalar(
        select(ExcelSyncRun).where(ExcelSyncRun.id == run_id, ExcelSyncRun.user_id == user_id)
    )
    if run is None:
        raise NotFoundError("Import not found")
    return run


def apply_import(
    db: Session,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    resolutions: dict[uuid.UUID, str],
    now: datetime | None = None,
) -> ExcelSyncRun:
    now = now or datetime.now(UTC)
    run = get_run(db, user_id, run_id)
    if run.direction != SyncDirection.IMPORT or run.status != SyncStatus.PREVIEW:
        raise InvalidStateError("This import was already applied or cancelled; upload again")
    if run.created_at < now - PREVIEW_TTL:
        raise InvalidStateError("This preview is more than a day old; upload the file again")
    changes = _changes(db, run.id)
    open_conflicts = [c for c in changes if c.kind == "conflict" and c.id not in resolutions]
    if open_conflicts:
        raise InvalidStateError(
            f"Choose which value to keep for {len(open_conflicts)} conflict(s) first",
            conflict_ids=[str(c.id) for c in open_conflicts],
        )

    per_app: dict[uuid.UUID, dict[str, Any]] = {}
    chosen: list[ExcelImportChange] = []
    for c in changes:
        if c.kind == "conflict":
            c.resolution = resolutions[c.id]
            if c.resolution != "file":
                c.reason = (c.reason or "") + " You kept the app's value."
                continue
        elif c.kind != "change":
            continue
        app = db.get(Application, c.application_id) if c.application_id else None
        if app is None or app.user_id != user_id:
            c.reason = "The application no longer exists."
            continue
        col = xb.BY_KEY[c.field]
        db_now = xb.norm(col, _row(db, app, None, {}).get(col.key))
        if db_now != (c.old_value or ""):
            c.reason = "Changed in the app after you uploaded; not overwritten. Upload again."
            continue
        per_app.setdefault(app.id, {})[col.key] = _typed(col, c.new_value or "")
        chosen.append(c)

    for app_id, fields in per_app.items():
        update_outcome(db, user_id, app_id, OutcomeUpdate(**fields), source="excel")
    for c in chosen:
        c.applied = True
    run.status = SyncStatus.SUCCESS
    run.rows_changed = len(chosen)
    run.finished_at = datetime.now(UTC)
    db.commit()
    db.refresh(run)
    logger.info("excel import applied", extra={"applied": len(chosen), "apps": len(per_app)})
    export(db, user_id)  # the file now shows the new values
    return run


def cancel_import(db: Session, user_id: uuid.UUID, run_id: uuid.UUID) -> ExcelSyncRun:
    run = get_run(db, user_id, run_id)
    if run.status != SyncStatus.PREVIEW:
        raise InvalidStateError("Only a preview can be cancelled")
    run.status = SyncStatus.FAILED
    run.error = "Cancelled by you; nothing was changed."
    run.finished_at = datetime.now(UTC)
    db.commit()
    db.refresh(run)
    return run


# ------------------------------------------------------------------ read models


def list_runs(db: Session, user_id: uuid.UUID, limit: int = 20) -> list[ExcelSyncRun]:
    return list(
        db.scalars(
            select(ExcelSyncRun)
            .where(ExcelSyncRun.user_id == user_id)
            .order_by(ExcelSyncRun.created_at.desc())
            .limit(limit)
        )
    )


def change_out(db: Session, c: ExcelImportChange) -> dict[str, Any]:
    col = xb.BY_KEY.get(c.field)
    header = col.header if col else ("Row" if c.field == "row" else c.field)
    app = db.get(Application, c.application_id) if c.application_id else None
    return {
        "id": c.id,
        "kind": c.kind,
        "row_number": c.row_number,
        "app_public_id": c.app_public_id,
        "company": app.job.company_name if app else None,
        "title": app.job.title if app else None,
        "field": header,
        "old_value": _display(col, c.old_value or "") if col else c.old_value,
        "new_value": _display(col, c.new_value or "") if col else c.new_value,
        "reason": c.reason,
        "applied": c.applied,
        "resolution": c.resolution,
    }


def import_out(db: Session, run: ExcelSyncRun) -> dict[str, Any]:
    return {"run": run, "changes": [change_out(db, c) for c in _changes(db, run.id)]}


def status(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    last = db.scalar(
        select(ExcelSyncRun)
        .where(ExcelSyncRun.user_id == user_id, ExcelSyncRun.direction == SyncDirection.EXPORT)
        .order_by(ExcelSyncRun.created_at.desc())
        .limit(1)
    )
    return {
        "filename": xb.FILENAME,
        "rows": len(_exported_apps(db, user_id)),
        "last_export": last,
        "editable_columns": [c.header for c in EDITABLE],
    }
