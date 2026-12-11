"""Job_Application_Tracker.xlsx: build it from rows, and read an edited copy back.

No database here. The workbook is always rebuilt in full, never patched.

Sheets:
- `Applications`: the visible columns below, plus a hidden `App ID` column (the stable
  application id; rows are matched by it, never by row number).
- `_meta` (hidden): export time, schema version, row count, checksum.
- `_snapshot` (very hidden): every row's values as exported. On upload, a cell counts as
  "edited in Excel" only if it differs from this snapshot, which also makes conflicts
  (changed in Excel *and* in the app since the export) detectable.
"""

import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.models.enums import Outcome

SCHEMA_VERSION = "1"
SHEET = "Applications"
META_SHEET = "_meta"
SNAPSHOT_SHEET = "_snapshot"
APP_ID = "App ID"
FILENAME = "Job_Application_Tracker.xlsx"

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    width: int
    editable: bool = False  # only these are read back from an uploaded file
    kind: str = "text"  # text | date | int | outcome
    max_len: int = 0


COLUMNS: list[Column] = [
    Column("s_no", "S.No", 6, kind="int"),
    Column("date_applied", "Date Applied", 13, kind="date"),
    Column("company", "Company Name", 24),
    Column("title", "Job Title", 28),
    Column("job_type", "Job Type", 12),
    Column("location", "Location", 18),
    Column("method", "Application Method", 18),
    Column("job_link", "Job Link", 30),
    Column("recruiter_name", "Recruiter Name", 18),
    Column("recruiter_email", "Recruiter Email", 26),
    Column("resume", "Resume Used", 22),
    Column("match_score", "Match Score", 11, kind="int"),
    Column("email_sent", "Email Sent", 11),
    Column("submitted", "Application Submitted", 13),
    Column("status", "Status", 20),
    Column("outcome", "Outcome", 20, editable=True, kind="outcome"),
    Column("recruiter_response", "Recruiter Response", 32, editable=True, max_len=5000),
    Column("interview_date", "Interview Date", 14, editable=True, kind="date"),
    Column("assessment_details", "Assessment Details", 28, editable=True, max_len=5000),
    Column("notes", "Notes", 36, editable=True, max_len=10_000),
]
BY_KEY = {c.key: c for c in COLUMNS}
BY_HEADER = {c.header.lower(): c for c in COLUMNS}
EDITABLE = [c for c in COLUMNS if c.editable]

OUTCOME_LABELS: dict[Outcome, str] = {
    Outcome.PENDING: "Pending",
    Outcome.RECRUITER_REPLIED: "Recruiter Replied",
    Outcome.ASSESSMENT_RECEIVED: "Assessment Received",
    Outcome.INTERVIEW_SCHEDULED: "Interview Scheduled",
    Outcome.REJECTED: "Rejected",
    Outcome.SELECTED: "Selected",
    Outcome.NO_RESPONSE: "No Response",
}
STATUS_LABELS = {
    "interested": "Interested",
    "ready_to_apply": "Ready to Apply",
    "email_sent": "Email Sent",
    "application_submitted": "Application Submitted",
    **{o.value: label for o, label in OUTCOME_LABELS.items()},
}
OUTCOME_COLOURS = {  # light fills, readable in print
    "Recruiter Replied": "DBEAFE",
    "Assessment Received": "FEF3C7",
    "Interview Scheduled": "E9D5FF",
    "Rejected": "FEE2E2",
    "Selected": "DCFCE7",
    "No Response": "E5E7EB",
}


class WorkbookError(ValueError):
    """The uploaded file cannot be read as a tracker workbook."""


# ------------------------------------------------------------------ values


def norm(col: Column, value: Any) -> str:
    """One string form per value, used for the snapshot and every comparison."""
    if value is None:
        return ""
    if col.kind == "date" and isinstance(value, datetime):
        return value.date().isoformat()
    if col.kind == "date" and isinstance(value, date):
        return value.isoformat()
    if col.kind == "outcome" and isinstance(value, Outcome):
        return value.value
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def outcome_label(o: Outcome) -> str:
    return OUTCOME_LABELS[o]


def _key(text: str) -> str:
    return re.sub(r"[\s_\-]+", " ", text).strip().lower()


_OUTCOME_BY_TEXT = {
    **{_key(label): o for o, label in OUTCOME_LABELS.items()},
    **{_key(o.value): o for o in Outcome},
}


