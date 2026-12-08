from fastapi.testclient import TestClient

from app.categorization.text import merchant_key
from tests import fixtures
from tests.conftest import register
from tests.test_statements import by_desc, preview, upload


def cats(client: TestClient, h: dict) -> dict:
    return {c["system_key"]: c for c in client.get("/api/v1/categories", headers=h).json() if c["system_key"]}


def key_of(client: TestClient, h: dict) -> dict:
    return {c["id"]: c["system_key"] for c in client.get("/api/v1/categories", headers=h).json()}


def statement(client, h, rows=fixtures.MIXED_ROWS, name="mixed.csv", day0=1):
    st = upload(client, h, name, fixtures.mixed_csv(rows, day0))
    return st["id"], preview(client, h, st["id"])["transactions"]


def patch(client, h, sid, tid, **json):
    r = client.patch(f"/api/v1/statements/{sid}/transactions/{tid}", headers=h, json=json)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ engine accuracy

def test_automatic_categorization_accuracy(client: TestClient, auth: dict):
    _, rows = statement(client, auth)
    keys = key_of(client, auth)
    wrong = []
    for desc, _, expected in fixtures.MIXED_ROWS:
        row = by_desc(rows, desc)
        got = keys.get(row["category_id"])
        if got != expected:
            wrong.append((desc, expected, got, row["suggestion_source"]))
    assert not wrong, wrong
    payment = by_desc(rows, "PAYMENT RECEIVED")
    assert payment["category_id"] is None and payment["merchant_id"] is None  # payments are not spending
    adnoc = by_desc(rows, "ADNOC 1234")
    assert adnoc["suggestion_source"] == "merchant" and adnoc["merchant_name"] == "ADNOC"
    assert float(adnoc["suggestion_confidence"]) >= 0.9
    assert by_desc(rows, "AL SAFADI RESTAURANT JUMEIRAH")["suggestion_source"] == "keyword"


def test_merchant_normalization(client: TestClient, auth: dict):
    _, rows = statement(client, auth)
    adnoc = {by_desc(rows, d)["merchant_id"] for d in ("ADNOC 1234", "ADNOC SERVICE STATION")}
    assert len(adnoc) == 1
    starbucks = {by_desc(rows, d)["merchant_id"] for d in ("STARBUCKS DUBAI MALL", "STARBUCKS JLT")}
    assert len(starbucks) == 1
    safadi = {by_desc(rows, d)["merchant_id"] for d in ("AL SAFADI RESTAURANT JUMEIRAH", "AL SAFADI RESTAURANT BUSINESS")}
    assert len(safadi) == 1  # unknown merchant, branches unified
    assert by_desc(rows, "AL SAFADI RESTAURANT JUMEIRAH")["merchant_name"] == "Al Safadi Restaurant"
    assert by_desc(rows, "UBER *EATS")["merchant_name"] == "Uber Eats"
    assert by_desc(rows, "UBER *TRIP")["merchant_name"] == "Uber"
    assert by_desc(rows, "ADNOC 1234")["original_description"] == "ADNOC 1234 ABU DHABI"  # original preserved


def test_merchant_key_examples():
    assert merchant_key("ADNOC 1234 ABU DHABI") == "ADNOC"
    assert merchant_key("POS PURCHASE STARBUCKS 0045 DXB") == "STARBUCKS"
    assert merchant_key("PAYPAL *SPOTIFY P1A2B3") == "SPOTIFY"


# ------------------------------------------------------------------ learning from corrections

