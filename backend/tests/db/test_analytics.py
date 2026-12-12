"""Phase 12: analytics on a hand-made set of applications with known answers."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.models import Application
from app.models.enums import PipelineStatus
from app.services import analytics as svc
from tests.db.conftest import new_application, new_job

A = "/api/v1/analytics"
TODAY = date(2026, 12, 9)  # a Wednesday; its week starts Monday 7 December


def make(client, db, n, method, *, applied_on=None, outcome=None):
    job = new_job(client, company_name=f"Co{n}", title=f"Role {n}",
                  application_url=f"https://example.com/jobs/{n}")  # fmt: skip
    app = new_application(client, job["id"], method)
    row = db.get(Application, app["id"])
    if applied_on:
        when = datetime(applied_on.year, applied_on.month, applied_on.day, 10, tzinfo=UTC)
        if method == "cold_email":
            row.email_sent, row.email_sent_at = True, when
            row.pipeline_status = PipelineStatus.EMAIL_SENT
        else:
            row.submitted, row.submitted_at = True, when
            row.pipeline_status = PipelineStatus.APPLICATION_SUBMITTED
        row.date_applied = applied_on
    db.commit()
    if outcome:
        r = client.patch(f"/api/v1/applications/{app['id']}/outcome", json={"outcome": outcome})
        assert r.status_code == 200, r.text
    return app


@pytest.fixture
def data(client, db):
    w0 = TODAY  # this week
    w1 = TODAY - timedelta(days=7)  # last week
    make(client, db, 1, "cold_email", applied_on=w0, outcome="recruiter_replied")
    make(client, db, 2, "cold_email", applied_on=w0)
    make(client, db, 3, "cold_email", applied_on=w1, outcome="interview_scheduled")
    make(client, db, 4, "website", applied_on=w1, outcome="rejected")
    make(client, db, 5, "website", applied_on=w1, outcome="no_response")
    make(client, db, 6, "cold_email", applied_on=TODAY - timedelta(days=100))  # outside 12 weeks
    make(client, db, 7, "cold_email")  # tracked, never sent: not applied


def test_summary_numbers(client, db, user, data):
    s = svc.summary(db, user.id, now=datetime(2026, 12, 9, 12, tzinfo=UTC))
    assert s["tracked"] == 7
    assert s["applied"] == 6
    assert s["cold_emails_sent"] == 4 and s["websites_submitted"] == 2
    assert s["responded"] == 3  # replied, interview, rejected (no_response does not count)
    assert s["response_rate"] == 50  # 3 of 6
    assert s["interviews"] == 1 and s["interview_rate"] == 17  # 1 of 6 = 16.7
    assert s["rejected"] == 1 and s["selected"] == 0
    assert s["awaiting"] == 2  # apps 2 and 6 still pending
    assert s["applied_last_7_days"] == 2  # both on 9 Dec (2 Dec is exactly 7 days ago)


def test_timeseries_weeks_and_zeros(db, user, data):
    pts = svc.timeseries(db, user.id, weeks=3, today=TODAY)
    assert [p["week_start"] for p in pts] == [date(2026, 11, 23), date(2026, 11, 30),
                                             date(2026, 12, 7)]  # fmt: skip
    assert pts[0] == {"week_start": date(2026, 11, 23), "cold_email": 0, "website": 0,
                      "responded": 0}  # fmt: skip
    assert (pts[1]["cold_email"], pts[1]["website"], pts[1]["responded"]) == (1, 2, 2)
    assert (pts[2]["cold_email"], pts[2]["website"], pts[2]["responded"]) == (2, 0, 1)
    assert len(svc.timeseries(db, user.id, weeks=12, today=TODAY)) == 12


def test_breakdowns(client, data):
    rows = {r["status"]: r["count"] for r in client.get(f"{A}/status-breakdown").json()}
    assert rows == {"recruiter_replied": 1, "email_sent": 2, "interview_scheduled": 1,
                    "rejected": 1, "no_response": 1, "interested": 1}  # fmt: skip
    by = {r["method"]: r for r in client.get(f"{A}/by-method").json()}
    assert by["cold_email"] == {"method": "cold_email", "applied": 4, "responded": 2,
                                "response_rate": 50}  # fmt: skip
    assert by["website"]["applied"] == 2 and by["website"]["response_rate"] == 50


def test_empty_user_has_no_rates(client, other_client, data):
    s = other_client.get(f"{A}/summary").json()
    assert s["applied"] == 0 and s["response_rate"] is None and s["interview_rate"] is None
    assert other_client.get(f"{A}/status-breakdown").json() == []
    pts = other_client.get(f"{A}/timeseries", params={"weeks": 4}).json()
    assert len(pts) == 4 and all(p["cold_email"] == p["website"] == 0 for p in pts)


def test_api_limits(client):
    assert client.get(f"{A}/timeseries", params={"weeks": 0}).status_code == 422
    assert client.get(f"{A}/timeseries", params={"weeks": 53}).status_code == 422
    assert client.get(f"{A}/summary").status_code == 200
