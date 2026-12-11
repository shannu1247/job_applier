"""Gmail connection: connect, Google's callback, status, disconnect."""

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentUser, DbDep, get_current_user
from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.email import ConnectOut, DisconnectOut, GoogleStatus
from app.services import gmail

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations/google", tags=["integrations"])

COOKIE_PATH = "/api/v1/integrations/google"


def _back_to_app(result: str, reason: str | None = None) -> RedirectResponse:
    query = {"gmail": result, **({"reason": reason} if reason else {})}
    resp = RedirectResponse(f"{get_settings().frontend_url}/settings?{urlencode(query)}", 303)
    resp.delete_cookie(gmail.STATE_COOKIE, path=COOKIE_PATH)
    return resp


@router.get("/status", response_model=GoogleStatus)
def google_status(user: CurrentUser, db: DbDep) -> dict:
    return gmail.status(db, user.id)


@router.get("/connect", response_model=ConnectOut)
def connect(user: CurrentUser, response: Response) -> ConnectOut:
    """Start connecting: returns Google's consent URL; the browser should go there."""
    start = gmail.start_connect(user)
    response.set_cookie(
        gmail.STATE_COOKIE, start.cookie, max_age=int(gmail.STATE_TTL.total_seconds()),
        httponly=True, secure=get_settings().environment == "production",
        samesite="lax", path=COOKIE_PATH,
    )  # fmt: skip
    return ConnectOut(url=start.url)


@router.get("/callback", include_in_schema=False)
def callback(
    request: Request,
    db: DbDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Google sends the browser here. Always ends with a redirect back to Settings."""
    try:
        user = get_current_user(request, db)
    except HTTPException:
        return _back_to_app("error", "Log in to the app first, then connect Gmail again.")
    if error:  # e.g. access_denied when you press Cancel on Google's screen
        reason = "You cancelled on Google's screen." if error == "access_denied" else None
        return _back_to_app("error", reason or "Google did not give access.")
    try:
        verifier = gmail.check_state(request.cookies.get(gmail.STATE_COOKIE), state, user)
    except gmail.OAuthStateError as e:
        logger.warning("google callback state rejected", extra={"reason": str(e)})
        return _back_to_app("error", "That sign-in expired or was not started here. Try again.")
    if not code:
        return _back_to_app("error", "Google did not send a code. Try again.")
    try:
        gmail.finish_connect(db, user, code, verifier)
    except AppError as e:
        return _back_to_app("error", e.detail)
    logger.info("gmail connected")
    return _back_to_app("connected")


@router.post("/disconnect", response_model=DisconnectOut)
def disconnect(user: CurrentUser, db: DbDep) -> DisconnectOut:
    """Revoke the app's access at Google and delete the saved tokens."""
    return DisconnectOut(revoked_at_google=gmail.disconnect(db, user.id))
