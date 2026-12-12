"""Phase 9: website applications through the browser helper, with the helper mocked.

The helper itself (Playwright) is tested in browser_worker/tests. Here we check the
app's side: approval before submit, submit pressed once, honest results, manual sites,
helper down, timeouts recorded as "check", user isolation.
"""

import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.integrations import browser_worker as worker
from app.models import Application, AutomationRun
from app.models.enums import AttemptStatus, AutomationStatus, SubmissionConfirmation
from app.services import automation as svc
from tests.db.conftest import new_job
from tests.db.test_matching import add_resume

A = "/api/v1/automation"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def field(fid, label, value="", required=True, filled=True, source="profile"):
    return {"id": fid, "type": "text", "label": label, "name": fid, "html_id": "",
            "required": required, "options": [], "value": value, "profile_key": None,
            "source": source, "note": "", "filled": filled}  # fmt: skip


class FakeWorker:
    """Stands in for the helper. `submit_mode`: submitted | unconfirmed | failed | timeout."""

    def __init__(self):
        self.started: list[dict] = []
        self.updates: list[dict] = []
        self.submits = 0
        self.closed: list[str] = []
        self.submit_mode = "submitted"
        self.start_error: Exception | None = None
        self.fields = [field("f1", "First name", "Ada"), field("f2", "Email", "ada@x.com")]

    def state(self, status="awaiting_approval", **extra):
        return {"session_id": "sess-1", "adapter": "greenhouse", "status": status,
                "message": "Filled. Check every field.", "url": "https://x", "page_title": "Apply",
                "fields": self.fields, "screenshot_b64": PNG, **extra}  # fmt: skip

    def start(self, url, profile, resume):
        if self.start_error:
            raise self.start_error
        self.started.append({"url": url, "profile": profile, "resume": resume})
        return self.state()

    def get(self, sid):
        return self.state()

    def update(self, sid, values):
        self.updates.append(values)
        for f in self.fields:
            if f["id"] in values:
                f["value"], f["filled"], f["source"] = values[f["id"]], True, "you"
        return self.state()

    def submit(self, sid):
        self.submits += 1
        if self.submit_mode == "timeout":
            raise worker.WorkerTimeoutError("The browser helper took too long to answer.")
        if self.submit_mode == "submitted":
            return self.state("submitted", result="submitted",
                              evidence="Thank you for applying", errors=[])  # fmt: skip
        if self.submit_mode == "failed":
            return self.state("failed", result="failed", evidence=None,
                              errors=["Email: Please fill out this field."])  # fmt: skip
        return self.state("unconfirmed", result="unconfirmed", evidence=None, errors=[])

    def close(self, sid):
        self.closed.append(sid)

    def health(self):
        return {"status": "ok", "headless": False}


@pytest.fixture
def fake(monkeypatch):
    f = FakeWorker()
    for name in ("start", "get", "update", "submit", "close", "health"):
        monkeypatch.setattr(worker, name, getattr(f, name))
    return f


@pytest.fixture
def job(client):
    return new_job(client)


@pytest.fixture
def profile(client):
    r = client.put("/api/v1/profile", json={"full_name": "Ada King Lovelace",
                   "email": "ada@example.com", "phone": "+91 98765 43210",
                   "location": "Pune, India", "github_url": "https://github.com/adalove"})  # fmt: skip
    assert r.status_code == 200, r.text


def start(client, job, **body):
    return client.post(f"{A}/runs", json={"job_id": job["id"], **body})


def started(client, job):
    r = start(client, job)
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ start


