"""Phase 10: Excel tracker. Export (DB -> workbook) and import of your edits (workbook -> DB).

Rules checked here:
- Only sent / submitted applications are exported; the file is rebuilt from the DB.
- Rows are matched by App ID, never row number; only your columns are read back.
- Every edit is previewed first; values are validated; conflicts need your choice.
- Agent work (export) never writes your outcome fields.
- A locked file never loses data; backups keep the last 20 versions.
"""

import io
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.domain import excel_book as xb
from app.models import Application, ApplicationEvent, ApplicationOutcome
from app.models.enums import ApplicationMethod, Outcome, SubmissionConfirmation
from app.services import applications as apps
from app.services import excel as excel_svc
from tests.db.conftest import login, make_user, new_job

X = "/api/v1/excel"
HEADERS = [c.header for c in xb.COLUMNS]


# ------------------------------------------------------------------ helpers


def sent_app(db, user, job_id, when: datetime, method=ApplicationMethod.COLD_EMAIL) -> Application:
    a = apps.create_application(db, user.id, job_id, method)
    if method == ApplicationMethod.COLD_EMAIL:
        apps.mark_email_sent(db, a, gmail_message_id=f"gm-{job_id}", sent_at=when)
    else:
        apps.mark_submitted(db, a, confirmation=SubmissionConfirmation.SITE_SIGNAL,
                            submitted_at=when)  # fmt: skip
    return a


@pytest.fixture
def tracked(client, db, user):
    """Three applications: two sent (out of date order), one only drafted (not exported)."""
    j1 = new_job(client, company_name="Nimbus Labs", title="Backend Intern")
    j2 = new_job(client, company_name="Orbitware", title="SRE Intern",
                 application_url="https://jobs.lever.co/orbitware/1")  # fmt: skip
    j3 = new_job(client, company_name="Quietco", title="Data Intern")
    late = sent_app(db, user, j1["id"], datetime(2026, 12, 9, 10, tzinfo=UTC))
    early = sent_app(db, user, j2["id"], datetime(2026, 12, 2, 10, tzinfo=UTC),
                     ApplicationMethod.WEBSITE)  # fmt: skip
    apps.create_application(db, user.id, j3["id"], ApplicationMethod.COLD_EMAIL)  # not sent
    return {"early": early, "late": late}


def download(client) -> bytes:
    r = client.get(f"{X}/download")
    assert r.status_code == 200, r.text
    assert r.headers["content-disposition"] == 'attachment; filename="Job_Application_Tracker.xlsx"'
    return r.content


def sheet_rows(data: bytes) -> list[dict]:
    wb = load_workbook(io.BytesIO(data))
    ws = wb[xb.SHEET]
    head = [c.value for c in ws[1]]
    return [
        dict(zip(head, [c.value for c in row], strict=False)) for row in ws.iter_rows(min_row=2)
    ]


def edit(data: bytes, changes: dict[str, dict[str, object]], drop_snapshot=False,
         extra_rows: list[list] | None = None) -> bytes:  # fmt: skip
    """changes: {App ID: {header: new value}} -> edited workbook bytes (like Excel would save)."""
    wb = load_workbook(io.BytesIO(data))
    ws = wb[xb.SHEET]
    head = [c.value for c in ws[1]]
    id_col = head.index(xb.APP_ID)
    for row in ws.iter_rows(min_row=2):
        for header, value in changes.get(row[id_col].value, {}).items():
            row[head.index(header)].value = value
    for extra in extra_rows or []:
        ws.append(extra)
    if drop_snapshot:
        del wb[xb.SNAPSHOT_SHEET]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(client, data: bytes, status=201) -> dict:
    r = client.post(
        f"{X}/upload", files={"file": ("Tracker.xlsx", data, "application/octet-stream")}
    )
    assert r.status_code == status, r.text
    return r.json()


def kinds(preview: dict, kind: str) -> list[dict]:
    return [c for c in preview["changes"] if c["kind"] == kind]


def outcome_of(db, app: Application) -> ApplicationOutcome:
    db.expire_all()
    return db.scalar(select(ApplicationOutcome).where(ApplicationOutcome.application_id == app.id))


