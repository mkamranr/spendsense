from fastapi.testclient import TestClient

from tests.conftest import register


def test_register_login_me(client: TestClient):
    register(client, "alex@example.com")
    r = client.post("/api/v1/auth/login", json={"email": "ALEX@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    assert "ss_refresh" in r.cookies

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "alex@example.com"
    assert "password_hash" not in body


def test_password_is_hashed_with_argon2id(client: TestClient):
    from sqlalchemy import select

    from app.core.database import system_session
    from app.models import User

    register(client, "hash@example.com")
    with system_session() as db:
        stored = db.scalar(select(User.password_hash).where(User.email == "hash@example.com"))
    assert stored.startswith("$argon2id$")


def test_duplicate_email_rejected(client: TestClient):
    register(client, "dup@example.com")
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "password": "another-long-pass", "full_name": "X"},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "conflict"


def test_short_password_rejected(client: TestClient):
    r = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "short", "full_name": "A"})
    assert r.status_code == 422


def test_wrong_password_and_rate_limit(client: TestClient):
    register(client, "rl@example.com")
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "wrong-password!"})
        assert r.status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 429


def test_requires_auth(client: TestClient):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/cards", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client: TestClient):
    register(client, "rot@example.com")
    first_cookie = client.cookies.get("ss_refresh")

    r1 = client.post("/api/v1/auth/refresh")
    assert r1.status_code == 200
    second_cookie = client.cookies.get("ss_refresh")
    assert second_cookie and second_cookie != first_cookie

    # Replaying the rotated (first) token must fail and revoke the family...
    client.cookies.set("ss_refresh", first_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401

    # ...so even the latest legitimate token stops working.
    client.cookies.set("ss_refresh", second_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_refresh(client: TestClient):
    register(client, "out@example.com")
    cookie = client.cookies.get("ss_refresh")
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.set("ss_refresh", cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_delete_account_cascades(client: TestClient, auth: dict):
    client.post(
        "/api/v1/cards",
        headers=auth,
        json={"bank_name": "ADCB", "card_name": "TouchPoints", "last_four_digits": "1234", "card_network": "Visa"},
    )
    assert client.request("DELETE", "/api/v1/users/me", headers=auth, json={"password": "wrong"}).status_code == 403
    assert client.request("DELETE", "/api/v1/users/me", headers=auth, json={"password": "correct-horse-battery"}).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth).status_code == 401
