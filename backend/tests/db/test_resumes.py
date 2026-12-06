"""Resume API: upload checks, storage, default, download, delete, add-to-profile."""

from pathlib import Path

from app.services import resumes as svc
from tests.fixtures import resumes as fx

URL = "/api/v1/resumes"


def upload(client, data: bytes, name: str = "resume.pdf", label: str | None = None):
    form = {"label": label} if label else None
    return client.post(URL, files={"file": (name, data, "application/pdf")}, data=form)


def test_upload_parses_and_first_resume_is_default(client):
    r = upload(client, fx.classic(), "Ada_Resume.pdf")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["label"] == "Ada_Resume" and body["original_filename"] == "Ada_Resume.pdf"
    assert body["is_default"] is True and body["parse_status"] == "parsed"
    assert body["extraction"]["personal"]["full_name"] == "Ada Lovelace"
    assert "text" not in body and "text" not in body["extraction"]  # raw text stays server-side

    second = upload(client, fx.plain(), label="Backend version").json()
    assert second["is_default"] is False and second["label"] == "Backend version"
    listed = client.get(URL).json()
    assert [x["id"] for x in listed] == [body["id"], second["id"]]  # default first


def test_file_is_stored_under_the_user_folder_not_the_given_name(client, user):
    data = fx.classic()
    body = upload(client, data, "../../evil.pdf").json()
    assert body["original_filename"] == "evil.pdf"
    path = svc.storage_root() / "resumes" / str(user.id) / f"{body['id']}.pdf"
    assert path.is_file() and path.read_bytes() == data


def test_upload_rejects_bad_files(client):
    assert upload(client, b"hello", "notes.txt").status_code == 415
    r = upload(client, b"just text", "fake.pdf")
    assert r.status_code == 415 and r.json()["detail"] == "This file is not a PDF."
    assert upload(client, b"", "empty.pdf").status_code == 400
    big = b"%PDF-1.7\n" + b"0" * svc.MAX_BYTES
    assert upload(client, big, "big.pdf").status_code == 413
    r = upload(client, fx.encrypted(), "locked.pdf")
    assert r.status_code == 415 and "password" in r.json()["detail"]
    r = upload(client, fx.many_pages(11), "long.pdf")
    assert r.status_code == 400 and "at most 10" in r.json()["detail"]
    assert client.get(URL).json() == []


def test_scanned_pdf_is_kept_but_marked_failed(client):
    r = upload(client, fx.scanned(), "scan.pdf")
    assert r.status_code == 201
    assert r.json()["parse_status"] == "failed"
    assert "scanned image" in r.json()["parse_error"]
    assert r.json()["extraction"] is None


def test_same_file_twice_is_a_conflict(client):
    data = fx.classic()  # PyMuPDF gives each new PDF a fresh id, so build once
    first = upload(client, data).json()
    r = upload(client, data, "copy.pdf")
    assert r.status_code == 409
    assert r.json()["existing_resume_id"] == first["id"]


def test_set_default_moves_the_flag(client):
    a = upload(client, fx.classic()).json()
    b = upload(client, fx.plain()).json()
    r = client.post(f"{URL}/{b['id']}/default")
    assert r.status_code == 200 and r.json()["is_default"] is True
    flags = {x["id"]: x["is_default"] for x in client.get(URL).json()}
    assert flags == {a["id"]: False, b["id"]: True}


def test_download_returns_the_same_bytes(client):
    data = fx.twoline()
    body = upload(client, data, "Chandra CV.pdf").json()
    r = client.get(f"{URL}/{body['id']}/download")
    assert r.status_code == 200
    assert r.content == data
    assert r.headers["content-type"] == "application/pdf"
    assert "Chandra%20CV.pdf" in r.headers["content-disposition"]  # RFC 5987 encoding
    assert r.headers["x-content-type-options"] == "nosniff"


def test_delete_removes_file_and_promotes_another_default(client, user):
    a = upload(client, fx.classic()).json()
    b = upload(client, fx.plain()).json()
    path = svc.storage_root() / "resumes" / str(user.id) / f"{a['id']}.pdf"
    assert client.delete(f"{URL}/{a['id']}").status_code == 204
    assert not Path(path).exists()
    listed = client.get(URL).json()
    assert [x["id"] for x in listed] == [b["id"]] and listed[0]["is_default"] is True
    assert client.get(f"{URL}/{a['id']}").status_code == 404


def test_rename_and_reparse(client):
    body = upload(client, fx.classic()).json()
    r = client.patch(f"{URL}/{body['id']}", json={"label": "ML roles"})
    assert r.status_code == 200 and r.json()["label"] == "ML roles"
    assert client.patch(f"{URL}/{body['id']}", json={"label": ""}).status_code == 422
    again = client.post(f"{URL}/{body['id']}/parse")
    assert again.status_code == 200 and again.json()["parse_status"] == "parsed"


