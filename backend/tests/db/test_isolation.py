"""User A's data must be invisible and untouchable for user B."""

from tests.db.conftest import new_application, new_job


def test_jobs_and_applications_are_private(client, other_client):
    job = new_job(client)
    app = new_application(client, job["id"])

    assert other_client.get("/api/v1/jobs").json()["total"] == 0
    assert other_client.get("/api/v1/applications").json()["total"] == 0
    assert other_client.get(f"/api/v1/jobs/{job['id']}").status_code == 404
    assert other_client.patch(f"/api/v1/jobs/{job['id']}", json={"title": "x"}).status_code == 404
    assert other_client.delete(f"/api/v1/jobs/{job['id']}").status_code == 404
    assert other_client.get(f"/api/v1/applications/{app['id']}").status_code == 404
    assert other_client.get(f"/api/v1/applications/{app['id']}/events").status_code == 404
    r = other_client.patch(
        f"/api/v1/applications/{app['id']}/outcome", json={"outcome": "selected"}
    )
    assert r.status_code == 404
    # B cannot attach an application to A's job either.
    r = other_client.post("/api/v1/applications", json={"job_id": job["id"], "method": "website"})
    assert r.status_code == 404
    assert client.get(f"/api/v1/applications/{app['id']}").json()["outcome"]["outcome"] == "pending"


def test_same_job_can_exist_for_two_users(client, other_client):
    new_job(client)
    new_job(other_client)


def test_profiles_are_private(client, other_client):
    client.put("/api/v1/profile", json={"full_name": "Alice"})
    skill = client.post("/api/v1/profile/skills", json={"name": "Python"}).json()
    assert other_client.get("/api/v1/profile").json()["full_name"] is None
    r = other_client.put(f"/api/v1/profile/skills/{skill['id']}", json={"name": "Rust"})
    assert r.status_code == 404
    assert other_client.delete(f"/api/v1/profile/skills/{skill['id']}").status_code == 404
    assert client.get("/api/v1/profile").json()["skills"][0]["name"] == "Python"


def test_deleting_a_user_removes_all_their_data(client, db, user):
    from sqlalchemy import func, select

    from app.models import Application, Job

    new_application(client, new_job(client)["id"])
    db.delete(user)
    db.commit()
    assert db.scalar(select(func.count()).select_from(Job)) == 0
    assert db.scalar(select(func.count()).select_from(Application)) == 0
