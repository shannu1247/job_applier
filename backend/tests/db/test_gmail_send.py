"""Phase 8: Gmail connect (OAuth + PKCE) and approve-and-send, with Google mocked.

Covers the plan's cases: success, failure, timeout (unclear), duplicate, plus the
idempotency key, the approval checks, token refresh, disconnect and user isolation.
"""

import base64
import email as email_lib
import hashlib
import logging
from datetime import UTC, datetime, timedelta
from email import policy
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.crypto import encrypt
from app.integrations import google
from app.integrations.google import GMAIL_SEND_SCOPE, GoogleAuthError, SendError, TokenSet
from app.models import Application, ApplicationEvent, Email, OAuthConnection
from app.models.enums import AttemptStatus, EmailStatus, PipelineStatus
from app.services import gmail as gmail_svc
from tests.db.conftest import login, make_user
from tests.db.test_emails_api import D, draft, llm, me  # noqa: F401 (fixtures)
from tests.db.test_matching import add_resume, analyzed_job

G = "/api/v1/integrations/google"


# ------------------------------------------------------------------ fakes


class FakeGmail:
    """Stands in for google.send_raw. `mode`: ok | refused | unknown | crash."""

    def __init__(self):
        self.mode = "ok"
        self.calls: list[tuple[str, bytes]] = []
        self.threads: list[str | None] = []

    def __call__(self, token: str, mime: bytes, thread_id: str | None = None):
        self.calls.append((token, mime))
        self.threads.append(thread_id)
        if self.mode == "refused":
            raise SendError("Gmail refused the email (400: Invalid To header)", unknown=False,
                            status=400)  # fmt: skip
        if self.mode == "unknown":
            raise SendError("No answer from Gmail; check your Sent folder", unknown=True)
        if self.mode == "crash":
            raise RuntimeError("boom")
        return f"msg{len(self.calls)}", "thread1"

    def last(self):
        return email_lib.message_from_bytes(self.calls[-1][1], policy=policy.default)


@pytest.fixture
def gmail(monkeypatch):
    fake = FakeGmail()
    monkeypatch.setattr(google, "send_raw", fake)
    return fake


@pytest.fixture
def revoked(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(google, "revoke", lambda t: calls.append(t) or True)
    return calls


def connect_directly(db, user, expires_in=timedelta(hours=1), scopes=GMAIL_SEND_SCOPE):
    conn = OAuthConnection(
        user_id=user.id, provider="google", account_email="ada@gmail.com",
        scopes=f"email openid {scopes}", access_token_enc=encrypt("ya29.current"),
        refresh_token_enc=encrypt("1//refresh"), expires_at=datetime.now(UTC) + expires_in,
    )  # fmt: skip
    db.add(conn)
    db.commit()
    return conn


@pytest.fixture
def connected(db, user):
    return connect_directly(db, user)


@pytest.fixture
def resume(db, user):
    r = add_resume(db, user, "Backend", ["Python", "FastAPI", "PostgreSQL"], default=True)
    path = Path(get_settings().storage_dir) / r.storage_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"Backend")  # add_resume's sha256 is of the label
    return r


@pytest.fixture
def ready(client, me, llm, resume, connected, gmail):  # noqa: F811
    """A connected user with a passing draft for an analyzed job."""
    job = analyzed_job(client)
    return draft(client, job["id"])


def send(client, email_id, key="key-00000001"):
    return client.post(f"{D}/{email_id}/approve-and-send", headers={"Idempotency-Key": key})


def application(db, job_id):
    db.expire_all()
    return db.scalar(select(Application).where(Application.job_id == job_id))


# ------------------------------------------------------------------ connect


def _tokens(scopes=("openid", "email", GMAIL_SEND_SCOPE), refresh="1//new-refresh"):
    return TokenSet(access_token="ya29.new", refresh_token=refresh, scopes=list(scopes),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                    account_email="ada@gmail.com")  # fmt: skip


def start(client) -> dict:
    r = client.get(f"{G}/connect")
    assert r.status_code == 200, r.text
    assert gmail_svc.STATE_COOKIE in r.cookies
    return {k: v[0] for k, v in parse_qs(urlparse(r.json()["url"]).query).items()}


