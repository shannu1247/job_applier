"""Analytics (Phase 12): counts and rates from your own applications. No guessing.

Definitions (shown in the UI too):
- Applied = a cold email Gmail accepted (or you confirmed) or a confirmed website
  submission. Only these count; drafts, failed and unclear attempts do not.
- Responded = an applied application whose outcome is anything but Pending and
  No Response (recruiter replied, assessment, interview, rejected, selected).
- Rates are out of applied, rounded to whole percent; None when nothing was applied.
- Outcomes are the *current* outcome you set: an interview that later became a
  rejection counts as rejected.
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.status import display_status
from app.models import Application, AutomationRun, Email, Followup
from app.models.enums import (
    ApplicationMethod,
    AutomationStatus,
    EmailStatus,
    FollowupStatus,
    Outcome,
)

RESPONDED = {
    Outcome.RECRUITER_REPLIED,
    Outcome.ASSESSMENT_RECEIVED,
    Outcome.INTERVIEW_SCHEDULED,
    Outcome.REJECTED,
    Outcome.SELECTED,
}
INTERVIEWED = {Outcome.INTERVIEW_SCHEDULED, Outcome.SELECTED}
MAX_WEEKS = 52


def _apps(db: Session, user_id: uuid.UUID) -> list[Application]:
    return list(db.scalars(select(Application).where(Application.user_id == user_id)).unique())


def _applied(a: Application) -> bool:
    return a.email_sent or a.submitted


def _outcome(a: Application) -> Outcome:
    return a.outcome.outcome if a.outcome else Outcome.PENDING


def _rate(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def _day_applied(a: Application) -> date | None:
    if a.date_applied:
        return a.date_applied
    when = a.email_sent_at or a.submitted_at
    return when.date() if when else None


def summary(db: Session, user_id: uuid.UUID, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    apps = _apps(db, user_id)
    applied = [a for a in apps if _applied(a)]
    outcomes = Counter(_outcome(a) for a in applied)
    responded = sum(n for o, n in outcomes.items() if o in RESPONDED)
    interviews = sum(n for o, n in outcomes.items() if o in INTERVIEWED)
    week_ago = (now - timedelta(days=7)).date()
    followups_due = db.scalar(
        select(func.count()).select_from(Followup).where(
            Followup.user_id == user_id,
            Followup.status.in_((FollowupStatus.SCHEDULED, FollowupStatus.DRAFTED)),
            Followup.due_at <= now,
        )
    ) or 0  # fmt: skip
    emails_to_check = db.scalar(
        select(func.count()).select_from(Email).where(
            Email.user_id == user_id, Email.status == EmailStatus.NEEDS_CHECK
        )
    ) or 0  # fmt: skip
    runs_to_check = db.scalar(
        select(func.count()).select_from(AutomationRun).where(
            AutomationRun.user_id == user_id,
            AutomationRun.status == AutomationStatus.UNCONFIRMED,
        )
    ) or 0  # fmt: skip
    return {
        "tracked": len(apps),
        "applied": len(applied),
        "applied_last_7_days": sum(1 for a in applied if (_day_applied(a) or date.min) > week_ago),
        "cold_emails_sent": sum(1 for a in applied if a.method == ApplicationMethod.COLD_EMAIL),
        "websites_submitted": sum(1 for a in applied if a.method == ApplicationMethod.WEBSITE),
        "responded": responded,
        "response_rate": _rate(responded, len(applied)),
        "interviews": interviews,
        "interview_rate": _rate(interviews, len(applied)),
        "selected": outcomes.get(Outcome.SELECTED, 0),
        "rejected": outcomes.get(Outcome.REJECTED, 0),
        "awaiting": outcomes.get(Outcome.PENDING, 0),
        "followups_due": followups_due,
        "needs_check": emails_to_check + runs_to_check,
    }


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def timeseries(
    db: Session, user_id: uuid.UUID, weeks: int = 12, today: date | None = None
) -> list[dict]:
    """Applications per week (Monday start), split by method, oldest first, zeros included."""
    weeks = max(1, min(weeks, MAX_WEEKS))
    today = today or datetime.now(UTC).date()
    last = _monday(today)
    starts = [last - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    rows = {s: {"week_start": s, "cold_email": 0, "website": 0, "responded": 0} for s in starts}
    for a in _apps(db, user_id):
        d = _day_applied(a) if _applied(a) else None
        if d is None:
            continue
        row = rows.get(_monday(d))
        if row is None:
            continue
        row["cold_email" if a.method == ApplicationMethod.COLD_EMAIL else "website"] += 1
        if _outcome(a) in RESPONDED:
            row["responded"] += 1
    return list(rows.values())


def status_breakdown(db: Session, user_id: uuid.UUID) -> list[dict]:
    """Every tracked application by its dashboard status (your outcome wins over progress)."""
    counts = Counter(display_status(a.pipeline_status, _outcome(a)) for a in _apps(db, user_id))
    return [{"status": s, "count": n} for s, n in counts.most_common()]


def by_method(db: Session, user_id: uuid.UUID) -> list[dict]:
    """Applied and responded per method, for the response-rate comparison."""
    out = []
    apps = [a for a in _apps(db, user_id) if _applied(a)]
    for m in ApplicationMethod:
        mine = [a for a in apps if a.method == m]
        resp = sum(1 for a in mine if _outcome(a) in RESPONDED)
        out.append({"method": m.value, "applied": len(mine), "responded": resp,
                    "response_rate": _rate(resp, len(mine))})  # fmt: skip
    return out
