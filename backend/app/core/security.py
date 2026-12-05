"""Passwords (argon2) and session tokens (JWT in an httpOnly cookie)."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

SESSION_COOKIE = "ja_session"
CSRF_COOKIE = "ja_csrf"
CSRF_HEADER = "X-CSRF-Token"
SESSION_TTL = timedelta(hours=12)
JWT_ALG = "HS256"
MIN_PASSWORD_LENGTH = 10

_hasher = PasswordHasher()
# Used when the email is unknown, so login takes the same time either way.
_DUMMY_HASH = _hasher.hash("not-a-real-password-" + secrets.token_hex(8))


class MissingSecretError(RuntimeError):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def _secret() -> str:
    secret = get_settings().jwt_secret
    if secret is None or len(secret.get_secret_value()) < 32:
        raise MissingSecretError("JWT_SECRET is missing or shorter than 32 characters in .env")
    return secret.get_secret_value()


def create_session_token(user_id: uuid.UUID, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    payload = {"sub": str(user_id), "iat": now, "exp": now + SESSION_TTL, "typ": "session"}
    return jwt.encode(payload, _secret(), algorithm=JWT_ALG)


def decode_session_token(token: str) -> uuid.UUID | None:
    """Return the user id, or None for any invalid/expired/tampered token."""
    try:
        payload = jwt.decode(
            token, _secret(), algorithms=[JWT_ALG], options={"require": ["exp", "sub"]}
        )
        if payload.get("typ") != "session":
            return None
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError):
        return None


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)