def test_connect_flow_saves_encrypted_tokens(client, db, user, monkeypatch):
    seen = {}

    def exchange(code, verifier):
        seen.update(code=code, verifier=verifier)
        return _tokens()

    monkeypatch.setattr(google, "exchange_code", exchange)
    assert client.get(f"{G}/status").json()["connected"] is False
    q = start(client)
    r = client.get(f"{G}/callback", params={"code": "abc", "state": q["state"]},
                   follow_redirects=False)  # fmt: skip
    assert r.status_code == 303
    assert r.headers["location"] == "http://localhost:5173/settings?gmail=connected"
    # PKCE: the verifier sent to Google matches the challenge in the consent URL.
    challenge = base64.urlsafe_b64encode(hashlib.sha256(seen["verifier"].encode()).digest())
    assert challenge.rstrip(b"=").decode() == q["code_challenge"] and seen["code"] == "abc"

    st = client.get(f"{G}/status").json()
    assert st["connected"] and st["can_send"] and st["account_email"] == "ada@gmail.com"
    conn = db.scalar(select(OAuthConnection).where(OAuthConnection.user_id == user.id))
    assert "ya29" not in conn.access_token_enc and "1//" not in conn.refresh_token_enc


@pytest.mark.parametrize(
    ("params", "reason"),
    [
        ({"code": "abc", "state": "forged"}, "expired or was not started here"),
        ({"error": "access_denied", "state": "x"}, "cancelled"),
    ],
)
def test_callback_refuses_bad_state_or_cancel(client, db, user, monkeypatch, params, reason):
    monkeypatch.setattr(google, "exchange_code", lambda c, v: pytest.fail("must not exchange"))
    start(client)
    r = client.get(f"{G}/callback", params=params, follow_redirects=False)
    assert r.status_code == 303 and "gmail=error" in r.headers["location"]
    assert reason.split()[0] in parse_qs(urlparse(r.headers["location"]).query)["reason"][0]
    assert client.get(f"{G}/status").json()["connected"] is False


def test_callback_without_cookie_or_from_another_user(app, client, db, monkeypatch):
    monkeypatch.setattr(google, "exchange_code", lambda c, v: pytest.fail("must not exchange"))
    q = start(client)
    alice_cookie = client.cookies.get(gmail_svc.STATE_COOKIE)
    # Same state, but the browser lost the cookie.
    client.cookies.delete(gmail_svc.STATE_COOKIE)
    r = client.get(f"{G}/callback", params={"code": "c", "state": q["state"]},
                   follow_redirects=False)  # fmt: skip
    assert "gmail=error" in r.headers["location"]
    # Bob replays Alice's cookie and state in his own session.
    make_user(db, "bob@example.com")
    bob = login(app, "bob@example.com")
    bob.cookies.set(gmail_svc.STATE_COOKIE, alice_cookie)
    r = bob.get(f"{G}/callback", params={"code": "c", "state": q["state"]},
                follow_redirects=False)  # fmt: skip
    assert "gmail=error" in r.headers["location"]


def test_callback_when_logged_out(app):
    from fastapi.testclient import TestClient

    r = TestClient(app).get(f"{G}/callback", params={"code": "c", "state": "s"},
                            follow_redirects=False)  # fmt: skip
    assert r.status_code == 303 and "Log+in" in r.headers["location"]


def test_send_permission_unticked_is_refused(client, monkeypatch, revoked):
    monkeypatch.setattr(google, "exchange_code", lambda c, v: _tokens(scopes=("openid", "email")))
    q = start(client)
    r = client.get(f"{G}/callback", params={"code": "c", "state": q["state"]},
                   follow_redirects=False)  # fmt: skip
    assert "Permission+to+send" in r.headers["location"]
    assert revoked == ["1//new-refresh"]  # the half grant is given back
    assert client.get(f"{G}/status").json()["connected"] is False


def test_disconnect_revokes_and_deletes_tokens(client, db, connected, revoked):
    r = client.post(f"{G}/disconnect")
    assert r.status_code == 200 and r.json() == {"revoked_at_google": True}
    assert revoked == ["1//refresh"]
    db.refresh(connected)
    assert connected.refresh_token_enc is None and connected.access_token_enc is None
    assert connected.revoked_at is not None
    assert client.get(f"{G}/status").json()["connected"] is False


def test_connect_needs_csrf_free_get_but_disconnect_needs_csrf(client, connected):
    del client.headers["X-CSRF-Token"]
    assert client.post(f"{G}/disconnect").status_code == 403


# ------------------------------------------------------------------ send: success


def test_send_success_records_proof_and_application(client, db, ready, gmail):
    r = send(client, ready["id"])
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["status"] == "sent" and e["sent_at"] and e["sent_from"] == "ada@gmail.com"
    assert e["application_id"] and e["error"] is None

    row = db.get(Email, ready["id"])
    db.refresh(row)
    assert (row.gmail_message_id, row.gmail_thread_id) == ("msg1", "thread1")
    assert row.rfc_message_id.endswith("@gmail.com>")

    app_ = application(db, ready["job_id"])
    assert app_.email_sent and app_.pipeline_status == PipelineStatus.EMAIL_SENT
    assert app_.resume_filename == "Backend.pdf" and app_.date_applied is not None
    events = db.scalars(select(ApplicationEvent.type).where(
        ApplicationEvent.application_id == app_.id)).all()  # fmt: skip
    assert events == ["created", "email_sent"]

    # What Gmail received: checked text + signature, our Message-ID, the resume.
    token, _ = gmail.calls[0]
    m = gmail.last()
    assert token == "ya29.current"
    assert m["To"] == "hr@nimbus.example" and m["From"] == "Ada Lovelace <ada@gmail.com>"
    assert m["Subject"] == ready["subject"] and m["Message-ID"] == row.rfc_message_id
    body = m.get_body(("plain",)).get_content()
    assert body.startswith(ready["message"]) and body.rstrip().endswith("github.com/adalove")
    (att,) = list(m.iter_attachments())
    assert att.get_filename() == "Backend.pdf" and att.get_content() == b"Backend"


