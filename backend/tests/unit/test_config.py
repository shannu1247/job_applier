import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_defaults_load_without_secrets():
    s = Settings(_env_file=None)
    assert s.groq_api_key is None
    assert s.database_url.startswith("postgresql+psycopg://")


def test_cors_origins_accepts_comma_list(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    assert Settings(_env_file=None).cors_origins == ["http://a.test", "http://b.test"]


def test_secret_is_not_shown_in_repr(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_abcdefghijklmnopqrstuvwxyz123456")
    s = Settings(_env_file=None)
    assert "gsk_" not in repr(s)
    assert s.groq_api_key.get_secret_value().startswith("gsk_")


def test_bad_log_level_rejected(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
