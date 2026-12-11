"""Your Gmail connection: connect (OAuth + PKCE), status, fresh access token, disconnect.

Tokens are stored only as Fernet ciphertext in `oauth_connections`. The OAuth `state`
is a random nonce; the PKCE verifier and your user id travel in a short-lived, signed,
httpOnly cookie, so a callback only works in the browser session that started it.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt, encrypt
from app.core.security import JWT_ALG, _secret
from app.integrations import google
from app.integrations.google import GMAIL_SEND_SCOPE, GoogleAuthError, TokenSet
from app.models import OAuthConnection, User

PROVIDER = "google"
STATE_COOKIE = "ja_google_oauth"
STATE_TTL = timedelta(minutes=10)
REFRESH_MARGIN = timedelta(minutes=2)


class OAuthStateError(Exception):
    """The callback does not belong to a connect started by this browser session."""


@dataclass(frozen=True)
class ConnectStart:
    url: str
    cookie: str


# ------------------------------------------------------------------ connect


def start_connect(user: User, now: datetime | None = None) -> ConnectStart:
    now = now or datetime.now(UTC)
    verifier, challenge = google.new_pkce_pair()
    nonce = secrets.token_urlsafe(24)
    url = google.build_auth_url(nonce, challenge)
    cookie = jwt.encode(
        {"typ": "google_oauth", "sub": str(user.id), "nonce": nonce, "pkce": verifier,
         "iat": now, "exp": now + STATE_TTL},
        _secret(), algorithm=JWT_ALG,
    )  # fmt: skip
    return ConnectStart(url=url, cookie=cookie)


def check_state(cookie: str | None, state: str | None, user: User) -> str:
    """Return the PKCE verifier if the callback matches the connect this session started."""
    if not cookie or not state:
        raise OAuthStateError("missing")
    try:
        data = jwt.decode(cookie, _secret(), algorithms=[JWT_ALG],
                          options={"require": ["exp", "sub", "nonce", "pkce"]})  # fmt: skip
    except jwt.PyJWTError as e:
        raise OAuthStateError("invalid") from e
    if data.get("typ") != "google_oauth" or data["sub"] != str(user.id):
        raise OAuthStateError("other session")
    if not secrets.compare_digest(str(data["nonce"]), state):
        raise OAuthStateError("state mismatch")
    return str(data["pkce"])


def _connection(db: Session, user_id: uuid.UUID) -> OAuthConnection | None:
    return db.scalar(
        select(OAuthConnection).where(
            OAuthConnection.user_id == user_id, OAuthConnection.provider == PROVIDER
        )
    )


def finish_connect(db: Session, user: User, code: str, verifier: str) -> OAuthConnection:
    tokens = google.exchange_code(code, verifier)
    if GMAIL_SEND_SCOPE not in tokens.scopes:
        # Google's consent screen lets people untick a scope.
        google.revoke(tokens.refresh_token or tokens.access_token)
        raise GoogleAuthError(
            "Permission to send email was not given. Connect again and tick "
            "'Send email on your behalf'."
        )
    conn = _connection(db, user.id)
    if tokens.refresh_token is None and (conn is None or conn.refresh_token_enc is None):
        raise GoogleAuthError("Google did not give a refresh token; connect again")
    if conn is None:
        conn = OAuthConnection(user_id=user.id, provider=PROVIDER)
        db.add(conn)
    _store(conn, tokens)
    conn.revoked_at = None
    db.commit()
    db.refresh(conn)
    return conn


def _store(conn: OAuthConnection, tokens: TokenSet) -> None:
    conn.access_token_enc = encrypt(tokens.access_token)
    if tokens.refresh_token:  # a refresh answer usually has none: keep the old one
        conn.refresh_token_enc = encrypt(tokens.refresh_token)
    conn.expires_at = tokens.expires_at
    if tokens.scopes:
        conn.scopes = " ".join(sorted(tokens.scopes))
    if tokens.account_email:
        conn.account_email = tokens.account_email


# ------------------------------------------------------------------ status / token


def active_connection(db: Session, user_id: uuid.UUID) -> OAuthConnection | None:
    conn = _connection(db, user_id)
    if conn is None or conn.revoked_at is not None or conn.refresh_token_enc is None:
        return None
    return conn


def status(db: Session, user_id: uuid.UUID) -> dict:
    conn = active_connection(db, user_id)
    return {
        "configured": google.is_configured(),
        "connected": conn is not None,
        "account_email": conn.account_email if conn else None,
        "can_send": bool(conn and GMAIL_SEND_SCOPE in conn.scopes.split()),
        "connected_at": conn.updated_at if conn else None,
        "redirect_uri": get_settings().google_redirect_uri,
    }


def access_token(db: Session, conn: OAuthConnection, now: datetime | None = None) -> str:
    """A valid access token, refreshed first if it expires within 2 minutes.

    If Google refuses the refresh (revoked, or a 7-day 'Testing' app expired), the saved
    tokens are dropped so the UI shows "Connect Gmail" again.
    """
    now = now or datetime.now(UTC)
    if conn.access_token_enc and conn.expires_at and conn.expires_at - REFRESH_MARGIN > now:
        return decrypt(conn.access_token_enc)
    assert conn.refresh_token_enc is not None
    try:
        tokens = google.refresh_access_token(decrypt(conn.refresh_token_enc))
    except GoogleAuthError:
        _forget(conn, now)
        db.commit()
        raise GoogleAuthError(
            "Gmail access has expired or was removed. Connect Gmail again in Settings."
        ) from None
    _store(conn, tokens)
    db.commit()
    return tokens.access_token


def _forget(conn: OAuthConnection, now: datetime) -> None:
    conn.access_token_enc = None
    conn.refresh_token_enc = None
    conn.expires_at = None
    conn.revoked_at = now


def disconnect(db: Session, user_id: uuid.UUID) -> bool:
    """Revoke at Google, then delete the tokens here. Returns whether Google confirmed."""
    conn = _connection(db, user_id)
    if conn is None or conn.revoked_at is not None:
        return True
    token_enc = conn.refresh_token_enc or conn.access_token_enc
    revoked = True
    if token_enc:
        try:
            revoked = google.revoke(decrypt(token_enc))
        except Exception:  # noqa: BLE001 (undecryptable: nothing to revoke from here)
            revoked = False
    _forget(conn, datetime.now(UTC))
    db.commit()
    return revoked