def test_same_key_twice_sends_once(client, ready, gmail):
    a = send(client, ready["id"], "double-click-1")
    b = send(client, ready["id"], "double-click-1")
    assert a.status_code == b.status_code == 200
    assert a.json()["status"] == b.json()["status"] == "sent"
    assert len(gmail.calls) == 1


def test_sent_email_cannot_be_sent_edited_or_deleted_again(client, ready, gmail):
    assert send(client, ready["id"]).json()["status"] == "sent"
    r = send(client, ready["id"], "another-key-1")
    assert r.status_code == 409 and "already sent" in r.json()["detail"]
    assert client.patch(f"{D}/{ready['id']}", json={"subject": "New"}).status_code == 409
    assert client.delete(f"{D}/{ready['id']}").status_code == 409
    assert client.delete(f"/api/v1/jobs/{ready['job_id']}").status_code == 409
    assert len(gmail.calls) == 1


def test_duplicate_recipient_for_same_job_is_blocked(client, ready, gmail):
    assert send(client, ready["id"]).json()["status"] == "sent"
    again = draft(client, ready["job_id"])  # same job, same recipient (other case)
    client.patch(f"{D}/{again['id']}", json={"to_email": "HR@Nimbus.Example"})
    r = send(client, again["id"], "second-key-1")
    assert r.status_code == 409 and "already sent" in r.json()["detail"]
    assert len(gmail.calls) == 1
    # A different person at the same company is fine, and reuses the application.
    other = draft(client, ready["job_id"], to_email="cto@nimbus.example")
    assert send(client, other["id"], "third-key-01").json()["status"] == "sent"
    assert len(gmail.calls) == 2
    assert other["id"] != ready["id"]


# ------------------------------------------------------------------ send: failures


def test_refused_send_is_failed_not_sent_and_can_be_retried(client, db, ready, gmail):
    gmail.mode = "refused"
    e = send(client, ready["id"]).json()
    assert e["status"] == "failed" and "Invalid To header" in e["error"]
    app_ = application(db, ready["job_id"])
    assert not app_.email_sent and app_.attempt_status == AttemptStatus.FAILED
    assert app_.pipeline_status == PipelineStatus.INTERESTED

    # Fix and retry with a new key (a new click).
    edited = client.patch(f"{D}/{ready['id']}", json={"to_email": "jobs@nimbus.example"}).json()
    assert edited["status"] == "draft" and edited["error"] is None
    gmail.mode = "ok"
    assert send(client, ready["id"], "retry-key-01").json()["status"] == "sent"
    app_ = application(db, ready["job_id"])
    assert app_.email_sent and app_.attempt_status == AttemptStatus.NONE


def test_unclear_send_needs_your_check_and_is_never_retried(client, db, ready, gmail):
    gmail.mode = "unknown"
    e = send(client, ready["id"]).json()
    assert e["status"] == "needs_check" and "Sent folder" in e["error"]
    app_ = application(db, ready["job_id"])
    assert not app_.email_sent and app_.attempt_status == AttemptStatus.NEEDS_CHECK

    gmail.mode = "ok"
    r = send(client, ready["id"], "new-click-01")
    assert r.status_code == 409 and "Sent folder" in r.json()["detail"]
    assert len(gmail.calls) == 1  # never sent again by itself

    # You looked: it is not there -> failed -> you may send again.
    r = client.post(f"/api/v1/emails/{ready['id']}/resolve", json={"was_sent": False})
    assert r.json()["status"] == "failed"
    assert send(client, ready["id"], "new-click-02").json()["status"] == "sent"
    assert len(gmail.calls) == 2


