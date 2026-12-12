"""Phase 13: rate limits on login, AI calls, sends and uploads (in-memory store)."""

import pytest

from app.core import rate_limit
from app.core.config import get_settings
from tests.db.conftest import PASSWORD


class MemoryStore:
    def __init__(self):
        self.counts: dict[str, int] = {}
        self.fail = False

    def incr_with_ttl(self, key, window):
        if self.fail:
            raise ConnectionError("redis down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key], window


@pytest.fixture
def store(monkeypatch):
    s = MemoryStore()
    old = rate_limit.set_store(s)
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    yield s
    rate_limit.set_store(old)


def test_login_limited_per_email(app, user, store, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(rate_limit, "LOGIN_PER_EMAIL", (3, 900))
    c = TestClient(app)
    for _ in range(3):
        assert (
            c.post(
                "/api/v1/auth/login", json={"email": user.email, "password": "wrong-pass-123"}
            ).status_code
            == 401
        )
    r = c.post("/api/v1/auth/login", json={"email": user.email, "password": PASSWORD})
    assert r.status_code == 429  # even the right password waits
    assert "Too many login attempts" in r.json()["detail"] and r.json()["retry_after"] == 900
    assert not any(user.email in k for k in store.counts)  # keys hold a hash, not the email
    # Another address is not blocked by this one.
    assert (
        c.post(
            "/api/v1/auth/login", json={"email": "x@example.com", "password": "nope-nope-1"}
        ).status_code
        == 401
    )


def test_llm_limit_per_user(client, other_client, store, monkeypatch):
    monkeypatch.setattr(rate_limit, "LLM", (2, 3600))
    for _ in range(2):
        assert client.post("/api/v1/jobs/analyze", json={}).status_code != 429
    r = client.post("/api/v1/jobs/analyze", json={})
    assert r.status_code == 429 and "Too many AI requests" in r.json()["detail"]
    assert other_client.post("/api/v1/jobs/analyze", json={}).status_code != 429  # per user
    assert all(k.startswith(rate_limit.PREFIX + "llm:") for k in store.counts)


def test_send_and_upload_limits(client, store, monkeypatch):
    monkeypatch.setattr(rate_limit, "SEND", (0, 3600))
    monkeypatch.setattr(rate_limit, "UPLOAD", (0, 3600))
    fake = "00000000-0000-0000-0000-000000000000"
    r = client.post(
        f"/api/v1/emails/drafts/{fake}/approve-and-send",
        headers={"Idempotency-Key": "key-00000001"},
    )
    assert r.status_code == 429
    assert client.post("/api/v1/automation/runs", json={"job_id": fake}).status_code == 429
    assert (
        client.post(
            "/api/v1/resumes", files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}
        ).status_code
        == 429
    )


def test_fails_open_when_redis_is_down(client, store):
    store.fail = True
    assert client.post("/api/v1/jobs/analyze", json={}).status_code != 429


def test_disabled_by_setting(client, store, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", False)
    monkeypatch.setattr(rate_limit, "LLM", (0, 3600))
    assert client.post("/api/v1/jobs/analyze", json={}).status_code != 429
    assert store.counts == {}


def test_hit_message():
    s = MemoryStore()
    old = rate_limit.set_store(s)
    try:
        settings = get_settings()
        before = settings.rate_limit_enabled
        settings.rate_limit_enabled = True
        rate_limit.hit("k", (1, 120))
        with pytest.raises(rate_limit.RateLimitedError) as e:
            rate_limit.hit("k", (1, 120), "uploads")
        assert e.value.detail == "Too many uploads. Try again in about 2 minutes."
        assert e.value.status_code == 429
    finally:
        settings.rate_limit_enabled = before
        rate_limit.set_store(old)
