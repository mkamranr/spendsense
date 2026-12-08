"""Spec §22 security tests: unauthorized and cross-user access across every route,
PostgreSQL row-level security, malicious uploads, injection and path traversal."""

import io
import uuid
import zipfile

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.config import get_settings
from app.core.database import SessionLocal, scope_to_user, system_session
from app.main import app
from tests import fixtures
from tests.conftest import owner_engine, register
from tests.test_statements import upload

PUBLIC = {"/api/health", "/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/logout"}


def _routes() -> list[tuple[str, str, str]]:
    out = []
    for r in app.routes:
        if isinstance(r, APIRoute):
            path = r.path
            for p in r.param_convertors:
                path = path.replace("{" + p + "}", str(uuid.uuid4()))
            out += [(m, r.path, path) for m in sorted(r.methods)]
    return out


def test_every_route_requires_authentication(client: TestClient):
    open_routes = {(m, tpl) for m, tpl, path in _routes() if client.request(m, path, json={}).status_code != 401}
    assert {tpl for _, tpl in open_routes} <= PUBLIC, open_routes
    bad = {"Authorization": "Bearer not-a-token"}
    assert client.get("/api/v1/transactions", headers=bad).status_code == 401
    forged = {"Authorization": "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0."}  # alg=none
    assert client.get("/api/v1/transactions", headers=forged).status_code == 401


def _owned_ids(client: TestClient, auth: dict) -> dict[str, str]:
    card = client.post("/api/v1/cards", headers=auth, json={"bank_name": "ADCB", "card_name": "TP", "last_four_digits": "1234", "card_network": "Visa"}).json()
    st = upload(client, auth, "a.csv", fixtures.statement_csv([("2025-11-02", "CARREFOUR DUBAI", "120.00")]))
    txn = client.get(f"/api/v1/statements/{st['id']}/preview", headers=auth).json()["transactions"][0]
    cat = client.post("/api/v1/categories", headers=auth, json={"name": "Hobbies"}).json()
    rep = client.post("/api/v1/reports/generate", headers=auth, json={"report_type": "transactions", "format": "csv"}).json()
    return {"card": card["id"], "statement": st["id"], "transaction": txn["id"], "category": cat["id"], "report": rep["id"]}


def test_no_route_reaches_another_users_records(client: TestClient):
    owner, intruder = register(client), register(client)
    ids = _owned_ids(client, owner)
    leaks = []
    for m, tpl, _ in _routes():
        if not any(k in tpl for k in ("{statement_id}", "{card_id}", "{transaction_id}", "{txn_id}", "{category_id}", "{rid}")):
            continue
        path = (tpl.replace("{statement_id}", ids["statement"]).replace("{card_id}", ids["card"])
                .replace("{transaction_id}", ids["transaction"]).replace("{txn_id}", ids["transaction"])
                .replace("{category_id}", ids["category"]).replace("{rid}", ids["report"]))
        if "{" in path:
            continue
        r = client.request(m, path, headers=intruder, json={})
        if r.status_code not in (404, 422) or ids["statement"] in r.text:
            leaks.append((m, tpl, r.status_code))
    assert not leaks, leaks
    # The owner still has everything.
    assert client.get(f"/api/v1/statements/{ids['statement']}", headers=owner).status_code == 200


# ---------------------------------------------------------------- row-level security