# ------------------------------------------------------------------ export


def test_export_has_only_sent_or_submitted_rows_in_date_order(client, tracked):
    data = download(client)
    rows = sheet_rows(data)
    assert [r["Company Name"] for r in rows] == ["Orbitware", "Nimbus Labs"]  # by date applied
    first, second = rows
    assert (first["S.No"], second["S.No"]) == (1, 2)
    assert first[xb.APP_ID] == tracked["early"].public_id
    assert first["Application Method"] == "Website" and first["Application Submitted"] == "Yes"
    assert second["Application Method"] == "Cold Email" and second["Email Sent"] == "Yes"
    assert first["Date Applied"].date() == date(2026, 12, 2)
    assert first["Job Link"] == "https://jobs.lever.co/orbitware/1"
    assert second["Status"] == "Email Sent" and second["Outcome"] == "Pending"
    assert second["Job Type"] == "Internship"
    assert list(rows[0])[: len(HEADERS)] == HEADERS  # the 20 columns, in order


def test_workbook_layout(client, tracked):
    wb = load_workbook(io.BytesIO(download(client)))
    ws = wb[xb.SHEET]
    id_letter = ws.cell(row=1, column=len(xb.COLUMNS) + 1).column_letter
    assert ws.column_dimensions[id_letter].hidden is True
    assert ws.freeze_panes == "C2" and ws.auto_filter.ref.startswith("A1:")
    assert wb[xb.META_SHEET].sheet_state == "hidden"
    assert wb[xb.SNAPSHOT_SHEET].sheet_state == "veryHidden"
    meta = {r[0]: r[1] for r in wb[xb.META_SHEET].iter_rows(values_only=True)}
    assert meta["schema_version"] == "1" and meta["rows"] == 2 and len(meta["checksum"]) == 64
    lists = [dv for dv in ws.data_validations.dataValidation if dv.type == "list"]
    assert lists and "Interview Scheduled" in lists[0].formula1
    out_col = HEADERS.index("Outcome") + 1
    assert ws.cell(row=1, column=out_col).fill.fgColor.rgb.endswith("0F766E")  # your column


def test_export_is_saved_and_rebuilt_after_db_changes(client, db, user, tracked):
    download(client)
    path = excel_svc.tracker_path(user.id)
    assert path.exists()
    r = client.patch(f"/api/v1/applications/{tracked['late'].id}/outcome",
                     json={"outcome": "interview_scheduled", "interview_date": "2026-12-20"})  # fmt: skip
    assert r.status_code == 200
    rows = sheet_rows(download(client))
    nimbus = next(r for r in rows if r["Company Name"] == "Nimbus Labs")
    assert nimbus["Outcome"] == "Interview Scheduled" and nimbus["Status"] == "Interview Scheduled"
    assert nimbus["Interview Date"].date() == date(2026, 12, 20)
    assert sheet_rows(path.read_bytes()) == rows  # the saved file matches the download


def test_export_never_writes_your_outcome(client, db, tracked):
    before = outcome_of(db, tracked["late"])
    stamp = before.updated_by_user_at
    for _ in range(2):
        client.post(f"{X}/sync")
    after = outcome_of(db, tracked["late"])
    assert after.updated_by_user_at == stamp and after.outcome == Outcome.PENDING


def test_backups_only_on_change_and_at_most_20(client, db, user, tracked):
    client.post(f"{X}/sync")
    backups = excel_svc.tracker_path(user.id).parent / "backups"
    client.post(f"{X}/sync")  # same content: no new backup
    assert not backups.exists() or len(list(backups.iterdir())) == 0
    for i in range(23):
        apps.update_outcome(db, user.id, tracked["late"].id,
                            apps_outcome(notes=f"note {i}"))  # fmt: skip
        r = client.post(f"{X}/sync")
        assert r.json()["status"] == "success"
    assert len(list(backups.glob("*.xlsx"))) == 20


def apps_outcome(**kw):
    from app.schemas.application import OutcomeUpdate

    return OutcomeUpdate(**kw)


