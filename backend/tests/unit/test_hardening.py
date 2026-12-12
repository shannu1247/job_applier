"""Phase 13: security headers and production start-up checks."""

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.main import SECURITY_HEADERS, check_production, create_app


def test_security_headers_on_every_response():
    c = TestClient(create_app())
    for path in ("/api/v1/health", "/api/v1/nope"):
        r = c.get(path)
        for k, v in SECURITY_HEADERS.items():
            assert r.headers[k] == v
    assert "Strict-Transport-Security" not in c.get("/api/v1/health").headers
    assert "Content-Security-Policy" not in c.get("/docs").headers  # dev docs keep working


def _prod(**kw) -> Settings:
    base = {"environment": "production", "jwt_secret": SecretStr("s" * 40),
            "cors_origins": ["https://jobs.example.com"], "rate_limit_enabled": True}  # fmt: skip
    return Settings(**{**base, **kw})


def test_production_checks():
    check_production(_prod())  # fine
    check_production(Settings(environment="development", jwt_secret=None))  # dev is not checked
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        check_production(_prod(jwt_secret=SecretStr("short")))
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        check_production(_prod(cors_origins=["*"]))
    with pytest.raises(RuntimeError, match="RATE_LIMIT_ENABLED"):
        check_production(_prod(rate_limit_enabled=False))
