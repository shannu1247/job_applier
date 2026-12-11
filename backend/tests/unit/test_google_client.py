"""Google OAuth + Gmail client over HTTPS, with Google mocked by respx."""

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from app.core import crypto
from app.integrations import google
from app.integrations.google import (
    GMAIL_SEND_SCOPE,
    REVOKE_URL,
    SEND_URL,
    TOKEN_URL,
    GoogleAuthError,
    GoogleNotConfiguredError,
    GoogleUnavailableError,
    SendError,
)


def _id_token(claims: dict) -> str:
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"eyJhbGciOiJSUzI1NiJ9.{part}.sig"


def test_pkce_pair_is_s256():
    verifier, challenge = google.new_pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert challenge == expected.decode()


def test_auth_url_asks_for_send_only_offline_with_pkce():
    url = google.build_auth_url("nonce123", "challenge456")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert q["scope"].split() == ["openid", "email", GMAIL_SEND_SCOPE]
    assert "gmail.readonly" not in url and "mail.google.com" not in url
    assert (q["access_type"], q["prompt"], q["response_type"]) == ("offline", "consent", "code")
    assert (q["state"], q["code_challenge"], q["code_challenge_method"]) == (
        "nonce123", "challenge456", "S256")  # fmt: skip
    assert q["redirect_uri"] == "http://localhost:8000/api/v1/integrations/google/callback"
    assert "client_secret" not in q


def test_not_configured(monkeypatch):
    s = google.get_settings()
    monkeypatch.setattr(s, "google_client_id", None)
    with pytest.raises(GoogleNotConfiguredError):
        google.build_auth_url("a", "b")
    assert google.is_configured() is False


@respx.mock
def test_exchange_code_reads_tokens_and_account_email():
    route = respx.post(TOKEN_URL).respond(200, json={
        "access_token": "ya29.access", "expires_in": 3599, "refresh_token": "1//refresh",
        "scope": f"openid {GMAIL_SEND_SCOPE} https://www.googleapis.com/auth/userinfo.email",
        "id_token": _id_token({"email": "me@gmail.com", "email_verified": True}),
    })  # fmt: skip
    t = google.exchange_code("the-code", "the-verifier")
    assert (t.access_token, t.refresh_token, t.account_email) == (
        "ya29.access", "1//refresh", "me@gmail.com")  # fmt: skip
    assert GMAIL_SEND_SCOPE in t.scopes
    form = parse_qs(route.calls.last.request.content.decode())
    assert form["code_verifier"] == ["the-verifier"] and form["grant_type"] == [
        "authorization_code"
    ]


@respx.mock
def test_refresh_invalid_grant_means_reconnect():
    respx.post(TOKEN_URL).respond(400, json={"error": "invalid_grant"})
    with pytest.raises(GoogleAuthError):
        google.refresh_access_token("1//old")


@respx.mock
def test_token_endpoint_down_is_temporary():
    respx.post(TOKEN_URL).mock(side_effect=httpx.ConnectError("down"))
    with pytest.raises(GoogleUnavailableError):
        google.refresh_access_token("1//x")
    respx.post(TOKEN_URL).respond(503, json={})
    with pytest.raises(GoogleUnavailableError):
        google.refresh_access_token("1//x")


@respx.mock
def test_invalid_client_points_to_env():
    respx.post(TOKEN_URL).respond(401, json={"error": "invalid_client"})
    with pytest.raises(GoogleNotConfiguredError):
        google.exchange_code("c", "v")


@respx.mock
def test_revoke():
    respx.post(REVOKE_URL).respond(200)
    assert google.revoke("1//t") is True
    respx.post(REVOKE_URL).respond(400, json={"error": "invalid_token"})  # already gone
    assert google.revoke("1//t") is True
    respx.post(REVOKE_URL).mock(side_effect=httpx.ConnectError("down"))
    assert google.revoke("1//t") is False


# ------------------------------------------------------------------ send


@respx.mock
def test_send_success_returns_ids_and_sends_raw_base64url():
    route = respx.post(SEND_URL).respond(200, json={"id": "18c1", "threadId": "18c0"})
    assert google.send_raw("ya29.tok", b"To: a@b.c\r\n\r\nhi") == ("18c1", "18c0")
    req = route.calls.last.request
    assert req.headers["Authorization"] == "Bearer ya29.tok"
    assert base64.urlsafe_b64decode(json.loads(req.content)["raw"]) == b"To: a@b.c\r\n\r\nhi"


@pytest.mark.parametrize(
    ("mock", "unknown"),
    [
        ({"side_effect": httpx.ConnectError("refused")}, False),  # never reached Google
        ({"side_effect": httpx.ConnectTimeout("slow")}, False),
        ({"side_effect": httpx.ReadTimeout("no answer")}, True),  # may have been sent
        ({"side_effect": httpx.RemoteProtocolError("cut")}, True),
        ({"status_code": 400, "json": {"error": {"message": "Invalid To header"}}}, False),
        ({"status_code": 401, "json": {}}, False),
        ({"status_code": 403, "json": {"error": {"message": "Daily limit"}}}, False),
        ({"status_code": 500, "json": {}}, True),
        ({"status_code": 503, "json": {}}, True),
        ({"status_code": 200, "json": {}}, True),  # accepted but no id: no proof
    ],
)
@respx.mock
def test_send_failures_are_split_into_not_sent_and_unknown(mock, unknown):
    route = respx.post(SEND_URL)
    if "side_effect" in mock:
        route.mock(side_effect=mock["side_effect"])
    else:
        route.respond(mock["status_code"], json=mock["json"])
    with pytest.raises(SendError) as e:
        google.send_raw("ya29.tok", b"x")
    assert e.value.unknown is unknown
    assert "ya29" not in e.value.message


@respx.mock
def test_refused_send_shows_googles_reason():
    respx.post(SEND_URL).respond(400, json={"error": {"message": "Invalid To header"}})
    with pytest.raises(SendError, match="Invalid To header"):
        google.send_raw("t", b"x")


# ------------------------------------------------------------------ crypto


def test_tokens_are_encrypted_and_tamper_proof():
    enc = crypto.encrypt("1//secret-refresh")
    assert "secret" not in enc and crypto.decrypt(enc) == "1//secret-refresh"
    with pytest.raises(crypto.DecryptError):
        crypto.decrypt(enc[:-4] + "AAAA")


def test_missing_encryption_key(monkeypatch):
    monkeypatch.setattr(google.get_settings(), "token_encryption_key", None)
    with pytest.raises(crypto.EncryptionKeyError):
        crypto.encrypt("x")
