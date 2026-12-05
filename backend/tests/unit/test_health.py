from fastapi.testclient import TestClient

from app.api.v1.health import get_checks
from app.main import create_app


def _client(checks):
    app = create_app()
    app.dependency_overrides[get_checks] = lambda: checks
    return TestClient(app)


def _ok():
    return None


def _boom():
    raise ConnectionError("postgresql://user:hunter2@db:5432/x refused")


def test_liveness_needs_no_services():
    client = _client({"database": _boom, "redis": _boom})
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_when_all_checks_pass():
    r = _client({"database": _ok, "redis": _ok}).get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


def test_not_ready_returns_503_and_names_failed_check():
    r = _client({"database": _boom, "redis": _ok}).get("/api/v1/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"] == {"database": "error", "redis": "ok"}


def test_failed_check_does_not_leak_connection_string(capsys):
    _client({"database": _boom, "redis": _ok}).get("/api/v1/health/ready")
    out = capsys.readouterr().out
    assert "hunter2" not in out
    assert "readiness check failed" in out


def test_unhandled_error_returns_generic_500():
    app = create_app()

    @app.get("/api/v1/explode")
    def explode():
        raise RuntimeError("secret internal detail")

    r = TestClient(app, raise_server_exceptions=False).get("/api/v1/explode")
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error"}
