from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.security import SESSION_COOKIE, SESSION_TTL, create_session_token
from tests.db.conftest import PASSWORD, make_user


def test_login_sets_httponly_session_and_csrf(app, user):
    r = TestClient(app).post(
        "/api/v1/auth/login", json={"email": "ALICE@example.com", "password": PASSWORD}
    )
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("ja_session="))
    assert "HttpOnly" in session and "SameSite=lax" in session
    assert any(c.startswith("ja_csrf=") and "HttpOnly" not in c for c in cookies)
    assert r.json()["user"]["email"] == "alice@example.com"
    assert "password" not in r.text


def test_wrong_password_and_unknown_email_look_the_same(app, user):
    c = TestClient(app)
    bad_pw = c.post("/api/v1/auth/login", json={"email": user.email, "password": "nope-nope"})
    unknown = c.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "nope"})
    assert bad_pw.status_code == unknown.status_code == 401
    assert bad_pw.json() == unknown.json()


def test_inactive_user_cannot_log_in(app, db):
    make_user(db, "gone@example.com", active=False)
    r = TestClient(app).post(
        "/api/v1/auth/login", json={"email": "gone@example.com", "password": PASSWORD}
    )
    assert r.status_code == 401


def test_me_requires_session(app, client):
    assert TestClient(app).get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me").json()["email"] == "alice@example.com"


def test_tampered_or_expired_token_rejected(app, user):
    c = TestClient(app)
    good = create_session_token(user.id)
    c.cookies.set(SESSION_COOKIE, good[:-2] + ("AA" if not good.endswith("AA") else "BB"))
    assert c.get("/api/v1/auth/me").status_code == 401
    old = create_session_token(user.id, now=datetime.now(UTC) - SESSION_TTL - timedelta(minutes=1))
    c.cookies.set(SESSION_COOKIE, old)
    assert c.get("/api/v1/auth/me").status_code == 401


def test_unsafe_requests_need_matching_csrf_header(client):
    token = client.headers.pop("X-CSRF-Token")
    assert client.put("/api/v1/profile", json={"full_name": "A"}).status_code == 403
    client.headers["X-CSRF-Token"] = "wrong"
    assert client.put("/api/v1/profile", json={"full_name": "A"}).status_code == 403
    client.headers["X-CSRF-Token"] = token
    assert client.put("/api/v1/profile", json={"full_name": "A"}).status_code == 200


def test_logout_clears_cookies(client):
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
