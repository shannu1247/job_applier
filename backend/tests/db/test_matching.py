"""Matching API: scores per resume and for the full profile, recommendation, staleness."""

import hashlib

import pytest

from app.models import Resume, User
from app.models.enums import ParseStatus
from tests.db.conftest import new_job

P = "/api/v1/profile"


def analysis(**over) -> dict:
    return {
        "company_name": "Nimbus Labs", "title": "Backend Intern", "job_type": "internship",
        "work_mode": "onsite", "location": "Pune",
        "required_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
        "preferred_skills": ["Redis"], "min_years": None,
        "education_req": "B.Tech in Computer Science", **over,
    }  # fmt: skip


def analyzed_job(client, **over) -> dict:
    return new_job(client, company_name="Nimbus Labs", title="Backend Intern", location="Pune",
                   application_url=None, description="We need Python, FastAPI, PostgreSQL.",
                   analysis=analysis(**over))  # fmt: skip


def add_resume(db, user: User, label: str, skills: list[str], default=False, parsed=True,
               text="") -> Resume:  # fmt: skip
    extraction = {
        "parser_version": "rules-1",
        "skills": [{"name": s} for s in skills],
        "projects": [], "experiences": [],
        "educations": [{"institution": "IIIT", "degree": "B.Tech", "field": "Computer Science"}],
    }  # fmt: skip
    r = Resume(
        user_id=user.id, label=label, original_filename=f"{label}.pdf",
        storage_path=f"resumes/{label}.pdf", sha256=hashlib.sha256(label.encode()).hexdigest(),
        size_bytes=1000, is_default=default,
        parse_status=ParseStatus.PARSED if parsed else ParseStatus.FAILED,
        parsed_json={"extraction": extraction, "text": text} if parsed else {"error": "scan"},
    )  # fmt: skip
    db.add(r)
    db.commit()
    return r


@pytest.fixture
def profile(client):
    client.put(P, json={"location": "Pune, India", "graduation_year": 2027})
    for s in ["Python", "FastAPI", "Docker", "Redis"]:
        assert client.post(f"{P}/skills", json={"name": s}).status_code == 201
    client.post(f"{P}/educations", json={"institution": "IIIT", "degree": "B.Tech",
                                        "field": "Computer Science", "end_year": 2027})  # fmt: skip
    client.post(f"{P}/projects", json={"title": "Billing API",
                                      "tech_stack": ["FastAPI", "PostgreSQL"]})  # fmt: skip


def match(client, job_id):
    r = client.post(f"/api/v1/jobs/{job_id}/match")
    assert r.status_code == 200, r.text
    return r.json()


def test_profile_only_match_is_explained(client, profile):
    job = analyzed_job(client)
    rep = match(client, job["id"])
    assert rep["recommended_resume_id"] is None and rep["stale"] is False
    [p] = rep["results"]
    assert p["resume_id"] is None and p["label"] == "Your full profile"
    # required 4/4 (PostgreSQL from the project) 40, nice-to-have 1/1 10, projects 15,
    # education 10, checks 5 (Pune, still studying); experience not asked -> /80 * 100
    assert p["score"] == 100
    assert p["missing_skills"] == []
    assert {c["key"]: c["applicable"] for c in p["components"]}["experience"] is False


def test_best_resume_is_recommended_and_ranked_first(client, profile, db, user):
    weak = add_resume(db, user, "General", ["Python"], default=True)
    strong = add_resume(db, user, "Backend", ["Python", "FastAPI", "PostgreSQL", "Docker"])
    add_resume(db, user, "Scanned", [], parsed=False)  # unreadable: left out
    job = analyzed_job(client)
    rep = match(client, job["id"])
    assert rep["recommended_resume_id"] == str(strong.id)
    labels = [r["label"] for r in rep["results"]]
    assert labels == ["Backend", "General", "Your full profile"]
    general = rep["results"][1]
    assert general["is_default"] is True and general["resume_id"] == str(weak.id)
    assert set(general["missing_skills"]) == {"FastAPI", "PostgreSQL", "Docker"}
    # Skills in the profile but not in this resume get a pointed suggestion.
    assert any('"FastAPI" is in your profile but not in this resume' in s
               for s in general["suggestions"])  # fmt: skip
    # The job list shows the best resume's score.
    listed = client.get("/api/v1/jobs").json()["items"][0]
    assert listed["match_score"] == rep["results"][0]["score"]


def test_tie_goes_to_default_resume(client, profile, db, user):
    add_resume(db, user, "A first", ["Python"])
    default = add_resume(db, user, "B default", ["Python"], default=True)
    rep = match(client, analyzed_job(client)["id"])
    assert rep["recommended_resume_id"] == str(default.id)


def test_resume_text_counts_as_evidence(client, profile, db, user):
    r = add_resume(db, user, "Text", ["Python"], text="Built services with FastAPI and Postgres.")
    rep = match(client, analyzed_job(client)["id"])
    res = next(x for x in rep["results"] if x["resume_id"] == str(r.id))
    pg = next(s for s in res["skills"] if s["skill"] == "PostgreSQL")
    assert (pg["how"], pg["source"]) == ("text", "named in resume text")


def test_stale_after_profile_or_job_changes_and_recompute(client, profile):
    job = analyzed_job(client)
    match(client, job["id"])
    url = f"/api/v1/jobs/{job['id']}/match"
    assert client.get(url).json()["stale"] is False
    client.post(f"{P}/skills", json={"name": "Kubernetes"})
    assert client.get(url).json()["stale"] is True
    assert match(client, job["id"])["stale"] is False
    client.patch(f"/api/v1/jobs/{job['id']}", json={"location": "Mumbai"})
    # Job location only matters when the analysis has none; the analysis says Pune.
    assert client.get(url).json()["stale"] is False


def test_deleted_resume_disappears_from_report(client, profile, db, user):
    r = add_resume(db, user, "Old", ["Python"])
    job = analyzed_job(client)
    match(client, job["id"])
    db.delete(r)
    db.commit()
    rep = client.get(f"/api/v1/jobs/{job['id']}/match").json()
    assert [x["label"] for x in rep["results"]] == ["Your full profile"]
    # Its row was deleted with it, so what is left is still correct.
    assert rep["stale"] is False and rep["recommended_resume_id"] is None


def test_errors(client, other_client, profile):
    plain = new_job(client)  # saved without analysis
    assert client.post(f"/api/v1/jobs/{plain['id']}/match").status_code == 409
    job = analyzed_job(client)
    assert client.get(f"/api/v1/jobs/{job['id']}/match").status_code == 404  # not matched yet
    assert other_client.post(f"/api/v1/jobs/{job['id']}/match").status_code == 404
    match(client, job["id"])
    assert other_client.get(f"/api/v1/jobs/{job['id']}/match").status_code == 404


def test_rematch_replaces_rows(client, profile, db):
    from app.models import JobMatch

    job = analyzed_job(client)
    match(client, job["id"])
    match(client, job["id"])
    assert db.query(JobMatch).count() == 1
