from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbDep
from app.core import rate_limit
from app.core.config import get_settings
from app.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    SESSION_TTL,
    create_session_token,
    new_csrf_token,
    verify_password,
)
from app.models import User
from app.schemas.auth import LoginRequest, LoginResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookies(response: Response, token: str, csrf: str) -> None:
    secure = get_settings().environment == "production"
    max_age = int(SESSION_TTL.total_seconds())
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=secure,
        samesite="lax", path="/",
    )  # fmt: skip
    # Readable by the frontend so it can echo it in the X-CSRF-Token header.
    response.set_cookie(
        CSRF_COOKIE, csrf, max_age=max_age, httponly=False, secure=secure,
        samesite="lax", path="/",
    )  # fmt: skip


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request, response: Response, db: DbDep) -> LoginResponse:
    ip = request.client.host if request.client else "unknown"
    rate_limit.hit(f"login:ip:{ip}", rate_limit.LOGIN_PER_IP, "login attempts")
    rate_limit.hit(f"login:email:{rate_limit.hashed(body.email)}", rate_limit.LOGIN_PER_EMAIL,
                   "login attempts")  # fmt: skip
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    ok = verify_password(body.password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    csrf = new_csrf_token()
    _set_session_cookies(response, create_session_token(user.id), csrf)
    return LoginResponse(user=UserOut.model_validate(user), csrf_token=csrf)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(_: CurrentUser, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user
