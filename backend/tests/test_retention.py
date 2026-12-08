"""Spec §17.4: retention and deletion controls, plus the maintenance job."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import system_session
from tests.conftest import owner_engine
from app.models import Statement
from app.services import retention_service
from tests import fixtures
from tests.conftest import register
from tests.test_statements import upload

PW = "correct-horse-battery"


def files_of(user_dir_hint: str = "") -> list[Path]:
    return [p for p in Path(get_settings().storage_dir).rglob("*") if p.is_file() and user_dir_hint in str(p)]


def imported(client: TestClient, auth: dict, name: str = "a.csv", data: bytes | None = None) -> dict:
    st = upload(client, auth, name, data or fixtures.statement_csv([("2025-11-02", "CARREFOUR DUBAI", "120.00")]))
    r = client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={})
    assert r.status_code == 200, r.text
    return r.json()["statement"]


def me(client: TestClient, auth: dict) -> dict:
    return client.get("/api/v1/auth/me", headers=auth).json()


def test_delete_original_right_after_import(client: TestClient, auth: dict):
    r = client.put("/api/v1/users/me/retention", headers=auth, json={"statement_retention_days": 0})
    assert r.status_code == 200 and r.json() == {"statement_retention_days": 0, "files_deleted": 0}
    st = imported(client, auth)
    assert st["has_file"] is False
    assert client.get(f"/api/v1/statements/{st['id']}/file", headers=auth).status_code == 404
    assert client.get("/api/v1/transactions", headers=auth).json()["total"] == 1  # transactions are kept
    assert me(client, auth)["statement_retention_days"] == 0


def test_retention_applies_to_existing_statements_and_by_age(client: TestClient, auth: dict):
    st = imported(client, auth)
    assert st["has_file"]
    r = client.put("/api/v1/users/me/retention", headers=auth, json={"statement_retention_days": 30})
    assert r.json()["files_deleted"] == 0  # imported just now: still inside 30 days
    with system_session() as db:
        db.execute(text("UPDATE statements SET imported_at = now() - interval '31 days'"))
        db.commit()
        assert retention_service.run_maintenance(db)["statement_files"] == 1
    assert client.get(f"/api/v1/statements/{st['id']}", headers=auth).json()["has_file"] is False
    assert client.get("/api/v1/transactions", headers=auth).json()["total"] == 1


def test_retention_only_accepts_offered_periods(client: TestClient, auth: dict):
    assert client.put("/api/v1/users/me/retention", headers=auth, json={"statement_retention_days": 3}).status_code == 400
    r = client.put("/api/v1/users/me/retention", headers=auth, json={"statement_retention_days": None})
    assert r.status_code == 200 and r.json()["statement_retention_days"] is None


def test_maintenance_expires_locked_uploads_reports_and_tokens(client: TestClient, auth: dict):
    locked = upload(client, auth, "l.pdf", fixtures.locked_pdf())
    fresh = upload(client, auth, "l2.pdf", fixtures.locked_pdf())
    imported(client, auth)
    rep = client.post("/api/v1/reports/generate", headers=auth, json={"report_type": "transactions", "format": "csv"}).json()
    with system_session() as db:
        db.execute(text("UPDATE statements SET created_at = now() - interval '8 days' WHERE id = :i"), {"i": locked["id"]})
        db.execute(text("UPDATE reports SET created_at = now() - interval '31 days'"))
        db.execute(text("UPDATE refresh_tokens SET revoked_at = now() - interval '40 days'"))
        db.commit()
        out = retention_service.run_maintenance(db)
        assert out["locked_uploads"] == 1 and out["reports"] == 1 and out["refresh_tokens"] >= 1
        ids = {str(i) for i in db.scalars(select(Statement.id))}
    assert locked["id"] not in ids and fresh["id"] in ids
    assert client.get(f"/api/v1/reports/{rep['id']}", headers=auth).status_code == 404
    assert not list(Path(get_settings().storage_dir).rglob(f"{locked['id']}.*"))


def test_maintenance_runs_once_at_a_time():
    with system_session() as a, system_session() as b:
        a.execute(text("SELECT pg_advisory_lock(:k)"), {"k": retention_service._MAINTENANCE_LOCK})
        try:
            assert retention_service.run_maintenance(b) == {"skipped": 1}
        finally:
            a.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": retention_service._MAINTENANCE_LOCK})


def test_delete_all_financial_data_keeps_account_and_preferences(client: TestClient, auth: dict):
    card = client.post("/api/v1/cards", headers=auth, json={"bank_name": "ADCB", "card_name": "TP", "last_four_digits": "1234", "card_network": "Visa"}).json()
    imported(client, auth)
    upload(client, auth, "x.pdf", fixtures.aed_pdf())
    cat = client.post("/api/v1/categories", headers=auth, json={"name": "Hobbies"}).json()
    uid = me(client, auth)["id"]
    assert files_of(uid)

    other = register(client)
    imported(client, other, "b.csv")

    assert client.post("/api/v1/users/me/delete-financial-data", headers=auth, json={"password": "nope"}).status_code == 403
    r = client.post("/api/v1/users/me/delete-financial-data", headers=auth, json={"password": PW})
    assert r.status_code == 200 and r.json()["statements"] == 2
    assert client.get("/api/v1/transactions", headers=auth).json()["total"] == 0
    assert client.get("/api/v1/statements", headers=auth).json() == []
    assert client.get(f"/api/v1/cards/{card['id']}", headers=auth).status_code == 404
    assert any(c["id"] == cat["id"] for c in client.get("/api/v1/categories", headers=auth).json())
    assert me(client, auth)["id"] == uid and not files_of(uid)
    assert client.get("/api/v1/transactions", headers=other).json()["total"] == 1  # nobody else is touched


def test_delete_account_removes_files(client: TestClient, auth: dict):
    imported(client, auth)
    uid = me(client, auth)["id"]
    assert files_of(uid)
    assert client.request("DELETE", "/api/v1/users/me", headers=auth, json={"password": PW}).status_code == 204
    assert not files_of(uid)
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM statements")).scalar() == 0
    _ = datetime.now(UTC) - timedelta(days=1)
