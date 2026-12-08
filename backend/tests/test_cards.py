from fastapi.testclient import TestClient

from tests.conftest import register

CARD = {
    "bank_name": "ADCB",
    "card_name": "TouchPoints Platinum",
    "nickname": "Daily",
    "last_four_digits": "4821",
    "card_network": "Visa",
    "currency": "aed",
    "statement_closing_day": 20,
    "payment_due_day": 15,
}


def test_card_crud(client: TestClient, auth: dict):
    r = client.post("/api/v1/cards", headers=auth, json=CARD)
    assert r.status_code == 201, r.text
    card = r.json()
    assert card["currency"] == "AED"

    client.post("/api/v1/cards", headers=auth, json={**CARD, "card_name": "Second", "last_four_digits": "0007"})
    assert len(client.get("/api/v1/cards", headers=auth).json()) == 2

    r = client.put(f"/api/v1/cards/{card['id']}", headers=auth, json={"nickname": "Groceries", "is_active": False})
    assert r.json()["nickname"] == "Groceries" and r.json()["is_active"] is False

    assert client.delete(f"/api/v1/cards/{card['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/cards/{card['id']}", headers=auth).status_code == 404


def test_full_card_number_rejected(client: TestClient, auth: dict):
    r = client.post("/api/v1/cards", headers=auth, json={**CARD, "last_four_digits": "4111111111111111"})
    assert r.status_code == 422
    r = client.post("/api/v1/cards", headers=auth, json={**CARD, "cvv": "123"})
    # Unknown fields are ignored, never stored.
    assert r.status_code == 201 and "cvv" not in r.json()


def test_invalid_days_rejected(client: TestClient, auth: dict):
    assert client.post("/api/v1/cards", headers=auth, json={**CARD, "payment_due_day": 40}).status_code == 422


def test_cross_user_isolation(client: TestClient):
    alice = register(client, "alice@example.com")
    bob = register(client, "bob@example.com")
    card_id = client.post("/api/v1/cards", headers=alice, json=CARD).json()["id"]

    assert client.get("/api/v1/cards", headers=bob).json() == []
    assert client.get(f"/api/v1/cards/{card_id}", headers=bob).status_code == 404
    assert client.put(f"/api/v1/cards/{card_id}", headers=bob, json={"nickname": "pwned"}).status_code == 404
    assert client.delete(f"/api/v1/cards/{card_id}", headers=bob).status_code == 404
    assert client.get(f"/api/v1/cards/{card_id}", headers=alice).json()["nickname"] == "Daily"


def test_user_id_in_body_is_ignored(client: TestClient):
    alice = register(client, "a2@example.com")
    bob = register(client, "b2@example.com")
    bob_id = client.get("/api/v1/auth/me", headers=bob).json()["id"]
    client.post("/api/v1/cards", headers=alice, json={**CARD, "user_id": bob_id})
    assert client.get("/api/v1/cards", headers=bob).json() == []
    assert len(client.get("/api/v1/cards", headers=alice).json()) == 1


def test_overview_counts_active_cards(client: TestClient, auth: dict):
    client.post("/api/v1/cards", headers=auth, json=CARD)
    client.post("/api/v1/cards", headers=auth, json={**CARD, "is_active": False})
    body = client.get("/api/v1/analytics/overview?month=2025-04-10", headers=auth).json()
    assert body["active_card_count"] == 1
    assert body["period"] == {"start": "2025-04-01", "end": "2025-04-30"}
    assert body["has_data"] is False and body["total_spent"] == []