def parse_outcome(value: Any) -> Outcome:
    if value is None or str(value).strip() == "":
        return Outcome.PENDING
    o = _OUTCOME_BY_TEXT.get(_key(str(value)))
    if o is None:
        raise ValueError(
            f"“{str(value)[:40]}” is not an outcome; use one of: "
            + ", ".join(OUTCOME_LABELS.values())
        )
    return o


_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y",
                 "%d %B %Y")  # fmt: skip


def parse_date(value: Any) -> date | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"“{text[:40]}” is not a date; use YYYY-MM-DD, e.g. 2026-12-24")


def parse_text(col: Column, value: Any) -> str | None:
    text = norm(col, value)
    if len(text) > col.max_len:
        raise ValueError(f"{col.header} is too long ({len(text)} characters, max {col.max_len})")
    return text or None


def parse_user_value(col: Column, value: Any) -> Any:
    """Typed value for an editable column; raises ValueError with a plain message."""
    if col.kind == "outcome":
        return parse_outcome(value)
    if col.kind == "date":
        return parse_date(value)
    return parse_text(col, value)


# ------------------------------------------------------------------ build


def snapshot_checksum(rows: list[dict[str, Any]]) -> str:
    data = [[r["app_id"], *(norm(c, r.get(c.key)) for c in COLUMNS)] for r in rows]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def build_workbook(rows: list[dict[str, Any]], exported_at: datetime) -> bytes:
    """`rows`: dicts keyed by Column.key plus `app_id`, already in display order."""
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    headers = [c.header for c in COLUMNS] + [APP_ID]
    ws.append(headers)

    head_font = Font(bold=True, color="FFFFFF")
    agent_fill = PatternFill("solid", fgColor="334155")
    user_fill = PatternFill("solid", fgColor="0F766E")  # your columns stand out
    for i, col in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=i)
        cell.font = head_font
        cell.fill = user_fill if col.editable else agent_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = col.width
    id_col = len(COLUMNS) + 1
    ws.cell(row=1, column=id_col).font = Font(bold=True)
    ws.column_dimensions[get_column_letter(id_col)].hidden = True
    ws.row_dimensions[1].height = 30

    for r in rows:
        values: list[Any] = []
        for col in COLUMNS:
            v = r.get(col.key)
            if col.kind == "outcome" and isinstance(v, Outcome):
                v = outcome_label(v)
            values.append(v)
        ws.append([*values, r["app_id"]])

    last = ws.max_row
    for i, col in enumerate(COLUMNS, start=1):
        if col.kind == "date":
            for (cell,) in ws.iter_rows(min_row=2, max_row=last, min_col=i, max_col=i):
                cell.number_format = "yyyy-mm-dd"
        if col.key in {"recruiter_response", "notes", "assessment_details", "title"}:
            for (cell,) in ws.iter_rows(min_row=2, max_row=last, min_col=i, max_col=i):
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        if col.key == "job_link":
            for (cell,) in ws.iter_rows(min_row=2, max_row=last, min_col=i, max_col=i):
                if isinstance(cell.value, str) and cell.value.startswith(("http://", "https://")):
                    cell.hyperlink = cell.value
                    cell.font = Font(color="1D4ED8", underline="single")

    ws.freeze_panes = "C2"
    end_col = get_column_letter(len(COLUMNS))
    ws.auto_filter.ref = f"A1:{end_col}{max(last, 2)}"

    # Outcome: dropdown, and a colour per outcome.
    out_letter = get_column_letter(COLUMNS.index(BY_KEY["outcome"]) + 1)
    rng = f"{out_letter}2:{out_letter}{max(last, 2) + 500}"  # room for your own new rows
    dv = DataValidation(
        type="list",
        formula1='"' + ",".join(OUTCOME_LABELS.values()) + '"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle="Outcome",
        error="Choose an outcome from the list.",
    )
    dv.add(rng)
    ws.add_data_validation(dv)
    date_letter = get_column_letter(COLUMNS.index(BY_KEY["interview_date"]) + 1)
    dd = DataValidation(type="date", operator="greaterThan", formula1="1", allow_blank=True,
                        showErrorMessage=True, errorTitle="Interview Date",
                        error="Enter a date, e.g. 2026-12-24.")  # fmt: skip
    dd.add(f"{date_letter}2:{date_letter}{max(last, 2) + 500}")
    ws.add_data_validation(dd)
    for label, colour in OUTCOME_COLOURS.items():
        ws.conditional_formatting.add(
            f"A2:{end_col}{max(last, 2)}",
            FormulaRule(formula=[f'${out_letter}2="{label}"'],
                        fill=PatternFill("solid", fgColor=colour, bgColor=colour)),
        )  # fmt: skip

    meta = wb.create_sheet(META_SHEET)
    for k, v in (
        ("exported_at", exported_at.isoformat()),
        ("schema_version", SCHEMA_VERSION),
        ("rows", len(rows)),
        ("checksum", snapshot_checksum(rows)),
        ("note", "Made by Job Applier. Edit only the green columns on the Applications sheet."),
    ):
        meta.append([k, v])
    meta.sheet_state = "hidden"

    snap = wb.create_sheet(SNAPSHOT_SHEET)
    snap.append([APP_ID, *(c.key for c in COLUMNS)])
    for r in rows:
        snap.append([r["app_id"], *(norm(c, r.get(c.key)) for c in COLUMNS)])
    snap.sheet_state = "veryHidden"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ read


