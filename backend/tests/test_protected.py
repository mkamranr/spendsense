"""Password-protected statements: the system asks for the password, stores only the
unlocked copy, and never keeps the password anywhere."""

import os
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from tests.conftest import owner_engine
from app.services.statement_service import unlock_limiter
from tests import fixtures
from tests.conftest import register
from tests.test_statements import preview, upload

PW = fixtures.STATEMENT_PASSWORD


@pytest.fixture(autouse=True)
def _reset_limiter():
    unlock_limiter._hits.clear()
    yield
    unlock_limiter._hits.clear()


def unlock(client: TestClient, auth: dict, sid: str, password: str):
    return client.post(f"/api/v1/statements/{sid}/unlock", headers=auth, json={"password": password})


def _stored(st_id: str) -> list[Path]:
    return list(Path(get_settings().storage_dir).rglob(f"{st_id}.*"))


def _everything_in_db() -> str:
    """Every row of every table as text: the password must appear in none of them."""
    with owner_engine.connect() as conn:
        tables = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
        return "\n".join(str(conn.execute(text(f'SELECT * FROM "{t}"')).all()) for t in tables)


def test_locked_pdf_asks_for_password_then_processes(client: TestClient, auth: dict, capfd):
    st = upload(client, auth, "adcb-nov.pdf", fixtures.locked_pdf())
    assert st["processing_status"] == "password_required" and st["password_protected"]
    assert preview(client, auth, st["id"])["transactions"] == []  # nothing is read before it's unlocked

    r = unlock(client, auth, st["id"], "wrong-password")
    assert r.status_code == 400 and r.json()["error"]["code"] == "wrong_password"
    assert "wrong-password" not in r.text
    assert client.get(f"/api/v1/statements/{st['id']}", headers=auth).json()["processing_status"] == "password_required"

    r = unlock(client, auth, st["id"], PW)
    assert r.status_code == 200, r.text
    p = preview(client, auth, st["id"])
    s = p["statement"]
    assert s["processing_status"] == "awaiting_review" and s["password_protected"]
    assert len(p["transactions"]) == 6 and s["reconciliation"]["status"] == "match"

    # The stored file is the unlocked copy; the encrypted original is gone.
    files = _stored(st["id"])
    assert len(files) == 1
    with pymupdf.open(files[0]) as doc:
        assert not doc.needs_pass and not (doc.metadata or {}).get("encryption")
    assert oct(files[0].stat().st_mode & 0o777) == "0o600"
    download = client.get(f"/api/v1/statements/{st['id']}/file", headers=auth)
    assert download.status_code == 200 and b"/Encrypt" not in download.content

    # The password is in no table (audit log included), no stored file and no log line.
    assert PW not in _everything_in_db()
    assert all(PW.encode() not in f.read_bytes() for f in Path(get_settings().storage_dir).rglob("*") if f.is_file())
    out, err = capfd.readouterr()
    assert PW not in out and PW not in err and "wrong-password" not in out + err
    with owner_engine.connect() as conn:
        actions = conn.execute(text("SELECT action FROM audit_logs ORDER BY created_at")).scalars().all()
    assert [a for a in actions if a.startswith("statement.")][:3] == ["statement.upload", "statement.unlock_failed", "statement.unlock"]

    assert unlock(client, auth, st["id"], PW).status_code == 409  # already unlocked


def test_locked_xlsx(client: TestClient, auth: dict):
    st = upload(client, auth, "enbd.xlsx", fixtures.locked_xlsx())
    assert st["processing_status"] == "password_required" and st["file_type"] == "xlsx"
    assert unlock(client, auth, st["id"], "nope").status_code == 400
    assert unlock(client, auth, st["id"], f"  {PW} ").status_code == 200  # stray spaces from copy-paste
    p = preview(client, auth, st["id"])
    assert p["statement"]["processing_status"] == "awaiting_review" and len(p["transactions"]) == 6
    assert _stored(st["id"])[0].read_bytes().startswith(b"PK\x03\x04")


def test_owner_password_only_needs_no_prompt(client: TestClient, auth: dict):
    st = upload(client, auth, "adcb.pdf", fixtures.locked_pdf(owner_only=True))
    s = preview(client, auth, st["id"])["statement"]
    assert s["processing_status"] == "awaiting_review" and s["password_protected"]
    with pymupdf.open(_stored(st["id"])[0]) as doc:
        assert not (doc.metadata or {}).get("encryption")


def test_wrong_passwords_are_rate_limited(client: TestClient, auth: dict):
    st = upload(client, auth, "a.pdf", fixtures.locked_pdf())
    for _ in range(10):
        assert unlock(client, auth, st["id"], "guess").status_code == 400
    r = unlock(client, auth, st["id"], PW)
    assert r.status_code == 429 and "Too many" in r.json()["error"]["message"]


def test_locked_statement_rules(client: TestClient, auth: dict):
    st = upload(client, auth, "a.pdf", fixtures.locked_pdf())
    other = register(client)
    assert unlock(client, other, st["id"], PW).status_code == 404  # another user's statement
    assert client.post(f"/api/v1/statements/{st['id']}/reprocess", headers=auth).status_code == 409
    assert client.post(f"/api/v1/statements/{st['id']}/discard-file", headers=auth).status_code == 409
    dup = client.post("/api/v1/statements/upload", headers=auth, files={"file": ("again.pdf", fixtures.locked_pdf())})
    assert dup.status_code in (201, 409)  # AES output is randomized, so only identical bytes are a duplicate
    for bad in ("", "x" * 129):
        assert unlock(client, auth, st["id"], bad).status_code == 422
    assert client.delete(f"/api/v1/statements/{st['id']}", headers=auth).status_code == 204
    assert _stored(st["id"]) == []


def test_identical_locked_file_is_a_duplicate(client: TestClient, auth: dict):
    data = fixtures.locked_pdf()
    upload(client, auth, "a.pdf", data)
    r = client.post("/api/v1/statements/upload", headers=auth, files={"file": ("b.pdf", data)})
    assert r.status_code == 409


def test_password_field_is_never_logged_by_validation(client: TestClient, auth: dict, capfd):
    st = upload(client, auth, "a.pdf", fixtures.locked_pdf())
    r = client.post(f"/api/v1/statements/{st['id']}/unlock", headers=auth, json={"password": ["s3cret-list"]})
    assert r.status_code == 422 and "s3cret-list" not in r.text
    out, err = capfd.readouterr()
    assert "s3cret-list" not in out + err
    assert os.environ.get("SPENDSENSE_PROCESS_INLINE") == "true"
