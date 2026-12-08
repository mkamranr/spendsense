import time
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.core.database import system_session
from app.models import ReviewStatus, Transaction, TransactionType, User
from tests import fixtures
from tests.test_statements import upload

NOV = "month=2025-11-15"


@pytest.fixture
def dataset(client: TestClient, auth: dict) -> dict:
    cards = {}
    for key, bank in (("A", "ADCB"), ("B", "Emirates NBD")):
        cards[key] = client.post("/api/v1/cards", headers=auth, json={
            "bank_name": bank, "card_name": f"Card {key}", "last_four_digits": f"000{1 if key == 'A' else 2}",
            "card_network": "Visa", "currency": "AED"}).json()["id"]
    for (card, month), rows in fixtures.ANALYTICS_STATEMENTS.items():
        st = upload(client, auth, f"{card}-{month}.csv", fixtures.statement_csv(rows), credit_card_id=cards[card])
        r = client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={})
        assert r.status_code == 200, r.text
    pk = upload(client, auth, "pk.csv", fixtures.statement_csv([("2025-11-09", "IMTIAZ SUPER MARKET", "5000.00")], "PKR"))
    client.post(f"/api/v1/statements/{pk['id']}/approve", headers=auth, json={})
    cats = {c["system_key"]: c["id"] for c in client.get("/api/v1/categories", headers=auth).json() if c["system_key"]}
    merchants = {m["name"]: m["id"] for m in client.get("/api/v1/merchants", headers=auth).json()}
    return {"cards": cards, "cats": cats, "merchants": merchants}


