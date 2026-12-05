import uuid
from datetime import UTC, datetime, timedelta

from app.core.security import (
    SESSION_TTL,
    create_session_token,
    decode_session_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip():
    h = hash_password("correct-horse-battery")
    assert h.startswith("$argon2")
    assert verify_password("correct-horse-battery", h)
    assert not verify_password("wrong", h)
    assert not verify_password("anything", None)
    assert not verify_password("anything", "garbage")


def test_session_token_roundtrip_and_expiry():
    uid = uuid.uuid4()
    assert decode_session_token(create_session_token(uid)) == uid
    old = create_session_token(uid, now=datetime.now(UTC) - SESSION_TTL - timedelta(seconds=5))
    assert decode_session_token(old) is None
    assert decode_session_token("not-a-jwt") is None