@dataclass
class UploadedRow:
    row_number: int
    app_id: str
    cells: dict[str, Any]  # Column.key -> raw cell value (only columns present in the file)


@dataclass
class UploadedBook:
    rows: list[UploadedRow] = field(default_factory=list)
    rows_without_id: list[int] = field(default_factory=list)
    snapshot: dict[str, dict[str, str]] = field(default_factory=dict)
    exported_at: datetime | None = None
    missing_editable: list[str] = field(default_factory=list)


def read_workbook(data: bytes) -> UploadedBook:
    if len(data) > MAX_UPLOAD_BYTES:
        raise WorkbookError("The file is larger than 5 MB")
    if not data.startswith(b"PK"):
        raise WorkbookError("This is not an .xlsx file (save it as Excel Workbook)")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 (openpyxl raises many types for bad files)
        raise WorkbookError("The file could not be opened as an Excel workbook") from e
    try:
        if SHEET not in wb.sheetnames:
            raise WorkbookError(f"The workbook has no “{SHEET}” sheet")
        ws = wb[SHEET]
        rows_iter = ws.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if not header:
            raise WorkbookError("The Applications sheet is empty")
        positions: dict[str, int] = {}
        id_pos: int | None = None
        for i, h in enumerate(header):
            name = str(h).strip().lower() if h is not None else ""
            if name == APP_ID.lower():
                id_pos = i
            elif name in BY_HEADER:
                positions[BY_HEADER[name].key] = i
        if id_pos is None:
            raise WorkbookError(
                "The hidden “App ID” column is missing; download a fresh copy and edit that one"
            )
        book = UploadedBook(missing_editable=[c.header for c in EDITABLE
                                              if c.key not in positions])  # fmt: skip
        seen = 0
        for n, values in enumerate(rows_iter, start=2):
            if values is None or all(v is None or str(v).strip() == "" for v in values):
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise WorkbookError(f"Too many rows (max {MAX_ROWS})")
            raw_id = values[id_pos] if id_pos < len(values) else None
            app_id = str(raw_id).strip() if raw_id is not None else ""
            if not app_id:
                book.rows_without_id.append(n)
                continue
            cells = {k: (values[p] if p < len(values) else None) for k, p in positions.items()}
            book.rows.append(UploadedRow(row_number=n, app_id=app_id, cells=cells))

        if SNAPSHOT_SHEET in wb.sheetnames:
            snap_rows = wb[SNAPSHOT_SHEET].iter_rows(values_only=True)
            keys = [str(k) for k in (next(snap_rows, None) or [])[1:]]
            for values in snap_rows:
                if values and values[0]:
                    pairs = zip(keys, values[1:], strict=False)
                    book.snapshot[str(values[0])] = {
                        k: ("" if v is None else str(v)) for k, v in pairs
                    }
        if META_SHEET in wb.sheetnames:
            for values in wb[META_SHEET].iter_rows(values_only=True):
                if values and values[0] == "exported_at" and values[1]:
                    try:
                        book.exported_at = datetime.fromisoformat(str(values[1]))
                    except ValueError:
                        pass
        return book
    finally:
        wb.close()