def get(client, auth, path, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    r = client.get(f"/api/v1/analytics/{path}?{q}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_overview_known_totals(client: TestClient, auth: dict, dataset: dict):
    o = get(client, auth, "overview", month="2025-11-15")
    assert o["currency"] == "AED" and o["currencies"] == ["AED", "PKR"]
    assert o["net_spend"] == "1950.00"           # purchases + fee − refund; the 2,000 payment never counts
    assert o["gross_spend"] == "2150.00"
    assert o["refunds"] == "200.00" and o["fees"] == "50.00" and o["payments"] == "2000.00"
    assert o["transaction_count"] == 12
    assert o["average_transaction"] == "190.91"  # 2,100 of purchases / 11 purchases
    assert o["largest_transaction"]["amount"] == "1000.00" and o["largest_transaction"]["merchant_name"] == "Amazon"
    assert o["previous_net_spend"] == "650.00" and o["change_pct"] == "200.0"
    assert o["period"] == {"start": "2025-11-01", "end": "2025-11-30"}
    assert o["previous_period"] == {"start": "2025-10-01", "end": "2025-10-31"}
    assert o["active_card_count"] == 2 and o["uncategorized_count"] == 0


def test_currency_isolation(client: TestClient, auth: dict, dataset: dict):
    pk = get(client, auth, "overview", month="2025-11-15", currency="PKR")
    assert pk["net_spend"] == "5000.00" and pk["transaction_count"] == 1
    assert get(client, auth, "cards", month="2025-11-15", currency="PKR")[0]["name"] == "No card"


def test_categories_and_previous_period(client: TestClient, auth: dict, dataset: dict):
    rows = {c["name"]: c for c in get(client, auth, "categories", month="2025-11-15")}
    assert {k: v["amount"] for k, v in rows.items()} == {
        "Shopping": "920.00",            # Amazon 1,000 − 200 refund + Blue Moon Tailoring 120 (keyword: clothing)
        "Food & Dining": "820.00",       # Carrefour 400 + Talabat 300 + Starbucks 120
        "Transportation": "160.00",      # ADNOC 100 + Careem 60
        "Financial": "50.00",            # annual fee → bank charges
        "Bills & Utilities": "0.00",     # Netflix in October only
    }
    assert sum(Decimal(v["amount"]) for v in rows.values()) == Decimal("1950.00")
    assert rows["Food & Dining"]["previous_amount"] == "450.00" and rows["Food & Dining"]["change_pct"] == "82.2"
    assert rows["Shopping"]["percentage"] == "47.2"
    detail = {c["name"]: c["amount"] for c in get(client, auth, "categories", month="2025-11-15", level="detail")}
    assert detail["Online Shopping"] == "800.00" and detail["Clothing & Fashion"] == "120.00"


def test_monthly_and_comparison(client: TestClient, auth: dict, dataset: dict):
    m = get(client, auth, "monthly", month="2025-11-15", months=4)
    assert [(x["month"], x["amount"]) for x in m] == [("2025-08", "0.00"), ("2025-09", "450.00"), ("2025-10", "650.00"), ("2025-11", "1950.00")]
    c = get(client, auth, "comparison", month="2025-11-15")
    rows = {r["label"]: r for r in c["rows"]}
    assert c["current"] == "1950.00"
    assert rows["Previous month"]["amount"] == "650.00" and rows["Previous month"]["difference"] == "1300.00"
    assert rows["Same month last year"]["amount"] is None  # no data a year ago: no fake zero
    assert rows["Average of previous 3 months"]["amount"] == "550.00"  # Sep & Oct only; August predates the data
    assert any("Shopping" in h for h in c["highlights"])


def test_filters_apply_everywhere(client: TestClient, auth: dict, dataset: dict):
    cards, cats, merchants = dataset["cards"], dataset["cats"], dataset["merchants"]
    assert get(client, auth, "overview", month="2025-11-15", card_id=cards["B"])["net_spend"] == "180.00"
    food = get(client, auth, "overview", month="2025-11-15", category_id=next(
        c["id"] for c in client.get("/api/v1/categories/tree", headers=auth).json() if c["system_key"] == "food"))
    assert food["net_spend"] == "820.00"  # parent includes its subcategories
    assert get(client, auth, "overview", month="2025-11-15", category_id=cats["coffee"])["net_spend"] == "120.00"
    assert get(client, auth, "overview", month="2025-11-15", merchant_id=merchants["Talabat"])["net_spend"] == "300.00"
    assert get(client, auth, "overview", month="2025-11-15", transaction_type="fee")["net_spend"] == "50.00"
    week = get(client, auth, "overview", date_from="2025-11-01", date_to="2025-11-08")
    assert week["net_spend"] == "830.00"  # 200 + 400 + 30 + 100 + 100
    assert week["previous_period"] == {"start": "2025-10-24", "end": "2025-10-31"}
    assert get(client, auth, "monthly", month="2025-11-15", months=2, card_id=cards["B"])[1]["amount"] == "180.00"
    bad = client.get("/api/v1/analytics/overview?date_from=2025-11-08&date_to=2025-11-01", headers=auth)
    assert bad.status_code == 400


def test_merchants_daily_cards_patterns(client: TestClient, auth: dict, dataset: dict):
    m = get(client, auth, "merchants", month="2025-11-15")
    assert [(x["name"], x["amount"]) for x in m["top_by_spend"][:2]] == [("Amazon", "800.00"), ("Carrefour", "400.00")]
    assert m["most_frequent"][0]["name"] == "Starbucks" and m["most_frequent"][0]["count"] == 4
    assert {x["name"] for x in m["new_merchants"]} == {"Amazon", "Starbucks", "Careem", "Blue Moon Tailoring"}
    assert [x["name"] for x in m["inactive_merchants"]] == ["Netflix"]

    d = get(client, auth, "daily", month="2025-11-15")
    assert len(d["days"]) == 30
    assert [x["date"] for x in d["days"] if x["unusual"]] == ["2025-11-12"]
    assert next(x for x in d["days"] if x["date"] == "2025-11-18")["amount"] == "-170.00"  # refund day nets negative

    c = {x["name"]: x for x in get(client, auth, "cards", month="2025-11-15")}
    assert c["Card A"]["amount"] == "1770.00" and c["Card B"]["amount"] == "180.00" and c["Card A"]["last_four"] == "0001"

    p = get(client, auth, "patterns", month="2025-11-15")
    assert p["weekend_days"] == [5, 6]  # Asia/Dubai: Saturday–Sunday
    assert p["weekend_total"] == "300.00"  # the two Saturday Talabat orders
    assert p["by_weekday"][1]["amount"] == "-30.00"  # Tuesdays: 4×30 Starbucks − 200 refund (18th) + 50 fee (25th)
    assert p["large_purchases"][0]["amount"] == "1000.00"
    assert p["frequent_small"][0]["name"] == "Starbucks"
    assert p["biggest_increases"][0]["name"] == "Food & Dining"  # 450 → 820; Shopping had no October spend


def test_category_trends(client: TestClient, auth: dict, dataset: dict):
    t = {x["name"]: x for x in get(client, auth, "category-trends", month="2025-11-15", months=3)}
    food = t["Food & Dining"]
    assert [s["amount"] for s in food["series"]] == ["300.00", "450.00", "820.00"]
    assert food["highest_month"] == "2025-11" and food["lowest_month"] == "2025-09" and food["trend"] == "up"
    assert food["average"] == "523.33"
    bills = t["Bills & Utilities"]  # Netflix in Sep and Oct, nothing in Nov
    assert (bills["highest_month"], bills["lowest_month"]) == ("2025-10", "2025-11")


def test_analytics_isolation(client: TestClient, auth: dict, dataset: dict):
    from tests.conftest import register
    other = register(client, "other@example.com")
    o = get(client, other, "overview", month="2025-11-15")
    assert o["net_spend"] == "0.00" and o["currencies"] == [] and not o["has_data"]
    r = client.get(f"/api/v1/analytics/overview?{NOV}&card_id={dataset['cards']['A']}", headers=other)
    assert r.json()["net_spend"] == "0.00"  # another user's card id leaks nothing


def test_dashboard_performance_20k(client: TestClient, auth: dict):
    """Spec §21: dashboard API under 500 ms for 5,000–20,000 transactions."""
    with system_session() as db:
        user = db.scalar(select(User).order_by(User.created_at.desc()))
        rows, start = [], date(2024, 1, 1)
        kinds = [(TransactionType.PURCHASE, "debit")] * 18 + [(TransactionType.REFUND, "credit"), (TransactionType.PAYMENT, "credit")]
        for i in range(20_000):
            t, direction = kinds[i % len(kinds)]
            rows.append({"id": uuid.uuid4(), "user_id": user.id, "transaction_date": start + timedelta(days=i % 700),
                         "original_description": f"SHOP {i % 300}", "normalized_description": f"SHOP {i % 300}",
                         "transaction_type": t, "direction": direction, "amount": Decimal(10 + i % 500), "currency": "AED",
                         "review_status": ReviewStatus.APPROVED, "issues": [], "row_index": i})
        db.execute(insert(Transaction), rows)
        db.commit()
    for path, params in [("overview", {}), ("categories", {}), ("monthly", {"months": 12}), ("merchants", {}),
                         ("daily", {}), ("cards", {}), ("comparison", {}), ("patterns", {})]:
        t0 = time.perf_counter()
        get(client, auth, path, month="2025-06-15", **params)
        elapsed = (time.perf_counter() - t0) * 1000
        assert elapsed < 500, f"{path} took {elapsed:.0f} ms"
