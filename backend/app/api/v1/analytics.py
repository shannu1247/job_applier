"""Analytics: counts and rates from your own applications."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbDep
from app.schemas.analytics import MethodStats, StatusCount, Summary, WeekPoint
from app.services import analytics as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=Summary)
def summary(user: CurrentUser, db: DbDep) -> dict:
    return svc.summary(db, user.id)


@router.get("/timeseries", response_model=list[WeekPoint])
def timeseries(
    user: CurrentUser, db: DbDep, weeks: Annotated[int, Query(ge=1, le=svc.MAX_WEEKS)] = 12
) -> list[dict]:
    """Applications per week (Monday start), by method."""
    return svc.timeseries(db, user.id, weeks)


@router.get("/status-breakdown", response_model=list[StatusCount])
def status_breakdown(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.status_breakdown(db, user.id)


@router.get("/by-method", response_model=list[MethodStats])
def by_method(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.by_method(db, user.id)
