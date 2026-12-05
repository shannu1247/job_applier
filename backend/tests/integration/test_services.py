"""Run with services up:  docker compose up -d   then   pytest -m integration"""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.workers.celery_app import ping

pytestmark = pytest.mark.integration


def test_readiness_with_real_postgres_and_redis():
    r = TestClient(create_app()).get("/api/v1/health/ready")
    assert r.status_code == 200, r.json()
    assert r.json()["checks"] == {"database": "ok", "redis": "ok"}


def test_celery_worker_round_trip():
    # Needs the `worker` compose service running.
    assert ping.delay().get(timeout=20) == "pong"
