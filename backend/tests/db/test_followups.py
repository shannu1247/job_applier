"""Phase 11: follow-ups (candidates, schedule, draft, threaded send), with Gmail mocked."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.email_rules import FOLLOWUP_MAX_WORDS, FOLLOWUP_MIN_WORDS, count_words, find_banned
from app.models import ApplicationEvent, Email, Job
from app.services import followups as svc
from tests.db.test_emails_api import D, llm, me  # noqa: F401 (fixtures)
from tests.db.test_gmail_send import (  # noqa: F401 (fixtures)
    application,
    connected,
    gmail,
    ready,
    resume,
    send,
)

F = "/api/v1/followups"


def backdate(db, email_id, days):
    when = datetime.now(UTC) - timedelta(days=days)
    db.execute(Email.__table__.update().where(Email.id == email_id).values(sent_at=when))
    db.commit()


@pytest.fixture
def sent(client, db, ready, gmail):  # noqa: F811
    r = send(client, ready["id"])
    assert r.json()["status"] == "sent", r.text
    backdate(db, ready["id"], 8)
    return r.json()


def schedule(client, app_id, days=7):
    return client.post(F, json={"application_id": app_id, "interval_days": days})


def test_candidate_schedule_draft_and_threaded_send(client, db, sent, gmail):  # noqa: F811
    cands = client.get(f"{F}/candidates").json()
    assert len(cands) == 1
    c = cands[0]
    assert c["days_since"] == 8 and c["followups_sent"] == 0
    assert c["to_email"] == "hr@nimbus.example"
    assert client.get(f"{F}/candidates", params={"min_days": 10}).json() == []

    r = schedule(client, c["application_id"])
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["status"] == "scheduled" and f["due"] is True  # 8 days ago + 7 days = due now
    assert schedule(client, c["application_id"]).status_code == 409
    assert client.get(f"{F}/candidates").json() == []

    d = client.post(f"{F}/{f['id']}/draft").json()
    assert d["kind"] == "followup" and d["status"] == "draft"
    assert d["subject"] == "Re: " + sent["subject"]
    assert d["resume"] is None  # no attachment on a follow-up
    assert d["signature"] == sent["signature"]
    assert all(ch["ok"] for ch in d["checks"]), d["checks"]
    assert "Backend" in d["message"]  # role from the job, not made up
    assert client.post(f"{F}/{f['id']}/draft").json()["id"] == d["id"]  # same draft again

    r = send(client, d["id"], key="key-followup-1")
    assert r.json()["status"] == "sent", r.text
    assert gmail.threads[-1] == "thread1"  # same Gmail conversation
    msg = gmail.last()
    assert msg["In-Reply-To"] == db.get(Email, sent["id"]).rfc_message_id
    assert msg["References"] == msg["In-Reply-To"]
    assert msg.get_content_type() == "text/plain"  # no attachment

    listed = client.get(F).json()
    assert listed[0]["status"] == "sent" and listed[0]["email_status"] == "sent"
    app = application(db, sent["job_id"])
    assert app.email_sent
    types = [e.type for e in db.scalars(select(ApplicationEvent)
             .where(ApplicationEvent.application_id == app.id))]  # fmt: skip
    assert "followup_scheduled" in types and "followup_sent" in types


def test_at_most_two_followups(client, db, sent, gmail):  # noqa: F811
    app_id = client.get(f"{F}/candidates").json()[0]["application_id"]
    for i in (1, 2):
        f = schedule(client, app_id).json()
        d = client.post(f"{F}/{f['id']}/draft").json()
        if i == 2:
            assert "once more" in d["message"]  # second one is shorter
        assert send(client, d["id"], key=f"key-follow-{i}").json()["status"] == "sent"
        backdate(db, d["id"], 8)
    assert client.get(f"{F}/candidates", params={"min_days": 0}).json() == []
    r = schedule(client, app_id)
    assert r.status_code == 409 and "2 follow-ups" in r.json()["detail"]
    refs = gmail.last()["References"].split()
    assert len(refs) == 2  # first email + first follow-up


def test_no_followup_after_recruiter_replied(client, db, sent, gmail):  # noqa: F811
    app_id = client.get(f"{F}/candidates").json()[0]["application_id"]
    f = schedule(client, app_id).json()
    d = client.post(f"{F}/{f['id']}/draft").json()
    r = client.patch(f"/api/v1/applications/{app_id}/outcome",
                     json={"outcome": "recruiter_replied"})  # fmt: skip
    assert r.status_code == 200, r.text
    r = send(client, d["id"], key="key-after-reply")
    assert r.status_code == 409 and "already answered" in r.json()["detail"]
    assert len(gmail.calls) == 1  # only the first email ever went out
    assert client.get(f"{F}/candidates", params={"min_days": 0}).json() == []


def test_cancel_removes_draft(client, db, sent):
    app_id = client.get(f"{F}/candidates").json()[0]["application_id"]
    f = schedule(client, app_id).json()
    d = client.post(f"{F}/{f['id']}/draft").json()
    body = client.post(f"{F}/{f['id']}/cancel").json()
    assert body["status"] == "cancelled" and body["followup_email_id"] is None
    assert db.get(Email, d["id"]) is None
    assert len(client.get(f"{F}/candidates").json()) == 1  # can plan again


def test_followup_cannot_be_regenerated_but_can_be_edited(client, sent):
    app_id = client.get(f"{F}/candidates").json()[0]["application_id"]
    f = schedule(client, app_id).json()
    d = client.post(f"{F}/{f['id']}/draft").json()
    assert client.post(f"{D}/{d['id']}/regenerate", json={}).status_code == 409
    r = client.patch(f"{D}/{d['id']}", json={"message": "Hi,\n\nAny news?\n\nRegards,"})
    length = next(c for c in r.json()["checks"] if c["key"] == "length")
    assert not length["ok"] and f"{FOLLOWUP_MIN_WORDS}–{FOLLOWUP_MAX_WORDS}" in length["message"]


def test_schedule_needs_a_sent_email(client, me, llm, db):  # noqa: F811
    from tests.db.conftest import new_application, new_job

    job = new_job(client)
    app = new_application(client, job["id"])
    r = schedule(client, app["id"])
    assert r.status_code == 409 and "were sent" in r.json()["detail"]


def test_other_user_cannot_touch(client, other_client, sent):
    app_id = client.get(f"{F}/candidates").json()[0]["application_id"]
    f = schedule(client, app_id).json()
    assert other_client.get(f"{F}/candidates").json() == []
    assert other_client.get(F).json() == []
    assert schedule(other_client, app_id).status_code == 404
    assert other_client.post(f"{F}/{f['id']}/draft").status_code == 404
    assert other_client.post(f"{F}/{f['id']}/cancel").status_code == 404


def test_templates_pass_the_rules():
    job = Job(company_name="Nimbus Labs", title="Backend Intern", recruiter_name="Priya Rao")
    sent_on = datetime(2026, 12, 3, tzinfo=UTC)
    for n in (1, 2):
        text = svc.template(job, sent_on, n)
        assert text.startswith("Hi Priya,")
        assert FOLLOWUP_MIN_WORDS <= count_words(text) <= FOLLOWUP_MAX_WORDS
        assert find_banned(text) == []
    assert "3 December" in svc.template(job, sent_on, 1)
    assert svc.template(Job(company_name="Acme", title="X"), sent_on, 1).startswith("Hi Acme team,")
    assert svc._subject("Re: hello") == "Re: hello" and svc._subject("hello") == "Re: hello"