def test_other_users_cannot_see_or_touch_my_resume(client, other_client):
    body = upload(client, fx.classic()).json()
    rid = body["id"]
    assert other_client.get(URL).json() == []
    for method, path in [
        ("get", f"{URL}/{rid}"), ("get", f"{URL}/{rid}/download"), ("delete", f"{URL}/{rid}"),
        ("post", f"{URL}/{rid}/default"), ("post", f"{URL}/{rid}/parse"),
    ]:  # fmt: skip
        assert getattr(other_client, method)(path).status_code == 404, path
    r = other_client.post(f"{URL}/{rid}/apply-to-profile", json={"skills": [{"name": "Go"}]})
    assert r.status_code == 404
    # Bob can upload the same file: duplicates are per user.
    assert upload(other_client, fx.classic()).status_code == 201


def test_upload_needs_login_and_csrf(app, client):
    from fastapi.testclient import TestClient

    assert upload(TestClient(app), fx.classic()).status_code == 401
    del client.headers["X-CSRF-Token"]
    assert upload(client, fx.classic()).status_code == 403


# ------------------------------------------------------------- add to profile


def test_apply_adds_only_chosen_items_and_marks_source(client):
    rid = upload(client, fx.classic()).json()["id"]
    client.put("/api/v1/profile", json={"full_name": "Ada L.", "location": "Nagpur"})
    client.post("/api/v1/profile/skills", json={"name": "python"})

    r = client.post(f"{URL}/{rid}/apply-to-profile", json={
        "personal": {"github_url": "https://github.com/adalove", "phone": "+91 98765 43210"},
        "skills": [{"name": "Python", "category": "language"}, {"name": "React"},
                   {"name": "JS"}],
        "projects": [{"title": "Heisenbug", "tech_stack": ["Python", "python", " "],
                      "highlights": ["Used by 3 student teams."]}],
        "experiences": [{"kind": "internship", "company": "Acme Analytics",
                         "role": "Software Engineering Intern", "start_date": "2025-05-01"}],
        "educations": [{"institution": "IIIT Nagpur", "degree": "B.Tech", "end_year": 2027}],
        "achievements": [{"title": "Winner, Smart India Hackathon 2024"}],
    })  # fmt: skip
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["personal_updated"] == ["github_url", "phone"]
    assert res["added"] == {"skills": 2, "projects": 1, "experiences": 1, "educations": 1,
                            "achievements": 1}  # fmt: skip
    assert res["skipped"]["skills"] == 1  # Python was already there

    profile = client.get("/api/v1/profile").json()
    # Fields not ticked are untouched.
    assert profile["full_name"] == "Ada L." and profile["location"] == "Nagpur"
    assert profile["github_url"] == "https://github.com/adalove"
    sources = {s["canonical_name"]: s["source"] for s in profile["skills"]}
    assert sources == {"python": "manual", "react": "resume", "javascript": "resume"}
    assert profile["projects"][0]["source"] == "resume"
    assert profile["projects"][0]["tech_stack"] == ["Python", "python"] or profile["projects"][0][
        "tech_stack"
    ] == ["Python"]


def test_apply_twice_adds_nothing_new(client):
    rid = upload(client, fx.classic()).json()["id"]
    body = {"skills": [{"name": "Docker"}], "projects": [{"title": "Heisenbug"}],
            "educations": [{"institution": "IIIT Nagpur", "degree": "B.Tech"}]}  # fmt: skip
    assert client.post(f"{URL}/{rid}/apply-to-profile", json=body).json()["added"]["skills"] == 1
    again = client.post(f"{URL}/{rid}/apply-to-profile", json=body).json()
    assert sum(again["added"].values()) == 0 and sum(again["skipped"].values()) == 3
    assert len(client.get("/api/v1/profile").json()["projects"]) == 1


def test_apply_validates_everything_before_saving_anything(client):
    rid = upload(client, fx.classic()).json()["id"]
    r = client.post(f"{URL}/{rid}/apply-to-profile", json={
        "skills": [{"name": "Rust"}],
        "experiences": [{"kind": "job", "company": "", "role": "Dev"}],  # company is required
    })  # fmt: skip
    assert r.status_code == 422
    assert client.get("/api/v1/profile").json()["skills"] == []
    bad_url = client.post(f"{URL}/{rid}/apply-to-profile",
                          json={"personal": {"github_url": "not a url"}})  # fmt: skip
    assert bad_url.status_code == 422
    unknown = client.post(f"{URL}/{rid}/apply-to-profile", json={"personal": {"is_admin": True}})
    assert unknown.status_code == 422
