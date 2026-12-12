"""Cold email drafts API: create, read, edit (re-checked), regenerate, delete, isolation."""

import pytest
from sqlalchemy import select

from app.llm.base import LLMBusyError, LLMResult, get_llm
from app.models import Email, EmailAttachment
from app.models.enums import EmailStatus
from tests.db.conftest import new_job
from tests.db.test_matching import add_resume, analyzed_job

D = "/api/v1/emails/drafts"

BODY = (
    "I'm Ada, a B.Tech Computer Science student, writing about the Backend Intern role at "
    "Nimbus Labs.\n\nI have built APIs with Python and FastAPI, and I keep application data "
    "in PostgreSQL. That matches the backend work in your post.\n\nCould we have a "
    "short call this week, or could you pass my resume to the team? It is attached to this email "
    "for your review."
)


class FakeLLM:
    name = "fake"
    model = "fake-model"

    def __init__(self, body: str = BODY):
        self.body = body
        self.calls = 0

    def complete_structured(self, *, system, user, schema, prompt_version):
        self.calls += 1
        value = schema.model_validate({"subject": "Backend Intern: FastAPI and PostgreSQL",
                                       "greeting": "Hi Nimbus Labs team,", "body": self.body,
                                       "sign_off": "Thanks,"})  # fmt: skip
        return LLMResult(value, self.model, 10, 10, 5, 1)


@pytest.fixture
def llm(app):
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    return fake


@pytest.fixture
def me(client):
    client.put("/api/v1/profile", json={"full_name": "Ada Lovelace", "phone": "+91 98765 43210",
                                       "github_url": "https://github.com/adalove",
                                       "degree": "B.Tech", "specialization": "Computer Science",
                                       "college": "IIIT Nagpur", "graduation_year": 2027})  # fmt: skip
    for s in ["Python", "FastAPI", "PostgreSQL"]:
        client.post("/api/v1/profile/skills", json={"name": s})
    client.post("/api/v1/profile/projects", json={"title": "Billing API",
                                                 "tech_stack": ["FastAPI", "PostgreSQL"]})  # fmt: skip


