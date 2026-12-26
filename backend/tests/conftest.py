import os

# Must be set before importing app modules
os.environ["APP_ENV"] = "testing"
os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://queueflow@127.0.0.1:54329/queueflow_test"
)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:63799/0")
os.environ["SECRET_KEY"] = "test-secret-key-for-pytest-only-must-be-32-plus-chars"
os.environ["COOKIE_SECURE"] = "false"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import SessionLocal, engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    """Apply Alembic migrations cleanly to queueflow_test once per session."""
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.commit()
    command.upgrade(alembic_cfg, "head")
    yield
    engine.dispose()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def register_org(
    client: TestClient,
    *,
    email: str,
    password: str = "StrongPass!2026",
    full_name: str = "Test Owner",
    business_name: str = "Test Clinic",
    timezone: str = "Africa/Addis_Ababa",
    currency: str = "ETB",
) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "business_name": business_name,
            "default_timezone": timezone,
            "default_currency": currency,
            "preferred_language": "en",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def auth_headers(token: str, org_id: str | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id:
        headers["X-Organization-Id"] = org_id
    return headers