def test_unclear_send_confirmed_by_you(client, db, ready, gmail):
    gmail.mode = "unknown"
    send(client, ready["id"])
    r = client.post(f"/api/v1/emails/{ready['id']}/resolve", json={"was_sent": True})
    e = r.json()
    assert e["status"] == "sent" and e["confirmed_by_user"] and e["sent_at"]
    app_ = application(db, ready["job_id"])
    assert app_.email_sent and app_.pipeline_status == PipelineStatus.EMAIL_SENT
    ev = db.scalars(select(ApplicationEvent).where(
        ApplicationEvent.application_id == app_.id,
        ApplicationEvent.type == "email_sent")).one()  # fmt: skip
    assert ev.actor.value == "user" and ev.payload["confirmation"] == "user_confirmed"
    # Resolving twice is refused.
    assert client.post(f"/api/v1/emails/{ready['id']}/resolve",
                       json={"was_sent": False}).status_code == 409  # fmt: skip


def test_crash_during_send_is_treated_as_unclear(client, ready, gmail):
    gmail.mode = "crash"
    assert send(client, ready["id"]).json()["status"] == "needs_check"


def test_stale_sending_becomes_needs_check(client, db, ready):
    row = db.get(Email, ready["id"])
    row.status = EmailStatus.SENDING
    row.approved_at = datetime.now(UTC) - timedelta(minutes=10)
    db.commit()
    got = client.get(f"/api/v1/emails/{ready['id']}").json()
    assert got["status"] == "needs_check" and "stopped while sending" in got["error"]


# ------------------------------------------------------------------ send: preconditions


@pytest.mark.parametrize("headers", [{}, {"Idempotency-Key": "short"},
                                     {"Idempotency-Key": "bad key with spaces"}])  # fmt: skip
def test_idempotency_key_is_required(client, ready, gmail, headers):
    r = client.post(f"{D}/{ready['id']}/approve-and-send", headers=headers)
    assert r.status_code == 400 and "Idempotency-Key" in r.json()["detail"]
    assert gmail.calls == []


def test_needs_gmail_connection(client, me, llm, resume, gmail):  # noqa: F811
    d = draft(client, analyzed_job(client)["id"])
    r = send(client, d["id"])
    assert r.status_code == 409 and "Connect Gmail" in r.json()["detail"]
    assert gmail.calls == [] and client.get(f"{D}/{d['id']}").json()["status"] == "draft"


def test_failed_checks_block_sending(client, ready, gmail):
    client.patch(f"{D}/{ready['id']}", json={"message": "Hi,\n\nToo short to send.\n\nThanks,"})
    r = send(client, ready["id"])
    assert r.status_code == 409 and "Fix these checks" in r.json()["detail"]
    assert r.json()["failed_checks"] == ["length"]
    assert gmail.calls == []


def test_deleted_resume_blocks_sending(client, db, ready, resume, gmail):
    assert client.delete(f"/api/v1/resumes/{resume.id}").status_code == 204
    r = send(client, ready["id"])
    assert r.status_code == 409 and "resume" in r.json()["detail"]
    assert gmail.calls == []


def test_expired_token_is_refreshed_first(client, db, user, ready, connected, gmail, monkeypatch):
    connected.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    monkeypatch.setattr(google, "refresh_access_token", lambda rt: _tokens(refresh=None))
    assert send(client, ready["id"]).json()["status"] == "sent"
    assert gmail.calls[0][0] == "ya29.new"
    db.refresh(connected)
    assert connected.refresh_token_enc  # kept: Google sends no new refresh token


def test_revoked_access_asks_to_reconnect(client, db, ready, connected, gmail, monkeypatch):
    connected.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    def refused(rt):
        raise GoogleAuthError("refused", reason="invalid_grant")

    monkeypatch.setattr(google, "refresh_access_token", refused)
    r = send(client, ready["id"])
    assert r.status_code == 409 and "Connect Gmail again" in r.json()["detail"]
    assert client.get(f"{G}/status").json()["connected"] is False
    assert client.get(f"{D}/{ready['id']}").json()["status"] == "draft"
    assert gmail.calls == []


def test_other_user_cannot_send_or_resolve(app, db, ready, gmail):
    bob_user = make_user(db, "bob@example.com")
    connect_directly(db, bob_user)  # even with his own Gmail connected
    bob = login(app, "bob@example.com")
    assert send(bob, ready["id"]).status_code == 404
    r = bob.post(f"/api/v1/emails/{ready['id']}/resolve", json={"was_sent": True})
    assert r.status_code == 404
    assert gmail.calls == []


def test_history_filters_by_status(client, ready, gmail):
    send(client, ready["id"])
    sent = client.get("/api/v1/emails", params={"status": ["sent"]}).json()
    assert [e["id"] for e in sent] == [ready["id"]]
    assert client.get("/api/v1/emails", params={"status": ["draft"]}).json() == []


def test_logs_hold_no_email_text_or_tokens(client, ready, gmail, caplog):
    caplog.set_level(logging.DEBUG)
    send(client, ready["id"])
    text = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert "ya29" not in text and "1//refresh" not in text
    assert ready["subject"] not in text and "Nimbus Labs team" not in text
    assert "hr@nimbus.example" not in text
