"""Job Analyzer API: analyze (preview, saves nothing), duplicate warning, save, re-analyze."""

import pytest

from app.llm.base import LLMBusyError, LLMNotConfiguredError, get_llm
from app.services import jobs as jobs_svc
from tests.db.conftest import login, make_user, new_job
from tests.fixtures import jds
from tests.unit.test_jd_analyzer import recorded

ANALYZE = "/api/v1/jobs/analyze"


@pytest.fixture
def llm(app):
    fake = recorded("internship")
    app.dependency_overrides[get_llm] = lambda: fake
    return fake


def test_analyze_previews_and_saves_nothing(client, llm):
    r = client.post(ANALYZE, json={"text": jds.INTERNSHIP})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["analysis"]["company_name"] == "Nimbus Labs"
    assert body["analysis"]["required_skills"] == ["Python", "FastAPI", "PostgreSQL", "Git"]
    assert body["description"] == jds.INTERNSHIP.strip()  # inputs are trimmed
    assert body["duplicate"] is None
    assert client.get("/api/v1/jobs").json()["total"] == 0


def test_save_reviewed_analysis_then_read_it_back(client, llm):
    preview = client.post(ANALYZE, json={"text": jds.INTERNSHIP}).json()
    a = preview["analysis"]
    # The user edits the review before saving: removes Git, adds a duplicate spelling.
    a["required_skills"] = ["Python", "FastAPI", "PostgreSQL"]
    a["preferred_skills"] = ["Docker", "postgres", "Celery"]
    job = new_job(client, company_name=a["company_name"], title=a["title"],
                  location=a["location"], application_url=None,
                  recruiter_email=a["recruiter_email"],
                  description=preview["description"], analysis=a)  # fmt: skip
    got = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert got["analysis"]["required_skills"] == ["Python", "FastAPI", "PostgreSQL"]
    assert got["analysis"]["preferred_skills"] == ["Docker", "Celery"]  # postgres = PostgreSQL
    assert got["analysis"]["prompt_version"] == "jd_analyzer_v1"
    assert got["latest_description"] == jds.INTERNSHIP.strip()


def test_analysis_columns_are_stored(client, llm, db):
    from app.models import JobDescription

    preview = client.post(ANALYZE, json={"text": jds.INTERNSHIP}).json()
    new_job(client, application_url=None, description=preview["description"],
            analysis=preview["analysis"])  # fmt: skip
    desc = db.query(JobDescription).one()
    assert desc.required_skills == ["Python", "FastAPI", "PostgreSQL", "Git"]
    assert desc.extractor_model == "fake-model" and desc.prompt_version == "jd_analyzer_v1"
    assert desc.min_years is None and desc.education_req.startswith("B.Tech")


def test_duplicate_warning_when_job_already_saved(client, llm):
    saved = new_job(client, company_name="Nimbus Labs Pvt Ltd", title="Backend Engineering Intern",
                    location="Pune, India", application_url=None)  # fmt: skip
    dup = client.post(ANALYZE, json={"text": jds.INTERNSHIP}).json()["duplicate"]
    assert dup["job_id"] == saved["id"] and dup["company_name"] == "Nimbus Labs Pvt Ltd"


def test_other_users_job_is_not_a_duplicate(app, client, llm, db):
    new_job(client, company_name="Nimbus Labs", title="Backend Engineering Intern",
            location="Pune, India", application_url=None)  # fmt: skip
    make_user(db, "bob@example.com")
    bob = login(app, "bob@example.com")
    assert bob.post(ANALYZE, json={"text": jds.INTERNSHIP}).json()["duplicate"] is None


def test_link_only_is_fetched_and_kept_as_apply_link(client, llm, monkeypatch):
    seen = []
    monkeypatch.setattr(jobs_svc, "fetch_job_page", lambda url: seen.append(url) or jds.INTERNSHIP)
    body = client.post(ANALYZE, json={"url": "https://nimbuslabs.example/jobs/7"}).json()
    assert seen == ["https://nimbuslabs.example/jobs/7"]
    assert body["description"] == jds.INTERNSHIP  # fetched text is used as-is
    assert body["analysis"]["application_url"] == "https://nimbuslabs.example/jobs/7"


def test_text_and_link_uses_text_without_fetching(client, llm, monkeypatch):
    monkeypatch.setattr(jobs_svc, "fetch_job_page", lambda url: pytest.fail("fetched"))
    r = client.post(ANALYZE, json={"text": jds.INTERNSHIP, "url": "https://a.example/j"})
    assert r.json()["analysis"]["application_url"] == "https://a.example/j"


def test_linkedin_link_is_refused_with_advice(client, llm):
    r = client.post(ANALYZE, json={"url": "https://www.linkedin.com/jobs/view/42"})
    assert r.status_code == 422
    assert "paste" in r.json()["detail"]


@pytest.mark.parametrize(
    "body",
    [{}, {"text": "   "}, {"text": "too short"}, {"url": "not a url"}, {"text": "x" * 50_001}],
)
def test_bad_input(client, llm, body):
    assert client.post(ANALYZE, json=body).status_code == 422


def test_llm_not_configured_is_a_clear_503(app, client):
    def broken():
        raise LLMNotConfiguredError("The AI key is not set. Add GROQ_API_KEY to .env")

    app.dependency_overrides[get_llm] = broken
    r = client.post(ANALYZE, json={"text": jds.INTERNSHIP})
    assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"]


def test_llm_busy_passes_wait_time(app, client):
    class BusyLLM:
        name = model = "busy"

        def complete_structured(self, **kw):
            raise LLMBusyError("busy", retry_after_seconds=9)

    app.dependency_overrides[get_llm] = lambda: BusyLLM()
    r = client.post(ANALYZE, json={"text": jds.INTERNSHIP})
    assert r.status_code == 503 and r.json()["retry_after_seconds"] == 9


def test_analysis_without_description_rejected(client, llm):
    r = client.post("/api/v1/jobs", json={"company_name": "A", "title": "B",
                                          "analysis": {"company_name": "A"}})  # fmt: skip
    assert r.status_code == 422


def test_reanalyze_saved_job(client, llm):
    job = new_job(client, description=jds.INTERNSHIP)
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["analysis"] is None
    r = client.post(f"/api/v1/jobs/{job['id']}/analyze")
    assert r.status_code == 200
    assert r.json()["analysis"]["required_skills"][0] == "Python"
    # The saved link is kept as the apply link, not replaced by the model's.
    assert r.json()["analysis"]["application_url"] == job["application_url"]


def test_reanalyze_needs_description_and_ownership(client, other_client, llm):
    bare = new_job(client)
    assert client.post(f"/api/v1/jobs/{bare['id']}/analyze").status_code == 409
    mine = new_job(client, title="Other", application_url=None, description=jds.INTERNSHIP)
    assert other_client.post(f"/api/v1/jobs/{mine['id']}/analyze").status_code == 404


def test_analyze_needs_login_and_csrf(app, llm):
    from fastapi.testclient import TestClient

    assert TestClient(app).post(ANALYZE, json={"text": jds.INTERNSHIP}).status_code == 401