def test_start_fills_and_waits_for_approval(client, db, user, job, profile, fake):
    res = add_resume(db, user, "main", ["Python"], default=True)
    path = Path(get_settings().storage_dir) / res.storage_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 fake")

    run = started(client, job)
    assert run["status"] == "awaiting_approval"
    assert run["adapter"] == "greenhouse"
    assert run["company"] == "Acme Inc." and run["app_public_id"].startswith("APP-")
    assert [f["label"] for f in run["fields"]] == ["First name", "Email"]
    assert run["has_screenshot"] and not run["submitted"]

    sent = fake.started[0]
    assert sent["url"] == job["application_url"]
    assert sent["profile"]["first_name"] == "Ada King"
    assert sent["profile"]["last_name"] == "Lovelace"
    assert sent["profile"]["city"] == "Pune"
    assert base64.b64decode(sent["resume"]["content_b64"]) == b"%PDF-1.4 fake"
    assert fake.submits == 0  # nothing is submitted without approval

    app = db.scalar(select(Application).where(Application.id == run["application_id"]))
    assert app.method == "website" and not app.submitted

    shot = client.get(f"{A}/runs/{run['id']}/screenshot")
    assert shot.status_code == 200 and shot.content.startswith(b"\x89PNG")


def test_start_uses_given_url(client, job, fake):
    r = start(client, job, url="https://jobs.lever.co/acme/abc")
    assert r.status_code == 201
    assert fake.started[0]["url"] == "https://jobs.lever.co/acme/abc"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123",
        "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1",
    ],
)
def test_linkedin_and_workday_are_manual(client, job, fake, url):
    run = start(client, job, url=url).json()
    assert run["status"] == "manual"
    assert fake.started == []  # the helper is never asked to fill these


def test_job_without_link(client, fake):
    job = new_job(client, application_url=None, company_name="NoLink")
    r = start(client, job)
    assert r.status_code == 409
    assert "application link" in r.json()["detail"]


def test_helper_not_running(client, db, job, fake):
    fake.start_error = worker.WorkerUnavailableError("The browser helper is not running.")
    r = start(client, job)
    assert r.status_code == 503
    assert "not running" in r.json()["detail"]
    run = db.scalar(select(AutomationRun))
    assert run.status == AutomationStatus.FAILED


def test_another_session_open(client, job, fake):
    fake.start_error = worker.WorkerError("Another application is open in the browser.", 409)
    r = start(client, job)
    assert r.status_code == 409


def test_unsupported_site_from_helper_is_manual(client, job, fake):
    fake.start_error = worker.WorkerError("This site is not supported.", 422)
    run = start(client, job).json()
    assert run["status"] == "manual" and "not supported" in run["message"]


def test_already_submitted_application(client, db, job, fake):
    run = started(client, job)
    assert client.post(f"{A}/runs/{run['id']}/approve-submit").json()["status"] == "submitted"
    r = start(client, job)
    assert r.status_code == 409 and "already" in r.json()["detail"]


# ------------------------------------------------------------------ review + submit


def test_edit_fields_then_submit_once(client, db, job, fake):
    fake.fields.append(field("f3", "Why us?", required=True, filled=False, source="needs_you"))
    run = started(client, job)

    r = client.post(f"{A}/runs/{run['id']}/approve-submit")
    assert r.status_code == 409 and "Why us?" in r.json()["detail"]
    assert fake.submits == 0

    r = client.patch(f"{A}/runs/{run['id']}/fields", json={"values": {"f3": "I like it"}})
    assert r.status_code == 200
    assert fake.updates == [{"f3": "I like it"}]

    r = client.post(f"{A}/runs/{run['id']}/approve-submit")
    body = r.json()
    assert body["status"] == "submitted" and body["submitted"]
    assert body["evidence"] == "Thank you for applying"

    app = db.get(Application, body["application_id"])
    db.refresh(app)
    assert app.submitted and app.submission_confirmation == SubmissionConfirmation.SITE_SIGNAL

    again = client.post(f"{A}/runs/{run['id']}/approve-submit")
    assert again.status_code == 409
    assert fake.submits == 1  # never pressed twice

    r = client.patch(f"{A}/runs/{run['id']}/fields", json={"values": {"f1": "x"}})
    assert r.status_code == 409