def test_correction_future_creates_rule_and_applies_to_next_statement(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    first = by_desc(rows, "STARBUCKS DUBAI MALL")
    body = patch(client, auth, sid, first["id"], category_id=c["restaurants"]["id"], category_scope="merchant_future")
    assert body["is_manually_categorized"] and body["suggested_category_id"] == c["coffee"]["id"]  # suggestion kept

    rows = preview(client, auth, sid)["transactions"]
    other = by_desc(rows, "STARBUCKS JLT")
    assert other["category_id"] == c["restaurants"]["id"] and other["categorization_source"] == "user_rule"
    assert other["suggestion_source"] == "user_rule" and other["suggested_category_id"] == c["restaurants"]["id"]

    rules = client.get("/api/v1/rules", headers=auth).json()
    assert len(rules) == 1 and rules[0]["match_type"] == "merchant" and rules[0]["source"] == "correction"
    assert rules[0]["description"] == "merchant is Starbucks"

    client.post(f"/api/v1/statements/{sid}/approve", headers=auth, json={})
    _, rows2 = statement(client, auth, [("STARBUCKS MALL OF EMIRATES", "30.00", None)], name="dec.csv", day0=10)
    r = rows2[0]
    assert r["category_id"] == c["restaurants"]["id"] and r["suggestion_source"] == "user_rule"


def test_correction_this_only_does_not_spread(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    patch(client, auth, sid, by_desc(rows, "STARBUCKS DUBAI MALL")["id"], category_id=c["restaurants"]["id"])
    rows = preview(client, auth, sid)["transactions"]
    assert by_desc(rows, "STARBUCKS JLT")["category_id"] == c["coffee"]["id"]
    assert client.get("/api/v1/rules", headers=auth).json() == []


def test_learns_after_two_consistent_corrections(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    for d in ("STARBUCKS DUBAI MALL", "STARBUCKS JLT"):
        patch(client, auth, sid, by_desc(rows, d)["id"], category_id=c["restaurants"]["id"])
    client.post(f"/api/v1/statements/{sid}/approve", headers=auth, json={})
    _, rows2 = statement(client, auth, [("STARBUCKS CITY WALK", "26.00", None)], name="dec.csv", day0=12)
    assert rows2[0]["category_id"] == c["restaurants"]["id"] and rows2[0]["suggestion_source"] == "learned"


def test_correction_all_updates_imported_transactions(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    client.post(f"/api/v1/statements/{sid}/approve", headers=auth, json={})
    txn = by_desc(rows, "ADNOC 1234")
    r = client.put(f"/api/v1/transactions/{txn['id']}", headers=auth,
                   json={"category_id": c["car_maintenance"]["id"], "category_scope": "merchant_all"})
    assert r.status_code == 200
    page = client.get("/api/v1/transactions?q=ADNOC", headers=auth).json()
    assert {t["category_id"] for t in page["items"]} == {c["car_maintenance"]["id"]}
    history = client.get(f"/api/v1/categorization/history/{txn['id']}", headers=auth).json()
    assert [e["source"] for e in history] == ["merchant", "manual"]


def test_manual_category_always_wins(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    t = by_desc(rows, "CARREFOUR")
    patch(client, auth, sid, t["id"], category_id=c["gifts"]["id"])
    client.post("/api/v1/rules", headers=auth, json={"match_type": "contains", "match_value": "carrefour", "category_id": c["shopping"]["id"]})
    client.post("/api/v1/categorization/recategorize", headers=auth)
    rows = preview(client, auth, sid)["transactions"]
    assert by_desc(rows, "CARREFOUR")["category_id"] == c["gifts"]["id"]
    assert by_desc(rows, "LULU")["category_id"] == c["grocery"]["id"]  # rule doesn't touch other merchants


# ------------------------------------------------------------------ rules

def test_rules_priority_amount_and_validation(client: TestClient, auth: dict):
    c = cats(client, auth)
    statement(client, auth)
    big = client.post("/api/v1/rules", headers=auth, json={
        "match_type": "contains", "match_value": "talabat", "min_amount": "50", "category_id": c["restaurants"]["id"], "priority": 10})
    assert big.status_code == 201, big.text
    assert big.json()["description"] == "description contains “talabat” and amount ≥ 50"
    client.post("/api/v1/rules", headers=auth, json={"match_type": "regex", "match_value": r"^(TALABAT|DELIVEROO)\b", "category_id": c["gifts"]["id"], "priority": 20})

    test = client.post("/api/v1/rules/test", headers=auth, json={"match_type": "contains", "match_value": "talabat", "min_amount": "50"}).json()
    assert test["count"] == 1

    assert client.post("/api/v1/categorization/recategorize", headers=auth).json()["changed"] == 2
    rows = client.get("/api/v1/statements", headers=auth).json()
    tx = preview(client, auth, rows[0]["id"])["transactions"]
    assert by_desc(tx, "TALABAT")["category_id"] == c["restaurants"]["id"]  # priority 10 wins
    assert by_desc(tx, "DELIVEROO")["category_id"] == c["gifts"]["id"]

    bad = [
        {"match_type": "regex", "match_value": "(a+)+$"},
        {"match_type": "regex", "match_value": "([unclosed"},
        {"match_type": "contains", "match_value": "  "},
        {"match_type": "merchant"},
        {"match_type": "country", "match_value": "UAE"},
        {"match_type": "contains", "match_value": "x", "min_amount": "10", "max_amount": "5"},
    ]
    for b in bad:
        r = client.post("/api/v1/rules", headers=auth, json={**b, "category_id": c["gifts"]["id"]})
        assert r.status_code == 400, (b, r.text)


def test_country_rule_and_hidden_category(client: TestClient, auth: dict):
    c = cats(client, auth)
    client.put(f"/api/v1/categories/{c['coffee']['id']}", headers=auth, json={"is_active": False})
    _, rows = statement(client, auth)
    assert by_desc(rows, "STARBUCKS JLT")["category_id"] is None  # hidden categories are never suggested
    client.post("/api/v1/rules", headers=auth, json={"match_type": "country", "match_value": "ae", "category_id": c["international"]["id"]})
    client.post("/api/v1/categorization/recategorize", headers=auth)
    rows = preview(client, auth, client.get("/api/v1/statements", headers=auth).json()[0]["id"])["transactions"]
    assert by_desc(rows, "ADNOC 1234")["category_id"] == c["international"]["id"]  # ADNOC is an AE merchant
    assert by_desc(rows, "NETFLIX")["category_id"] == c["subscriptions"]["id"]  # global merchant


def test_deleting_rule_and_rule_counts(client: TestClient, auth: dict):
    c = cats(client, auth)
    statement(client, auth)
    rule = client.post("/api/v1/rules", headers=auth, json={"match_type": "starts_with", "match_value": "STARBUCKS", "category_id": c["gifts"]["id"]}).json()
    client.post("/api/v1/categorization/recategorize", headers=auth)
    assert client.get("/api/v1/rules", headers=auth).json()[0]["match_count"] == 2
    assert client.delete(f"/api/v1/rules/{rule['id']}", headers=auth).status_code == 204
    client.post("/api/v1/categorization/recategorize", headers=auth)
    rows = preview(client, auth, client.get("/api/v1/statements", headers=auth).json()[0]["id"])["transactions"]
    assert by_desc(rows, "STARBUCKS JLT")["category_id"] == c["coffee"]["id"]


# ------------------------------------------------------------------ merchants

def test_merchants_list_rename_category_merge_alias(client: TestClient, auth: dict):
    c = cats(client, auth)
    sid, rows = statement(client, auth)
    ms = {m["name"]: m for m in client.get("/api/v1/merchants", headers=auth).json()}
    assert ms["ADNOC"]["transaction_count"] == 2 and ms["ADNOC"]["is_builtin"]
    assert ms["ADNOC"]["default_category_id"] == c["fuel"]["id"]
    assert ms["Al Safadi Restaurant"]["transaction_count"] == 2 and not ms["Al Safadi Restaurant"]["is_builtin"]

    # Rename a built-in merchant: only this user's view changes.
    client.put(f"/api/v1/merchants/{ms['ADNOC']['id']}", headers=auth, json={"name": "ADNOC Fuel"})
    assert by_desc(preview(client, auth, sid)["transactions"], "ADNOC 1234")["merchant_name"] == "ADNOC Fuel"

    # Merchant category = merchant rule; applies to existing.
    r = client.put(f"/api/v1/merchants/{ms['Al Safadi Restaurant']['id']}/category", headers=auth,
                   json={"category_id": c["gifts"]["id"], "apply_to_existing": True})
    assert r.json()["changed"] == 2

    # Merge an unknown merchant into another and teach an alias.
    zz = ms["Zzqx Trading"]
    assert client.post(f"/api/v1/merchants/{zz['id']}/merge", headers=auth, json={"target_id": ms["Al Safadi Restaurant"]["id"]}).status_code == 200
    rows = preview(client, auth, sid)["transactions"]
    assert by_desc(rows, "ZZQX")["merchant_name"] == "Al Safadi Restaurant"
    assert by_desc(rows, "ZZQX")["category_id"] == c["gifts"]["id"]
    assert client.post(f"/api/v1/merchants/{ms['ADNOC']['id']}/merge", headers=auth, json={"target_id": zz["id"]}).status_code == 400

    r = client.post("/api/v1/merchants/aliases", headers=auth, json={"merchant_id": ms["Starbucks"]["id"], "alias": "SPINNEYS", "matching_method": "prefix"})
    assert r.status_code == 201 and r.json()["rematched"] == 1
    assert by_desc(preview(client, auth, sid)["transactions"], "SPINNEYS")["category_id"] == c["coffee"]["id"]


def test_merchant_isolation(client: TestClient):
    alice = register(client, "ma@example.com")
    bob = register(client, "mb@example.com")
    statement(client, alice)
    alice_m = {m["name"]: m for m in client.get("/api/v1/merchants", headers=alice).json()}
    safadi = alice_m["Al Safadi Restaurant"]["id"]
    assert client.get("/api/v1/merchants", headers=bob).json() == []
    assert client.put(f"/api/v1/merchants/{safadi}", headers=bob, json={"name": "x"}).status_code == 404
    bob_cats = cats(client, bob)
    assert client.post("/api/v1/rules", headers=bob, json={"match_type": "merchant", "merchant_id": safadi, "category_id": bob_cats["gifts"]["id"]}).status_code == 404
    # Renaming a built-in for Alice doesn't rename it for Bob.
    client.put(f"/api/v1/merchants/{alice_m['ADNOC']['id']}", headers=alice, json={"name": "Alice's ADNOC"})
    _, rows = statement(client, bob, name="bob.csv")
    assert by_desc(rows, "ADNOC 1234")["merchant_name"] == "ADNOC"
    # Bob's unknown merchant is his own, separate from Alice's.
    assert by_desc(rows, "AL SAFADI RESTAURANT JUMEIRAH")["merchant_id"] != safadi


def test_auto_spa_is_car_care_not_beauty():
    from app.categorization.keywords import keyword_category

    assert keyword_category("NOOR AL SAFA AUTO SPA ABU DHABI ARE") == "car_maintenance"
    assert keyword_category("CAR SPA DUBAI") == "car_maintenance"
    assert keyword_category("ROYAL SPA AND SALON") == "beauty"
