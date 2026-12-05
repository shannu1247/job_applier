import re
import uuid

from sqlalchemy import func, select

from app.models import Application
from app.services import applications as svc
from tests.db.conftest import new_application, new_job


def test_create_application_gets_stable_public_id_and_pending_outcome(client):
    job = new_job(client)
    app = new_application(client, job["id"])
    assert re.fullmatch(r"APP-\d{6}", app["public_id"])
    assert app["pipeline_status"] == "interested"
    assert app["display_status"] == "interested"
    assert app["outcome"]["outcome"] == "pending"
    assert app["email_sent"] is False and app["submitted"] is False


def test_same_job_same_method_is_a_duplicate_but_other_method_is_not(client):
    job = new_job(client)
    first = new_application(client, job["id"], "cold_email")
    dup = client.post("/api/v1/applications", json={"job_id": job["id"], "method": "cold_email"})
    assert dup.status_code == 409
    assert dup.json()["existing_application_id"] == first["id"]
    new_application(client, job["id"], "website")
    assert client.get("/api/v1/applications").json()["total"] == 2


def test_unknown_job_is_404(client):
    r = client.post("/api/v1/applications", json={"job_id": str(uuid.uuid4()), "method": "website"})
    assert r.status_code == 404


def test_outcome_patch_changes_only_sent_fields_and_logs_event(client):
    app = new_application(client, new_job(client)["id"])
    url = f"/api/v1/applications/{app['id']}/outcome"
    client.patch(url, json={"notes": "Referred by Ravi"})
    r = client.patch(url, json={"outcome": "interview_scheduled", "interview_date": "2026-12-20"})
    assert r.status_code == 200
    out = r.json()["outcome"]
    assert out["notes"] == "Referred by Ravi"  # untouched by the second patch
    assert out["interview_date"] == "2026-12-20"
    assert r.json()["display_status"] == "interview_scheduled"

    events = client.get(f"/api/v1/applications/{app['id']}/events").json()
    changed = [e for e in events if e["type"] == "outcome_changed"]
    assert len(changed) == 2
    assert changed[-1]["payload"]["changes"]["outcome"] == {
        "old": "pending", "new": "interview_scheduled"}  # fmt: skip
    assert changed[-1]["actor"] == "user"


def test_outcome_cannot_be_null_or_unknown(client):
    app = new_application(client, new_job(client)["id"])
    url = f"/api/v1/applications/{app['id']}/outcome"
    assert client.patch(url, json={"outcome": None}).status_code == 409
    assert client.patch(url, json={"outcome": "hired_maybe"}).status_code == 422


def test_stage_can_move_between_interested_and_ready_only(client, db):
    app = new_application(client, new_job(client)["id"])
    url = f"/api/v1/applications/{app['id']}/stage"
    assert client.patch(url, json={"stage": "ready_to_apply"}).json()["pipeline_status"] == (
        "ready_to_apply"
    )
    assert client.patch(url, json={"stage": "email_sent"}).status_code == 422

    row = db.get(Application, uuid.UUID(app["id"]))
    svc.mark_email_sent(db, row, gmail_message_id="18c-abc")
    assert client.patch(url, json={"stage": "interested"}).status_code == 409


def test_filters(client, db):
    j1 = new_job(client)
    j2 = new_job(client, company_name="Globex", title="ML Intern",
                 application_url="https://globex.example/ml")  # fmt: skip
    a1 = new_application(client, j1["id"], "cold_email")
    a2 = new_application(client, j2["id"], "website")
    svc.mark_email_sent(db, db.get(Application, uuid.UUID(a1["id"])), gmail_message_id="m1")
    client.patch(f"/api/v1/applications/{a2['id']}/outcome", json={"outcome": "rejected"})

    def ids(**params):
        items = client.get("/api/v1/applications", params=params).json()["items"]
        return {a["id"] for a in items}

    assert ids(status="email_sent") == {a1["id"]}
    assert ids(status="rejected") == {a2["id"]}
    assert ids(status="interested") == set()
    assert ids(method="website") == {a2["id"]}
    assert ids(company="glob") == {a2["id"]}
    assert ids(role="backend") == {a1["id"]}
    assert ids(q=a1["public_id"].lower()) == {a1["id"]}
    today = a1 and client.get(f"/api/v1/applications/{a1['id']}").json()["date_applied"]
    assert ids(date_from=today, date_to=today) == {a1["id"]}
    assert client.get("/api/v1/applications", params={"status": "bogus"}).status_code == 422


def test_record_count_matches(client, db):
    new_application(client, new_job(client)["id"])
    assert db.scalar(select(func.count()).select_from(Application)) == 1
