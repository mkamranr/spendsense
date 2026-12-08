import os

# Like production: migrations as the owner, the app as the least-privilege role, so
# every test runs under PostgreSQL row-level security.
OWNER_URL = os.environ.setdefault(
    "SPENDSENSE_MIGRATION_DATABASE_URL", "postgresql+psycopg://spendsense:spendsense@localhost:5432/spendsense_test"
)
os.environ.setdefault(
    "SPENDSENSE_DATABASE_URL", "postgresql+psycopg://spendsense_app:spendsense-app-test@localhost:5432/spendsense_test"
)
os.environ["SPENDSENSE_ENVIRONMENT"] = "test"
os.environ.setdefault("SPENDSENSE_JWT_SECRET", "test-only-secret-padded-to-32-bytes-or-more")
os.environ["SPENDSENSE_PROCESS_INLINE"] = "true"
os.environ.setdefault("SPENDSENSE_ENCRYPTION_KEY", "0f4n0dFTLvqF0Hb4f7rPUz8n7JbLz0Gm4l3vTq9yK1E=")
import tempfile  # noqa: E402

os.environ["SPENDSENSE_STORAGE_DIR"] = tempfile.mkdtemp(prefix="spendsense-test-")

import itertools  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core.database import system_session  # noqa: E402
from app.main import app  # noqa: E402
from app.services.auth_service import login_limiter  # noqa: E402

_counter = itertools.count()
owner_engine = create_engine(OWNER_URL)  # for test setup/inspection only; bypasses RLS


@pytest.fixture(scope="session", autouse=True)
def _migrate():
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    from app import db_roles
    from app.categorization.merchants import sync_builtin_merchants

    assert db_roles.main() == 0
    with system_session() as db:
        sync_builtin_merchants(db)
    yield


@pytest.fixture(autouse=True)
def _clean():
    yield
    with owner_engine.begin() as conn:
        # Built-in merchants (user_id IS NULL) must survive between tests.
        conn.execute(text(
            "TRUNCATE transactions, statements, categorization_events, categorization_rules, user_merchant_settings, "
            "credit_cards, categories, refresh_tokens, audit_logs, ai_providers, user_ai_settings, ai_insights, recurring_payments, notifications, notification_settings, reports CASCADE"
        ))
        conn.execute(text("DELETE FROM merchant_aliases WHERE user_id IS NOT NULL"))
        conn.execute(text("DELETE FROM merchants WHERE user_id IS NOT NULL"))
        conn.execute(text("DELETE FROM users"))
    login_limiter._hits.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def register(client: TestClient, email: str | None = None, password: str = "correct-horse-battery") -> dict:
    email = email or f"user{next(_counter)}@example.com"
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Alex Test"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client: TestClient) -> dict:
    return register(client)
