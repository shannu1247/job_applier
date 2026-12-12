"""Google OAuth 2.0 (with PKCE) and the Gmail send call, over plain HTTPS (httpx).

No database access here: this module only talks to Google. Tokens and email text
are never logged; only the step, HTTP status and timing.

Scopes: `gmail.send` (send only: the app cannot read your mailbox) plus
`openid email` to show which account is connected.
"""

import base64
import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (a URL, not a password)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SCOPES = ["openid", "email", GMAIL_SEND_SCOPE]

TOKEN_TIMEOUT = httpx.Timeout(15.0, connect=10.0)
SEND_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class GoogleNotConfiguredError(AppError):
    status_code = 503


class GoogleAuthError(AppError):
    """Google refused the grant (revoked, expired, wrong scope). You need to reconnect."""

    status_code = 409


class GoogleUnavailableError(AppError):
    status_code = 503


class SendError(Exception):
    """Gmail did not confirm the send.

    `unknown=False`: the message certainly did not go out (refused, or never reached Google).
    `unknown=True`: the request may have reached Google (e.g. timeout while waiting for the
    answer). It must never be retried automatically.
    """

    def __init__(self, message: str, *, unknown: bool, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.unknown = unknown
        self.status = status


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    expires_at: datetime
    refresh_token: str | None
    scopes: list[str]
    account_email: str | None


def _client_credentials() -> tuple[str, str]:
    s = get_settings()
    if not s.google_client_id or s.google_client_secret is None:
        raise GoogleNotConfiguredError(
            "Gmail is not set up: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env "
            "(see docs/SETUP_GOOGLE.md)"
        )
    return s.google_client_id, s.google_client_secret.get_secret_value()


def is_configured() -> bool:
    s = get_settings()
    return bool(s.google_client_id and s.google_client_secret)


# ------------------------------------------------------------------ PKCE + auth URL


def new_pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) as RFC 7636 S256."""
    verifier = secrets.token_urlsafe(64)  # 86 chars, inside the 43..128 allowed
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge.rstrip(b"=").decode()


def build_auth_url(state: str, code_challenge: str) -> str:
    client_id, _ = _client_credentials()
    params = {
        "client_id": client_id,
        "redirect_uri": get_settings().google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",  # we need a refresh token
        "prompt": "consent",  # always return a refresh token, even on reconnect
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params)}"


# ------------------------------------------------------------------ tokens


def _email_from_id_token(id_token: str | None) -> str | None:
    """Read the `email` claim. The id_token came straight from Google's token endpoint
    over TLS, so (per OpenID Connect Core 3.1.3.7) its signature need not be checked."""
    if not id_token or id_token.count(".") != 2:
        return None
    payload = id_token.split(".")[1]
    try:
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, json.JSONDecodeError):
        return None
    email = data.get("email")
    return email if isinstance(email, str) and data.get("email_verified", True) else None


def _token_request(form: dict[str, str], step: str) -> dict:
    started = time.monotonic()
    try:
        with httpx.Client(timeout=TOKEN_TIMEOUT) as c:
            r = c.post(TOKEN_URL, data=form, headers={"Accept": "application/json"})
    except httpx.HTTPError as e:
        logger.warning("google token request failed", extra={"step": step,
                       "error": type(e).__name__})  # fmt: skip
        raise GoogleUnavailableError("Could not reach Google; try again in a minute") from e
    logger.info("google token request", extra={"step": step, "status": r.status_code,
                "latency_ms": int((time.monotonic() - started) * 1000)})  # fmt: skip
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code == 200 and body.get("access_token"):
        return body
    error = body.get("error") if isinstance(body, dict) else None
    if error in {"invalid_grant", "unauthorized_client", "invalid_scope"}:
        raise GoogleAuthError("Google refused access; connect Gmail again", reason=error)
    if error in {"invalid_client"}:
        raise GoogleNotConfiguredError(
            "Google rejected the client id or secret in .env; check them in Google Cloud"
        )
    if r.status_code >= 500:
        raise GoogleUnavailableError("Google is having trouble; try again in a minute")
    raise GoogleAuthError("Google refused the request; connect Gmail again", reason=error)


def _token_set(body: dict, now: datetime) -> TokenSet:
    expires_in = int(body.get("expires_in") or 3600)
    return TokenSet(
        access_token=body["access_token"],
        expires_at=now + timedelta(seconds=expires_in),
        refresh_token=body.get("refresh_token"),
        scopes=str(body.get("scope", "")).split(),
        account_email=_email_from_id_token(body.get("id_token")),
    )


def exchange_code(code: str, code_verifier: str) -> TokenSet:
    client_id, client_secret = _client_credentials()
    body = _token_request(
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": get_settings().google_redirect_uri,
        },
        "exchange",
    )
    return _token_set(body, datetime.now(UTC))


def refresh_access_token(refresh_token: str) -> TokenSet:
    client_id, client_secret = _client_credentials()
    body = _token_request(
        {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        "refresh",
    )
    return _token_set(body, datetime.now(UTC))


def revoke(token: str) -> bool:
    """Ask Google to revoke the grant. False if Google could not be reached or refused."""
    try:
        with httpx.Client(timeout=TOKEN_TIMEOUT) as c:
            r = c.post(REVOKE_URL, data={"token": token})
    except httpx.HTTPError as e:
        logger.warning("google revoke failed", extra={"error": type(e).__name__})
        return False
    logger.info("google revoke", extra={"status": r.status_code})
    # 400 invalid_token = already revoked or expired: the grant is gone either way.
    return r.status_code in (200, 400)


# ------------------------------------------------------------------ Gmail send


def _gmail_error(r: httpx.Response) -> str:
    try:
        err = r.json().get("error", {})
        msg = err.get("message") if isinstance(err, dict) else None
    except ValueError:
        msg = None
    return f"Gmail refused the email ({r.status_code}{': ' + msg[:200] if msg else ''})"


def send_raw(access_token: str, mime_bytes: bytes, thread_id: str | None = None) -> tuple[str, str]:
    """Send one RFC 2822 message. Returns (gmail message id, thread id).

    Raises SendError(unknown=False) when the email certainly did not go out, and
    SendError(unknown=True) when it may have (never retried automatically).
    """
    raw = base64.urlsafe_b64encode(mime_bytes).decode()
    started = time.monotonic()
    try:
        with httpx.Client(timeout=SEND_TIMEOUT) as c:
            r = c.post(
                SEND_URL,
                json={"raw": raw, **({"threadId": thread_id} if thread_id else {})},
                headers={"Authorization": f"Bearer {access_token}"},
            )
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
        # The connection was never made: Google cannot have received anything.
        logger.warning("gmail send not delivered", extra={"error": type(e).__name__})
        raise SendError("Could not reach Gmail; nothing was sent", unknown=False) from e
    except httpx.HTTPError as e:
        # Timeout or broken connection after the request started: outcome unknown.
        logger.warning("gmail send outcome unknown", extra={"error": type(e).__name__})
        raise SendError(
            "No answer from Gmail; the email may or may not have been sent. "
            "Check your Gmail Sent folder.",
            unknown=True,
        ) from e
    latency = int((time.monotonic() - started) * 1000)
    logger.info("gmail send", extra={"status": r.status_code, "latency_ms": latency})

    if r.status_code == 200:
        try:
            body = r.json()
        except ValueError:
            body = {}
        msg_id, thread_id = body.get("id"), body.get("threadId")
        if msg_id:
            return str(msg_id), str(thread_id or "")
        # 200 without an id: Gmail accepted something, but we have no proof.
        raise SendError("Gmail answered without a message id; check your Sent folder",
                        unknown=True, status=200)  # fmt: skip
    if r.status_code >= 500:
        # Google's own docs: a 5xx may or may not have completed. Do not assume.
        raise SendError(
            f"Gmail had an error ({r.status_code}); the email may or may not have been sent. "
            "Check your Gmail Sent folder.",
            unknown=True,
            status=r.status_code,
        )
    # 4xx: the request was refused, so nothing was sent.
    raise SendError(_gmail_error(r), unknown=False, status=r.status_code)
