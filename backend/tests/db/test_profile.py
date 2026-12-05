def test_profile_created_empty_on_first_read(client):
    r = client.get("/api/v1/profile")
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] is None and body["skills"] == [] and body["projects"] == []


def test_put_profile_updates_and_validates(client):
    r = client.put(
        "/api/v1/profile",
        json={
            "full_name": "Alice Doe",
            "email": "alice@example.com",
            "phone": "+91 98765 43210",
            "graduation_year": 2027,
            "github_url": "https://github.com/alice",
            "linkedin_url": "",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["github_url"] == "https://github.com/alice"
    assert r.json()["linkedin_url"] is None

    assert client.put("/api/v1/profile", json={"github_url": "not a url"}).status_code == 422
    assert client.put("/api/v1/profile", json={"phone": "call me"}).status_code == 422
    assert client.put("/api/v1/profile", json={"graduation_year": 1800}).status_code == 422
    assert client.put("/api/v1/profile", json={"is_admin": True}).status_code == 422


def test_skills_are_canonicalized_and_deduplicated(client):
    r = client.post("/api/v1/profile/skills", json={"name": "JS", "category": "language"})
    assert r.status_code == 201
    assert r.json()["canonical_name"] == "javascript"
    dup = client.post("/api/v1/profile/skills", json={"name": "JavaScript"})
    assert dup.status_code == 409
    other = client.post("/api/v1/profile/skills", json={"name": "Postgres"})
    assert other.json()["canonical_name"] == "postgresql"
    assert len(client.get("/api/v1/profile").json()["skills"]) == 2


def test_project_crud_and_tech_stack_cleanup(client):
    r = client.post(
        "/api/v1/profile/projects",
        json={"title": "Heisenbug", "tech_stack": ["Python", "python", " ", "FastAPI"]},
    )
    assert r.status_code == 201
    pid = r.json()["id"]
    assert r.json()["tech_stack"] == ["Python", "FastAPI"]

    r = client.put(f"/api/v1/profile/projects/{pid}", json={"title": "Heisenbug v2"})
    assert r.status_code == 200 and r.json()["title"] == "Heisenbug v2"
    assert client.delete(f"/api/v1/profile/projects/{pid}").status_code == 204
    assert client.delete(f"/api/v1/profile/projects/{pid}").status_code == 404


def test_experience_dates_must_be_in_order(client):
    bad = {"kind": "internship", "company": "X", "role": "Intern",
           "start_date": "2026-06-01", "end_date": "2026-01-01"}  # fmt: skip
    assert client.post("/api/v1/profile/experiences", json=bad).status_code == 422
    good = {**bad, "end_date": "2026-08-01"}
    assert client.post("/api/v1/profile/experiences", json=good).status_code == 201


def test_education_and_achievement(client):
    edu = {"institution": "IIIT Nagpur", "degree": "B.Tech", "field": "ECE",
           "start_year": 2023, "end_year": 2027}  # fmt: skip
    assert client.post("/api/v1/profile/educations", json=edu).status_code == 201
    ach = {"title": "Hackathon winner", "achieved_on": "2026-03-01"}
    assert client.post("/api/v1/profile/achievements", json=ach).status_code == 201
    body = client.get("/api/v1/profile").json()
    assert body["educations"][0]["institution"] == "IIIT Nagpur"
    assert body["achievements"][0]["title"] == "Hackathon winner"
