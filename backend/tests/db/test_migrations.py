import os

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.models import Base


def test_models_match_migrations(engine):
    """If this fails, a model changed without a migration: run `alembic revision --autogenerate`."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_cli_rejects_short_password():
    import pytest

    from app.cli import create_user

    assert os.environ["DATABASE_URL"].endswith("jobapplier_test")
    with pytest.raises(ValueError, match="at least"):
        create_user("short@example.com", "short")


def test_cli_rejects_emails_the_login_form_would_reject():
    import pytest

    from app.cli import create_user

    with pytest.raises(ValueError, match="Invalid email"):
        create_user("someone@example.invalid", "long-enough-password")