def test_locked_file_keeps_data_and_still_downloads(client, db, user, tracked, monkeypatch):
    def locked(src, dst):
        raise PermissionError("file is open in Excel")

    monkeypatch.setattr(os, "replace", locked)
    r = client.post(f"{X}/sync")
    assert r.json()["status"] == "failed" and "open in Excel" in r.json()["error"]
    assert not list(excel_svc.tracker_path(user.id).parent.glob("*.tmp"))  # no temp left behind
    data = download(client)  # still served from memory
    assert len(sheet_rows(data)) == 2
    st = client.get(f"{X}/status").json()
    assert st["last_export"]["status"] == "failed" and st["rows"] == 2


# ------------------------------------------------------------------ import


def test_import_edits_preview_then_apply(client, db, user, tracked):
    late = tracked["late"]
    data = edit(download(client), {late.public_id: {
        "Outcome": "Recruiter Replied", "Recruiter Response": "Asked for a call on Monday",
        "Interview Date": datetime(2026, 12, 24), "Notes": "Prepare system design",
    }})  # fmt: skip
    preview = upload(client, data)
    assert preview["run"]["status"] == "preview" and preview["run"]["rows_changed"] == 4
    changes = {c["field"]: c for c in kinds(preview, "change")}
    assert changes["Outcome"]["old_value"] == "Pending"
    assert changes["Outcome"]["new_value"] == "Recruiter Replied"
    assert changes["Interview Date"]["new_value"] == "2026-12-24"
    assert all(c["app_public_id"] == late.public_id and c["company"] == "Nimbus Labs"
               for c in changes.values())  # fmt: skip
    assert outcome_of(db, late).outcome == Outcome.PENDING  # nothing saved yet

    r = client.post(f"{X}/imports/{preview['run']['id']}/apply", json={})
    assert r.status_code == 200, r.text
    assert r.json()["run"]["status"] == "success" and r.json()["run"]["rows_changed"] == 4
    o = outcome_of(db, late)
    assert o.outcome == Outcome.RECRUITER_REPLIED and o.interview_date == date(2026, 12, 24)
    assert o.recruiter_response == "Asked for a call on Monday"
    assert o.notes == "Prepare system design"
    ev = db.scalars(select(ApplicationEvent).where(
        ApplicationEvent.application_id == late.id,
        ApplicationEvent.type == "outcome_changed")).one()  # fmt: skip
    assert ev.payload["source"] == "excel" and ev.actor.value == "user"
    # The file was rebuilt with the new values.
    saved = sheet_rows(excel_svc.tracker_path(user.id).read_bytes())
    assert (
        next(r for r in saved if r[xb.APP_ID] == late.public_id)["Outcome"] == "Recruiter Replied"
    )
    # Applying twice is refused.
    assert client.post(f"{X}/imports/{preview['run']['id']}/apply", json={}).status_code == 409


def test_agent_columns_are_never_read(client, db, tracked):
    late = tracked["late"]
    data = edit(download(client), {late.public_id: {
        "Company Name": "Renamed Corp", "Email Sent": "No", "Status": "Selected", "S.No": 99,
    }})  # fmt: skip
    preview = upload(client, data)
    ignored = {c["field"] for c in kinds(preview, "ignored")}
    assert ignored == {"Company Name", "Email Sent", "Status"}  # S.No is just a counter
    assert kinds(preview, "change") == [] and preview["run"]["rows_changed"] == 0
    client.post(f"{X}/imports/{preview['run']['id']}/apply", json={})
    db.expire_all()
    a = db.get(Application, late.id)
    assert a.job.company_name == "Nimbus Labs" and a.email_sent is True
    assert outcome_of(db, late).outcome == Outcome.PENDING