def draft(client, job_id, **extra):
    r = client.post(D, json={"job_id": job_id, "to_email": "hr@nimbus.example", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_draft_with_checks_facts_and_signature(client, me, llm, db, user):
    resume = add_resume(db, user, "Backend", ["Python", "FastAPI", "PostgreSQL"], default=True)
    job = analyzed_job(client)
    d = draft(client, job["id"])
    assert d["status"] == "draft" and d["style"] == "natural" and d["kind"] == "cold"
    assert d["message"].startswith("Hi Nimbus Labs team,\n\nI'm Ada")
    assert d["message"].endswith("\n\nThanks,")
    assert d["word_count"] == 70
    assert all(c["ok"] for c in d["checks"]), d["checks"]
    assert (
        d["signature"] == "Ada Lovelace\nPhone: +91 98765 43210\nGitHub: https://github.com/adalove"
    )
    assert d["facts"][0] == "Name: Ada Lovelace"
    assert d["resume"] == {"id": str(resume.id), "label": "Backend", "filename": "Backend.pdf"}
    assert (d["company_name"], d["job_title"], d["rounds"]) == ("Nimbus Labs", "Backend Intern", 1)
    assert llm.calls == 2
    # Saved, never sent.
    row = db.scalar(select(Email))
    assert row.status == EmailStatus.DRAFT and row.sent_at is None and row.gmail_message_id is None
    assert len(row.idempotency_key) == 32


def test_without_resume_uses_profile_and_attaches_nothing(client, me, llm):
    d = draft(client, analyzed_job(client)["id"], style="technical")
    assert d["resume"] is None and d["style"] == "technical"


def test_edit_is_rechecked(client, me, llm):
    d = draft(client, analyzed_job(client)["id"])
    url = f"{D}/{d['id']}"
    r = client.patch(url, json={"message": "Hi team,\n\nShort note about Kubernetes.\n\nThanks,",
                                "signature": "Ada"})  # fmt: skip
    assert r.status_code == 200
    e = r.json()
    checks = {c["key"]: c for c in e["checks"]}
    assert e["word_count"] == 7 and not checks["length"]["ok"]
    assert checks["facts"]["message"] == "Not in your facts or the post: Kubernetes"
    assert e["signature"] == "Ada" and e["edited"] is True
    r = client.patch(url, json={"to_email": "priya@nimbus.example", "subject": "Backend intern"})
    assert r.json()["to_email"] == "priya@nimbus.example"
    assert client.patch(url, json={"to_email": "not-an-email"}).status_code == 422


def test_regenerate_with_new_style_keeps_history(client, me, llm):
    d = draft(client, analyzed_job(client)["id"])
    client.patch(f"{D}/{d['id']}", json={"message": "Hi,\n\nMy own words.\n\nThanks,"})
    r = client.post(f"{D}/{d['id']}/regenerate", json={"style": "direct"})
    assert r.status_code == 200
    e = r.json()
    assert e["style"] == "direct" and e["edited"] is False and all(c["ok"] for c in e["checks"])
    assert llm.calls == 4


def test_list_get_and_delete(client, me, llm):
    job = analyzed_job(client)
    a, b = draft(client, job["id"]), draft(client, job["id"])
    listed = client.get("/api/v1/emails", params={"job_id": job["id"]}).json()
    assert {x["id"] for x in listed} == {a["id"], b["id"]}  # same timestamp inside one test
    assert client.get(f"{D}/{a['id']}").json()["id"] == a["id"]
    assert client.delete(f"{D}/{a['id']}").status_code == 204
    assert client.get(f"{D}/{a['id']}").status_code == 404


def test_deleting_job_removes_its_drafts(client, me, llm, db):
    job = analyzed_job(client)
    d = draft(client, job["id"])
    assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 204
    assert db.scalar(select(Email)) is None
    assert db.scalar(select(EmailAttachment)) is None
    assert client.get(f"{D}/{d['id']}").status_code == 404


def test_sent_email_cannot_be_edited_and_keeps_its_job(client, me, llm, db):
    job = analyzed_job(client)
    d = draft(client, job["id"])
    db.execute(Email.__table__.update().values(status=EmailStatus.SENT.value))
    db.commit()
    assert client.patch(f"{D}/{d['id']}", json={"subject": "x"}).status_code == 409
    assert client.post(f"{D}/{d['id']}/regenerate", json={}).status_code == 409
    assert client.delete(f"{D}/{d['id']}").status_code == 409
    assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 409


@pytest.mark.parametrize("missing", ["name", "analysis"])
def test_needs_name_and_analyzed_job(client, llm, missing):
    if missing == "analysis":
        client.put("/api/v1/profile", json={"full_name": "Ada Lovelace"})
        job = new_job(client)
    else:
        job = analyzed_job(client)
    r = client.post(D, json={"job_id": job["id"], "to_email": "hr@nimbus.example"})
    assert r.status_code == 409
    assert ("full name" if missing == "name" else "Analyze this job") in r.json()["detail"]
    assert llm.calls == 0


def test_other_users_job_resume_and_draft_are_private(client, other_client, me, llm, db, user):
    job = analyzed_job(client)
    d = draft(client, job["id"])
    other_client.put("/api/v1/profile", json={"full_name": "Bob"})
    assert (
        other_client.post(D, json={"job_id": job["id"], "to_email": "a@b.example"}).status_code
        == 404
    )
    assert other_client.get(f"{D}/{d['id']}").status_code == 404
    assert other_client.patch(f"{D}/{d['id']}", json={"subject": "x"}).status_code == 404
    assert other_client.get("/api/v1/emails").json() == []
    mine = add_resume(db, user, "Mine", ["Python"])
    other_job = analyzed_job(other_client)
    r = other_client.post(D, json={"job_id": other_job["id"], "to_email": "a@b.example",
                                   "resume_id": str(mine.id)})  # fmt: skip
    assert r.status_code == 404


def test_llm_busy_saves_nothing(app, client, me, db):
    class Busy:
        name = model = "busy"

        def complete_structured(self, **kw):
            raise LLMBusyError("busy", retry_after_seconds=7)

    app.dependency_overrides[get_llm] = lambda: Busy()
    r = client.post(D, json={"job_id": analyzed_job(client)["id"], "to_email": "hr@nimbus.example"})
    assert r.status_code == 503 and r.json()["retry_after_seconds"] == 7
    assert db.scalar(select(Email)) is None


def test_education_comes_from_resume_when_profile_has_none(client, llm, db, user):
    client.put("/api/v1/profile", json={"full_name": "Ada Lovelace"})
    add_resume(db, user, "Main", ["Python"], default=True)  # resume says B.Tech, Computer Science
    d = draft(client, analyzed_job(client)["id"])
    assert "Studies (paragraph 1): B.Tech in Computer Science" in d["facts"]