def test_application_connects_as_least_privilege_role():
    with SessionLocal() as db:
        role, superuser, bypass = db.execute(text(
            "SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    assert role == "spendsense_app" and not superuser and not bypass
    with SessionLocal() as db, pytest.raises(ProgrammingError):
        db.execute(text("TRUNCATE transactions"))
    with SessionLocal() as db, pytest.raises(ProgrammingError):
        db.execute(text("DROP TABLE transactions"))
    with SessionLocal() as db, pytest.raises(ProgrammingError):
        db.execute(text("UPDATE alembic_version SET version_num = 'x'"))


def test_row_level_security_isolates_users_in_the_database(client: TestClient):
    a, b = register(client), register(client)
    _owned_ids(client, a)
    upload(client, b, "b.csv", fixtures.statement_csv([("2025-11-03", "LULU", "50.00")]))
    a_id = client.get("/api/v1/auth/me", headers=a).json()["id"]
    b_id = client.get("/api/v1/auth/me", headers=b).json()["id"]

    with owner_engine.connect() as conn:  # the data really is there
        assert conn.execute(text("SELECT count(DISTINCT user_id) FROM transactions")).scalar() == 2

    with SessionLocal() as db:  # no scope: nothing per-user is visible (fails closed)
        for table in ("transactions", "statements", "users", "credit_cards", "audit_logs"):
            assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
        assert db.execute(text("SELECT count(*) FROM merchants WHERE user_id IS NULL")).scalar() > 100  # built-ins stay readable

    with SessionLocal() as db:
        scope_to_user(db, uuid.UUID(a_id))
        # A query with no user filter at all still only returns A's rows.
        assert {str(u) for (u,) in db.execute(text("SELECT DISTINCT user_id FROM transactions"))} == {a_id}
        assert db.execute(text("SELECT count(*) FROM users")).scalar() == 1
        assert db.execute(text("UPDATE transactions SET original_description = 'x' WHERE user_id = :b"), {"b": b_id}).rowcount == 0
        assert db.execute(text("DELETE FROM statements WHERE user_id = :b"), {"b": b_id}).rowcount == 0
        assert db.execute(text("DELETE FROM merchants WHERE user_id IS NULL")).rowcount == 0  # built-ins are read-only
        with pytest.raises(DBAPIError):  # can't write rows for someone else
            db.execute(text("INSERT INTO credit_cards (id, user_id, bank_name, card_name, last_four_digits, card_network, "
                            "currency, is_active, created_at, updated_at) VALUES (gen_random_uuid(), :b, 'X', 'Y', '9999', "
                            "'Visa', 'AED', true, now(), now())"), {"b": b_id})
        db.rollback()

    with system_session() as db:
        assert db.execute(text("SELECT count(DISTINCT user_id) FROM transactions")).scalar() == 2


def test_policies_cover_every_user_table():
    with owner_engine.connect() as conn:
        tables = set(conn.execute(text(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name = 'user_id'")).scalars())
        tables.add("users")
        protected = set(conn.execute(text(
            "SELECT relname FROM pg_class WHERE relrowsecurity AND relnamespace = 'public'::regnamespace")).scalars())
    assert tables <= protected, tables - protected


# ---------------------------------------------------------------- uploads

def _post(client: TestClient, auth: dict, name: str, data: bytes):
    return client.post("/api/v1/statements/upload", headers=auth, files={"file": (name, data)})


def test_malicious_uploads_are_rejected(client: TestClient, auth: dict):
    exe = b"MZ\x90\x00" + b"\x00" * 200
    assert _post(client, auth, "statement.pdf", exe).status_code == 400  # extension lies
    assert _post(client, auth, "statement.exe", exe).status_code == 400
    assert _post(client, auth, "statement.html", b"<script>alert(1)</script>").status_code == 400
    assert _post(client, auth, "statement.svg", b"<svg onload=alert(1)>").status_code == 400

    bomb = io.BytesIO()  # 200 MB of zeros, compressed to ~200 KB, dressed as a workbook
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", b"\0" * 200 * 1024 * 1024)
    r = _post(client, auth, "bomb.xlsx", bomb.getvalue())
    assert r.status_code == 400 and "large" in r.json()["error"]["message"]

    slip = io.BytesIO()  # zip-slip entry names
    with zipfile.ZipFile(slip, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("../../etc/cron.d/evil", "x")
    assert _post(client, auth, "slip.xlsx", slip.getvalue()).status_code == 400

    big = b"%PDF-1.4\n" + b"0" * (10 * 1024 * 1024 + 10)
    assert _post(client, auth, "big.pdf", big).status_code == 400


def test_filenames_cannot_traverse_or_inject(client: TestClient, auth: dict):
    from pathlib import Path

    csv = fixtures.statement_csv([("2025-11-02", "CARREFOUR DUBAI", "120.00")])
    st = upload(client, auth, "../../../../etc/passwd<script>.csv", csv)
    assert st["original_filename"] == "passwdscript.csv"
    root = Path(get_settings().storage_dir).resolve()
    stored = list(root.rglob(f"{st['id']}.*"))
    assert len(stored) == 1 and stored[0].resolve().is_relative_to(root)
    r = client.get(f"/api/v1/statements/{st['id']}/file", headers=auth)
    assert r.status_code == 200 and r.headers["content-security-policy"].startswith("sandbox")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["content-type"].startswith("text/csv")
    assert "<" not in r.headers["content-disposition"] and ".." not in r.headers["content-disposition"]

    from app.services import storage

    for evil in ("../escape.txt", "/etc/passwd", "a/../../b"):
        with pytest.raises(ValueError):
            storage.read(evil)


def test_malformed_pdf_fails_cleanly(client: TestClient, auth: dict):
    st = upload(client, auth, "broken.pdf", b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R >>\n%%EOF garbage \xff\xfe")
    s = client.get(f"/api/v1/statements/{st['id']}", headers=auth).json()
    assert s["processing_status"] == "failed" and "Traceback" not in (s["error_message"] or "")


# ---------------------------------------------------------------- injection

@pytest.mark.parametrize("payload", ["' OR '1'='1", "'; DROP TABLE transactions; --", "%' UNION SELECT password_hash FROM users --", "\\x00"])
def test_sql_injection_in_filters_and_search(client: TestClient, auth: dict, payload: str):
    other = register(client)
    upload(client, other, "o.csv", fixtures.statement_csv([("2025-11-02", "SECRET MERCHANT", "999.00")]))
    for path in (f"/api/v1/transactions?search={payload}", f"/api/v1/merchants?search={payload}",
                 f"/api/v1/transactions?sort={payload}", f"/api/v1/analytics/overview?currency={payload}"):
        r = client.get(path, headers=auth)
        assert r.status_code in (200, 400, 422), (path, r.status_code)
        assert "SECRET" not in r.text and "argon2" not in r.text
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT to_regclass('public.transactions')")).scalar() is not None


def test_api_responses_are_not_cached(client: TestClient, auth: dict):
    r = client.get("/api/v1/transactions", headers=auth)
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_oversized_pdf_pages_render_within_a_memory_budget():
    from app.parsers.extractors import MAX_OCR_PIXELS, _ocr_dpi

    assert _ocr_dpi(595, 842) == 300  # A4 keeps full quality
    w = h = 14_400  # the largest page PDF allows: 200 x 200 inches
    dpi = _ocr_dpi(w, h)
    assert (w / 72 * dpi) * (h / 72 * dpi) <= MAX_OCR_PIXELS