def test_bad_values_are_reported_not_saved(client, db, tracked):
    early, late = tracked["early"], tracked["late"]
    data = edit(
        download(client),
        {
            late.public_id: {"Outcome": "Hired!", "Interview Date": "next friday"},
            early.public_id: {"Notes": "x" * 10_001, "Recruiter Response": "Fine"},
        },
        extra_rows=[
            ["", "", "Typed by hand", *([""] * (len(HEADERS) - 3)), ""],  # no App ID
            [*([""] * len(HEADERS)), "APP-999999"],  # unknown
            [*([""] * len(HEADERS)), late.public_id],  # duplicate
        ],
    )
    preview = upload(client, data)
    invalid = {(c["app_public_id"], c["field"]): c["reason"] for c in kinds(preview, "invalid")}
    assert "not an outcome" in invalid[(late.public_id, "Outcome")]
    assert "not a date" in invalid[(late.public_id, "Interview Date")]
    assert "too long" in invalid[(early.public_id, "Notes")]
    assert "No application" in invalid[("APP-999999", "App ID")]
    assert "appears twice" in invalid[(late.public_id, "App ID")]
    assert any("No App ID" in c["reason"] for c in kinds(preview, "ignored"))
    # The valid edit on the same row still goes through.
    assert [c["field"] for c in kinds(preview, "change")] == ["Recruiter Response"]
    client.post(f"{X}/imports/{preview['run']['id']}/apply", json={})
    assert outcome_of(db, early).recruiter_response == "Fine"
    assert outcome_of(db, early).notes is None and outcome_of(db, late).outcome == Outcome.PENDING


@pytest.mark.parametrize(
    "value", ["interview scheduled", "INTERVIEW_SCHEDULED", " Interview  Scheduled "]
)
def test_outcome_spelling_is_forgiving(client, db, tracked, value):
    late = tracked["late"]
    preview = upload(client, edit(download(client), {late.public_id: {"Outcome": value}}))
    (c,) = kinds(preview, "change")
    assert c["new_value"] == "Interview Scheduled"


def test_conflict_needs_your_choice(client, db, user, tracked):
    late = tracked["late"]
    data = download(client)  # export: notes empty
    client.patch(f"/api/v1/applications/{late.id}/outcome", json={"notes": "From the app"})
    preview = upload(client, edit(data, {late.public_id: {"Notes": "From Excel"}}))
    (conflict,) = kinds(preview, "conflict")
    assert (conflict["old_value"], conflict["new_value"]) == ("From the app", "From Excel")
    run_id = preview["run"]["id"]

    r = client.post(f"{X}/imports/{run_id}/apply", json={})
    assert r.status_code == 409 and r.json()["conflict_ids"] == [conflict["id"]]
    r = client.post(f"{X}/imports/{run_id}/apply", json={"resolutions": {conflict["id"]: "file"}})
    assert r.status_code == 200
    assert outcome_of(db, late).notes == "From Excel"


def test_conflict_keep_app_value(client, db, tracked):
    late = tracked["late"]
    data = download(client)
    client.patch(f"/api/v1/applications/{late.id}/outcome", json={"outcome": "rejected"})
    preview = upload(client, edit(data, {late.public_id: {"Outcome": "Selected"}}))
    (conflict,) = kinds(preview, "conflict")
    r = client.post(f"{X}/imports/{preview['run']['id']}/apply",
                    json={"resolutions": {conflict["id"]: "app"}})  # fmt: skip
    assert r.json()["changes"][0]["resolution"] == "app"
    assert outcome_of(db, late).outcome == Outcome.REJECTED


def test_old_file_does_not_undo_newer_app_changes(client, db, tracked):
    late = tracked["late"]
    old_file = download(client)
    client.patch(f"/api/v1/applications/{late.id}/outcome", json={"outcome": "selected"})
    preview = upload(client, old_file)  # you did not touch the row in Excel
    assert [c for c in preview["changes"] if c["kind"] in ("change", "conflict")] == []
    client.post(f"{X}/imports/{preview['run']['id']}/apply", json={})
    assert outcome_of(db, late).outcome == Outcome.SELECTED


def test_change_in_app_after_upload_is_not_overwritten(client, db, tracked):
    late = tracked["late"]
    preview = upload(client, edit(download(client), {late.public_id: {"Notes": "From Excel"}}))
    client.patch(f"/api/v1/applications/{late.id}/outcome", json={"notes": "Newer, from the app"})
    r = client.post(f"{X}/imports/{preview['run']['id']}/apply", json={}).json()
    assert r["run"]["rows_changed"] == 0
    assert "after you uploaded" in r["changes"][0]["reason"] and not r["changes"][0]["applied"]
    assert outcome_of(db, late).notes == "Newer, from the app"


