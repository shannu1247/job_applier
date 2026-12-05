import pytest

from tests.db.conftest import new_application, new_job


def test_create_and_get_job_with_description(client):
    job = new_job(client, description="We need Python and FastAPI.")
    r = client.get(f"/api/v1/jobs/{job['id']}")
    assert r.status_code == 200
    assert r.json()["latest_description"] == "We need Python and FastAPI."


@pytest.mark.parametrize(
    "variant",
    [
        {"company_name": "ACME"},  # suffix + case
        {"company_name": "Acme, Inc"},
        {"title": "backend engineer intern"},
        {"application_url": "https://www.boards.greenhouse.io/acme/jobs/123/?utm_source=x"},
        {"application_url": "http://boards.greenhouse.io/acme/jobs/123#apply"},
    ],
)
def test_same_job_written_differently_is_a_duplicate(client, variant):
    first = new_job(client)
    r = client.post("/api/v1/jobs", json={**_base(), **variant})
    assert r.status_code == 409
    assert r.json()["existing_job_id"] == first["id"]


def test_different_role_at_same_company_is_a_new_job(client):
    new_job(client)
    new_job(client, title="Frontend Engineer Intern",
            application_url="https://boards.greenhouse.io/acme/jobs/456")  # fmt: skip


def test_without_url_location_tells_jobs_apart(client):
    new_job(client, application_url=None, location="Bengaluru")
    new_job(client, application_url=None, location="Pune")
    r = client.post("/api/v1/jobs", json={**_base(), "application_url": None})
    assert r.status_code == 409


def test_patch_into_duplicate_is_rejected(client):
    a = new_job(client)
    b = new_job(client, title="Data Intern", application_url="https://acme.example/jobs/9")
    r = client.patch(f"/api/v1/jobs/{b['id']}", json={
        "title": a["title"], "application_url": a["application_url"]})  # fmt: skip
    assert r.status_code == 409
    assert client.get(f"/api/v1/jobs/{b['id']}").json()["title"] == "Data Intern"


def test_delete_job_blocked_when_it_has_applications(client):
    job = new_job(client)
    new_application(client, job["id"])
    assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 409
    other = new_job(client, title="Other", application_url="https://acme.example/2")
    assert client.delete(f"/api/v1/jobs/{other['id']}").status_code == 204


def test_list_and_search_jobs(client):
    new_job(client)
    new_job(client, company_name="Globex", title="ML Intern",
            application_url="https://globex.example/ml")  # fmt: skip
    assert client.get("/api/v1/jobs").json()["total"] == 2
    found = client.get("/api/v1/jobs", params={"q": "globex"}).json()
    assert [j["company_name"] for j in found["items"]] == ["Globex"]


def test_bad_recruiter_email_rejected(client):
    r = client.post("/api/v1/jobs", json={**_base(), "recruiter_email": "not-an-email"})
    assert r.status_code == 422


def _base() -> dict:
    return {
        "company_name": "Acme Inc.",
        "title": "Backend Engineer Intern",
        "location": "Bengaluru",
        "application_url": "https://boards.greenhouse.io/acme/jobs/123",
    }
