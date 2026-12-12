"""Shared FastAPI dependencies: DB session, current user, CSRF check."""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.security import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, decode_session_token
from app.db.session import get_db
from app.models import User

DbDep = Annotated[Session, Depends(get_db)]

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_current_user(request: Request, db: DbDep) -> User:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    token = request.cookies.get(SESSION_COOKIE)
    user_id = decode_session_token(token) if token else None
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized

    # Double-submit CSRF check: the header must match the readable CSRF cookie.
    if request.method in _UNSAFE_METHODS:
        cookie = request.cookies.get(CSRF_COOKIE, "")
        header = request.headers.get(CSRF_HEADER, "")
        if not cookie or not secrets.compare_digest(cookie, header):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF token missing or invalid")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def rate_limited(scope: str, rule_name: str, what: str) -> object:
    """Route dependency: count this call against the user's limit for `scope`.

    The rule (limit, window) is read from app.core.rate_limit at call time.
    """

    def check(user: CurrentUser) -> None:
        rate_limit.hit(f"{scope}:{user.id}", getattr(rate_limit, rule_name), what)

    return Depends(check)


LimitLLM = rate_limited("llm", "LLM", "AI requests")
LimitSend = rate_limited("send", "SEND", "sends and submissions")
LimitUpload = rate_limited("upload", "UPLOAD", "uploads")