def test_without_snapshot_compares_with_the_app(client, db, tracked):
    late = tracked["late"]
    data = edit(download(client), {late.public_id: {"Notes": "Edited"}}, drop_snapshot=True)
    preview = upload(client, data)
    assert [c["field"] for c in kinds(preview, "change")] == ["Notes"]


def test_columns_can_be_moved(client, db, tracked):
    """Rows and columns are found by App ID and header name, not by position."""
    late = tracked["late"]
    wb = load_workbook(io.BytesIO(download(client)))
    ws = wb[xb.SHEET]
    ws.insert_cols(1)  # e.g. you added your own column at the front
    ws.cell(row=1, column=1).value = "My Column"
    head = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        if row[head.index(xb.APP_ID)].value == late.public_id:
            row[head.index("Notes")].value = "Moved but found"
    buf = io.BytesIO()
    wb.save(buf)
    preview = upload(client, buf.getvalue())
    assert [c["new_value"] for c in kinds(preview, "change")] == ["Moved but found"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a spreadsheet", "not an .xlsx"),
        (b"PK\x03\x04garbage", "could not be opened"),
    ],
)
def test_bad_files_are_refused(client, data, message):
    r = client.post(f"{X}/upload", files={"file": ("x.xlsx", data, "application/octet-stream")})
    assert r.status_code == 422 and message in r.json()["detail"]


def test_workbook_without_app_ids_is_refused(client, tracked):
    wb = load_workbook(io.BytesIO(download(client)))
    ws = wb[xb.SHEET]
    ws.delete_cols(len(xb.COLUMNS) + 1)
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post(f"{X}/upload", files={"file": ("x.xlsx", buf.getvalue(), "application/x")})
    assert r.status_code == 422 and "App ID" in r.json()["detail"]


def test_cancel_and_history(client, tracked):
    preview = upload(client, edit(download(client), {tracked["late"].public_id: {"Notes": "x"}}))
    r = client.post(f"{X}/imports/{preview['run']['id']}/cancel")
    assert r.json()["run"]["status"] == "failed"
    assert client.post(f"{X}/imports/{preview['run']['id']}/apply", json={}).status_code == 409
    runs = client.get(f"{X}/sync-runs").json()
    assert sorted(r["direction"] for r in runs) == ["export", "import"]


def test_old_preview_expires(client, db, tracked):
    from app.models import ExcelSyncRun

    preview = upload(client, edit(download(client), {tracked["late"].public_id: {"Notes": "x"}}))
    run = db.get(ExcelSyncRun, preview["run"]["id"])
    run.created_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()
    r = client.post(f"{X}/imports/{preview['run']['id']}/apply", json={})
    assert r.status_code == 409 and "more than a day old" in r.json()["detail"]


def test_users_are_isolated(app, client, db, user, tracked):
    alice_file = download(client)
    bob = make_user(db, "bob@example.com")
    bob_client = login(app, bob.email)
    assert sheet_rows(download(bob_client)) == []
    preview = upload(bob_client, edit(alice_file, {tracked["late"].public_id: {"Notes": "bob"}}))
    assert {c["kind"] for c in preview["changes"]} == {"invalid"}  # Alice's ids are unknown
    alice_preview = upload(client, edit(alice_file, {tracked["late"].public_id: {"Notes": "a"}}))
    rid = alice_preview["run"]["id"]
    assert bob_client.post(f"{X}/imports/{rid}/apply", json={}).status_code == 404
    assert bob_client.get(f"{X}/imports/{rid}").status_code == 404
    assert Path(excel_svc.tracker_path(bob.id)).parent != excel_svc.tracker_path(user.id).parent


def test_upload_needs_csrf(client, tracked):
    data = download(client)
    del client.headers["X-CSRF-Token"]
    r = client.post(f"{X}/upload", files={"file": ("x.xlsx", data, "application/x")})
    assert r.status_code == 403
