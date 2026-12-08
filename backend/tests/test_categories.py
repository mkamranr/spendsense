from fastapi.testclient import TestClient

from app.seed.categories import DEFAULT_CATEGORIES
from tests.conftest import register


def _by_key(client, auth) -> dict:
    return {c["system_key"]: c for c in client.get("/api/v1/categories", headers=auth).json() if c["system_key"]}


def test_defaults_seeded_as_hierarchy(client: TestClient, auth: dict):
    tree = client.get("/api/v1/categories/tree", headers=auth).json()
    assert [n["name"] for n in tree] == [s.name for s in DEFAULT_CATEGORIES]
    food = next(n for n in tree if n["system_key"] == "food")
    assert {c["name"] for c in food["children"]} == {"Grocery", "Restaurants", "Food Delivery", "Coffee & Beverages"}
    leaves = sum(max(len(s.children), 1) for s in DEFAULT_CATEGORIES)
    assert leaves >= 37  # every §4.1 category is represented


def test_create_rename_disable_delete(client: TestClient, auth: dict):
    food = _by_key(client, auth)["food"]
    r = client.post("/api/v1/categories", headers=auth, json={"name": "Bakery", "parent_id": food["id"]})
    assert r.status_code == 201
    bakery = r.json()
    assert bakery["color"] == food["color"]  # inherits parent colour

    r = client.put(f"/api/v1/categories/{bakery['id']}", headers=auth, json={"name": "Bakeries", "is_active": False})
    assert r.json()["name"] == "Bakeries" and r.json()["is_active"] is False

    assert client.delete(f"/api/v1/categories/{bakery['id']}", headers=auth).status_code == 204
    assert all(c["id"] != bakery["id"] for c in client.get("/api/v1/categories", headers=auth).json())


def test_system_category_rename_ok_delete_blocked(client: TestClient, auth: dict):
    fuel = _by_key(client, auth)["fuel"]
    assert client.put(f"/api/v1/categories/{fuel['id']}", headers=auth, json={"name": "Petrol"}).status_code == 200
    r = client.delete(f"/api/v1/categories/{fuel['id']}", headers=auth)
    assert r.status_code == 400


def test_other_cannot_be_disabled(client: TestClient, auth: dict):
    other = _by_key(client, auth)["other"]
    assert client.put(f"/api/v1/categories/{other['id']}", headers=auth, json={"is_active": False}).status_code == 400


def test_duplicate_name_same_parent_conflicts(client: TestClient, auth: dict):
    food = _by_key(client, auth)["food"]
    r = client.post("/api/v1/categories", headers=auth, json={"name": "grocery", "parent_id": food["id"]})
    assert r.status_code == 409


def test_three_levels_rejected(client: TestClient, auth: dict):
    grocery = _by_key(client, auth)["grocery"]
    r = client.post("/api/v1/categories", headers=auth, json={"name": "Organic", "parent_id": grocery["id"]})
    assert r.status_code == 400


def test_merge_moves_children_and_hides_source(client: TestClient, auth: dict):
    cats = _by_key(client, auth)
    custom = client.post("/api/v1/categories", headers=auth, json={"name": "Hobbies"}).json()
    child = client.post("/api/v1/categories", headers=auth, json={"name": "Model Trains", "parent_id": custom["id"]}).json()

    r = client.post(f"/api/v1/categories/{custom['id']}/merge", headers=auth, json={"target_id": cats["shopping"]["id"]})
    assert r.status_code == 200
    remaining = {c["id"]: c for c in client.get("/api/v1/categories", headers=auth).json()}
    assert custom["id"] not in remaining
    assert remaining[child["id"]]["parent_id"] == cats["shopping"]["id"]


def test_categories_are_isolated(client: TestClient):
    alice = register(client, "ca@example.com")
    bob = register(client, "cb@example.com")
    alice_fuel = _by_key(client, alice)["fuel"]
    client.put(f"/api/v1/categories/{alice_fuel['id']}", headers=alice, json={"name": "Petrol"})
    assert _by_key(client, bob)["fuel"]["name"] == "Fuel"
    assert client.put(f"/api/v1/categories/{alice_fuel['id']}", headers=bob, json={"name": "x"}).status_code == 404
    r = client.post("/api/v1/categories", headers=bob, json={"name": "Sneaky", "parent_id": alice_fuel["id"]})
    assert r.status_code == 404
