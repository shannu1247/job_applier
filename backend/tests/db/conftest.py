"""Database test fixtures.

A fresh `jobapplier_test` database is built once per run with the real Alembic
migrations (so migrations are tested too). Each test runs inside a transaction
that is rolled back, so tests never see each other's data.

Needs Postgres:  docker compose up -d postgres
"""

import os
from collections.abc import Iterator

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from alembic import command
from app.core.security import CSRF_HEADER, hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import User

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 3},
    )  # fmt: skip
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    except Exception as e:  # noqa: BLE001
        pytest.exit(f"Postgres is not reachable ({type(e).__name__}). "
                    "Start it with: docker compose up -d postgres", returncode=3)  # fmt: skip
    finally:
        admin.dispose()

    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
    command.upgrade(cfg, "head")

    eng = create_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    conn = engine.connect()
    trans = conn.begin()
    # Service code calls commit(); with savepoints those commits stay inside `trans`.
    session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


@pytest.fixture
def app(db: Session):
    application = create_app()

    def _request_db():
        # Each real request gets a fresh session; forget cached objects to match that.
        db.expire_all()
        yield db

    application.dependency_overrides[get_db] = _request_db
    return application


def make_user(db: Session, email: str, active: bool = True) -> User:
    user = User(email=email, password_hash=hash_password(PASSWORD), is_active=active)
    db.add(user)
    db.commit()
    return user


def login(app, email: str) -> TestClient:
    client = TestClient(app)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    client.headers[CSRF_HEADER] = r.json()["csrf_token"]
    return client


@pytest.fixture
def user(db: Session) -> User:
    return make_user(db, "alice@example.com")


@pytest.fixture
def client(app, user: User) -> TestClient:
    return login(app, user.email)


@pytest.fixture
def other_client(app, db: Session) -> TestClient:
    make_user(db, "bob@example.com")
    return login(app, "bob@example.com")


def new_job(client: TestClient, **overrides) -> dict:
    body = {
        "company_name": "Acme Inc.",
        "title": "Backend Engineer Intern",
        "job_type": "internship",
        "location": "Bengaluru",
        "application_url": "https://boards.greenhouse.io/acme/jobs/123",
        "recruiter_email": "hr@acme.example",
        **overrides,
    }
    r = client.post("/api/v1/jobs", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def new_application(client: TestClient, job_id: str, method: str = "cold_email") -> dict:
    r = client.post("/api/v1/applications", json={"job_id": job_id, "method": method})
    assert r.status_code == 201, r.text
    return r.json()