def test_unconfirmed_then_user_confirms(client, db, job, fake):
    fake.submit_mode = "unconfirmed"
    run = started(client, job)
    body = client.post(f"{A}/runs/{run['id']}/approve-submit").json()
    assert body["status"] == "unconfirmed" and not body["submitted"]
    app = db.get(Application, body["application_id"])
    db.refresh(app)
    assert not app.submitted and app.attempt_status == AttemptStatus.UNCONFIRMED

    body = client.post(f"{A}/runs/{run['id']}/confirm-submitted").json()
    assert body["status"] == "submitted" and body["submitted"]
    db.refresh(app)
    assert app.submission_confirmation == SubmissionConfirmation.USER_CONFIRMED
    assert fake.closed == ["sess-1"]


def test_failed_submit_records_errors(client, db, job, fake):
    fake.submit_mode = "failed"
    run = started(client, job)
    body = client.post(f"{A}/runs/{run['id']}/approve-submit").json()
    assert body["status"] == "failed"
    assert "Please fill out" in body["error"]
    app = db.get(Application, body["application_id"])
    db.refresh(app)
    assert not app.submitted and app.attempt_status == AttemptStatus.FAILED


def test_timeout_needs_check_never_retried(client, db, job, fake):
    fake.submit_mode = "timeout"
    run = started(client, job)
    body = client.post(f"{A}/runs/{run['id']}/approve-submit").json()
    assert body["status"] == "unconfirmed"
    app = db.get(Application, body["application_id"])
    db.refresh(app)
    assert app.attempt_status == AttemptStatus.NEEDS_CHECK and not app.submitted
    assert client.post(f"{A}/runs/{run['id']}/approve-submit").status_code == 409
    assert fake.submits == 1

    body = client.post(f"{A}/runs/{run['id']}/not-submitted").json()
    assert body["status"] == "failed"
    db.refresh(app)
    assert app.attempt_status == AttemptStatus.FAILED and not app.submitted


def test_manual_run_can_be_confirmed(client, db, job, fake):
    run = start(client, job, url="https://www.linkedin.com/jobs/view/1").json()
    body = client.post(f"{A}/runs/{run['id']}/confirm-submitted").json()
    assert body["submitted"]


def test_cancel_closes_browser(client, job, fake):
    run = started(client, job)
    body = client.post(f"{A}/runs/{run['id']}/cancel").json()
    assert body["status"] == "cancelled"
    assert fake.closed == ["sess-1"]
    assert client.post(f"{A}/runs/{run['id']}/approve-submit").status_code == 409


def test_stale_submitting_becomes_check(client, db, job, fake):
    run = started(client, job)
    r = db.get(AutomationRun, run["id"])
    r.status = AutomationStatus.SUBMITTING
    r.submit_pressed_at = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    runs = client.get(f"{A}/runs").json()
    assert runs[0]["status"] == "unconfirmed"
    app = db.get(Application, run["application_id"])
    db.refresh(app)
    assert app.attempt_status == AttemptStatus.NEEDS_CHECK


def test_other_user_cannot_see_or_act(client, other_client, job, fake):
    run = started(client, job)
    assert other_client.get(f"{A}/runs/{run['id']}").status_code == 404
    assert other_client.post(f"{A}/runs/{run['id']}/approve-submit").status_code == 404
    assert other_client.get(f"{A}/runs/{run['id']}/screenshot").status_code == 404
    assert other_client.get(f"{A}/runs").json() == []
    assert fake.submits == 0


def test_helper_status(client, fake, monkeypatch):
    assert client.get(f"{A}/helper").json()["reachable"] is True

    def down():
        raise worker.WorkerUnavailableError("not running")

    monkeypatch.setattr(worker, "health", down)
    body = client.get(f"{A}/helper").json()
    assert body == {"configured": True, "reachable": False, "headless": None,
                    "detail": "not running"}  # fmt: skip


def test_client_needs_token(monkeypatch):
    monkeypatch.setattr(get_settings(), "browser_worker_token", None)
    with pytest.raises(worker.WorkerNotConfiguredError):
        worker.get("x")


def test_split_name():
    assert svc._split_name("Ada") == ("Ada", None)
    assert svc._split_name("  ") == (None, None)
    assert svc._split_name("Mary Ann Smith") == ("Mary Ann", "Smith")
