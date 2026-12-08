from decimal import Decimal

from fastapi.testclient import TestClient

from tests import fixtures
from tests.conftest import register


def upload(client: TestClient, auth: dict, name: str, data: bytes, **form) -> dict:
    r = client.post("/api/v1/statements/upload", headers=auth, files={"file": (name, data)}, data=form)
    assert r.status_code == 201, r.text
    return r.json()


def preview(client: TestClient, auth: dict, sid: str) -> dict:
    r = client.get(f"/api/v1/statements/{sid}/preview", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def by_desc(rows: list[dict], needle: str) -> dict:
    return next(r for r in rows if needle in r["original_description"])


# ----------------------------------------------------------------- currencies

def test_currency_registry(client: TestClient):
    cur = {c["code"]: c for c in client.get("/api/v1/currencies").json()}
    assert cur["PKR"]["name"] == "Pakistani Rupee" and cur["PKR"]["common"]
    assert cur["JPY"]["minor_units"] == 0 and cur["KWD"]["minor_units"] == 3
    assert len(cur) > 150


def test_default_currency_validated(client: TestClient):
    bad = client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "long-enough-pass", "full_name": "X", "default_currency": "XYZ"})
    assert bad.status_code == 422
    h = register_with_currency(client, "pk@example.com", "pkr")
    assert client.get("/api/v1/auth/me", headers=h).json()["default_currency"] == "PKR"
    assert client.patch("/api/v1/users/me", headers=h, json={"default_currency": "usd"}).json()["default_currency"] == "USD"
    assert client.patch("/api/v1/users/me", headers=h, json={"default_currency": "ABC"}).status_code == 422


def register_with_currency(client: TestClient, email: str, currency: str) -> dict:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "correct-horse-battery", "full_name": "Ayesha Khan", "default_currency": currency})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ----------------------------------------------------------------- formats

def test_csv_pkr_bank_export(client: TestClient):
    h = register_with_currency(client, "pkr@example.com", "PKR")
    st = upload(client, h, "meezan-nov.csv", fixtures.PKR_CSV.encode())
    p = preview(client, h, st["id"])
    s, rows = p["statement"], p["transactions"]
    assert s["processing_status"] == "awaiting_review", s
    assert s["currency"] == "PKR" and s["currency_source"] == "document"
    assert s["detected_bank"] == "Meezan Bank"
    assert len(rows) == 7

    imtiaz = by_desc(rows, "IMTIAZ")
    assert (imtiaz["direction"], imtiaz["transaction_type"], imtiaz["amount"]) == ("debit", "purchase", "12450.00")
    assert imtiaz["transaction_date"] == "2025-11-02" and imtiaz["posting_date"] == "2025-11-03"
    assert imtiaz["reference_number"] == "RF001"

    pay = by_desc(rows, "PAYMENT RECEIVED")
    assert (pay["direction"], pay["transaction_type"]) == ("credit", "payment")
    assert by_desc(rows, "DARAZ")["transaction_type"] == "refund"
    assert by_desc(rows, "ANNUAL FEE")["transaction_type"] == "fee"

    netflix = by_desc(rows, "NETFLIX")
    assert netflix["currency"] == "PKR" and netflix["original_currency"] == "USD"
    assert Decimal(netflix["original_amount"]) == Decimal("15.49")
    assert Decimal(netflix["exchange_rate"]) == Decimal("282.79857973")


def test_xlsx_debit_credit_columns(client: TestClient, auth: dict):
    st = upload(client, auth, "enbd.xlsx", fixtures.aed_xlsx())
    p = preview(client, auth, st["id"])
    s, rows = p["statement"], p["transactions"]
    assert s["processing_status"] == "awaiting_review", s
    assert s["currency"] == "AED" and s["detected_bank"] == "Emirates NBD"
    assert len(rows) == 6
    adnoc = [r for r in rows if "ADNOC" in r["original_description"]]
    assert len(adnoc) == 2 and not any(r["is_duplicate"] for r in adnoc)  # same-statement repeats are legitimate
    assert by_desc(rows, "PAYMENT")["transaction_type"] == "payment"
    mawaqif = by_desc(rows, "MAWAQIF")
    assert mawaqif["amount"] is None and any(i["code"] == "missing_amount" for i in mawaqif["issues"])
    assert s["period_source"] == "inferred" and s["statement_start_date"] == "2025-11-03"


def test_pdf_text_statement_with_reconciliation(client: TestClient, auth: dict):
    st = upload(client, auth, "adcb-nov.pdf", fixtures.aed_pdf())
    p = preview(client, auth, st["id"])
    s, rows = p["statement"], p["transactions"]
    assert s["processing_status"] == "awaiting_review", s
    assert s["detected_bank"] == "ADCB" and s["currency"] == "AED" and not s["used_ocr"]
    assert (s["statement_start_date"], s["statement_end_date"], s["period_source"]) == ("2025-11-01", "2025-11-30", "extracted")
    assert len(rows) == 6
    assert s["reconciliation"]["status"] == "match", s["reconciliation"]

    carrefour = by_desc(rows, "CARREFOUR")
    assert carrefour["transaction_date"] == "2025-11-05" and carrefour["posting_date"] == "2025-11-06"
    assert any(i["code"] == "year_inferred" for i in carrefour["issues"])
    amazon = by_desc(rows, "AMAZON")
    assert amazon["original_currency"] == "USD" and amazon["amount"] == "92.13"
    assert by_desc(rows, "NOON")["transaction_type"] == "refund"
    assert by_desc(rows, "PAYMENT")["direction"] == "credit"


def test_scanned_pdf_uses_ocr(client: TestClient, auth: dict):
    st = upload(client, auth, "scan.pdf", fixtures.scanned_pdf())
    p = preview(client, auth, st["id"])
    s, rows = p["statement"], p["transactions"]
    assert s["processing_status"] == "awaiting_review", s
    assert s["used_ocr"] is True
    assert any("OCR" in w for w in s["warnings"])
    amounts = {r["amount"] for r in rows}
    assert {"245.50", "120.00", "28.00"} <= amounts, rows
    assert all(any(i["code"] == "ocr" for i in r["issues"]) for r in rows)


def test_three_decimal_currency(client: TestClient):
    h = register_with_currency(client, "kw@example.com", "KWD")
    st = upload(client, h, "kw.csv", fixtures.KWD_CSV.encode())
    rows = preview(client, h, st["id"])["transactions"]
    assert [r["amount"] for r in rows] == ["12.345", "99.500"]
    assert all(r["currency"] == "KWD" for r in rows)


def test_currency_override_at_upload(client: TestClient, auth: dict):
    csv = b"Date,Description,Amount\n2025-11-02,SHOP,10.00\n"
    st = upload(client, auth, "x.csv", csv, currency="usd")
    s = preview(client, auth, st["id"])["statement"]
    assert s["currency"] == "USD" and s["currency_source"] == "user"


# ----------------------------------------------------------------- validation & duplicates

def test_rejects_bad_files(client: TestClient, auth: dict):
    def post(name: str, data: bytes):
        return client.post("/api/v1/statements/upload", headers=auth, files={"file": (name, data)})

    assert post("evil.exe", b"MZ\x90\x00").status_code == 400
    assert post("fake.pdf", b"Date,Amount\n").status_code == 400  # extension/content mismatch
    assert post("fake.csv", fixtures.aed_pdf()).status_code == 400
    assert post("empty.csv", b"").status_code == 400
    assert post("big.csv", b"a" * (10 * 1024 * 1024 + 1)).status_code == 400
    r = post("../../etc/passwd.csv", b"Date,Description,Amount\n2025-01-01,X,1.00\n")
    assert r.status_code == 201 and r.json()["original_filename"] == "passwd.csv"


def test_duplicate_file_detected(client: TestClient, auth: dict):
    first = upload(client, auth, "a.csv", fixtures.PKR_CSV.encode())
    r = client.post("/api/v1/statements/upload", headers=auth, files={"file": ("renamed.csv", fixtures.PKR_CSV.encode())})
    assert r.status_code == 409 and r.json()["error"]["details"]["statement_id"] == first["id"]


def test_no_table_fails_with_helpful_message(client: TestClient, auth: dict):
    st = upload(client, auth, "notes.csv", b"hello,world\nfoo,bar\n")
    s = client.get(f"/api/v1/statements/{st['id']}", headers=auth).json()
    assert s["processing_status"] == "failed" and "date, description and amount" in s["error_message"]


def test_overlapping_statement_flags_duplicates(client: TestClient, auth: dict):
    first = upload(client, auth, "nov.pdf", fixtures.aed_pdf())
    client.post(f"/api/v1/statements/{first['id']}/approve", headers=auth, json={})
    second = upload(client, auth, "dec.pdf", fixtures.overlap_pdf())
    rows = preview(client, auth, second["id"])["transactions"]
    starbucks, lulu = by_desc(rows, "STARBUCKS"), by_desc(rows, "LULU")
    assert starbucks["is_duplicate"] and starbucks["is_excluded"] and starbucks["duplicate_of_id"]
    assert not lulu["is_duplicate"] and not lulu["is_excluded"]


# ----------------------------------------------------------------- review → import → analytics

def test_review_edit_approve_and_totals(client: TestClient):
    h = register_with_currency(client, "flow@example.com", "PKR")
    card = client.post("/api/v1/cards", headers=h, json={"bank_name": "Meezan", "card_name": "Titanium", "last_four_digits": "7731", "card_network": "Visa", "currency": "PKR"}).json()
    st = upload(client, h, "nov.csv", fixtures.PKR_CSV.encode(), credit_card_id=card["id"])
    rows = preview(client, h, st["id"])["transactions"]
    assert all(r["credit_card_id"] == card["id"] for r in rows)

    grocery = next(c for c in client.get("/api/v1/categories", headers=h).json() if c["system_key"] == "grocery")
    imtiaz = by_desc(rows, "IMTIAZ")
    r = client.patch(f"/api/v1/statements/{st['id']}/transactions/{imtiaz['id']}", headers=h,
                     json={"category_id": grocery["id"], "description": "Imtiaz Super Market"})
    assert r.status_code == 200
    body = r.json()
    assert body["is_manually_categorized"] and body["normalized_description"] == "Imtiaz Super Market"
    assert body["original_description"] == "IMTIAZ SUPER MARKET KARACHI"  # original preserved

    ok = client.post(f"/api/v1/statements/{st['id']}/approve", headers=h, json={})
    assert ok.status_code == 200, ok.text
    assert ok.json()["imported"] == 7 and ok.json()["statement"]["processing_status"] == "completed"

    ov = client.get("/api/v1/analytics/overview?month=2025-11-15", headers=h).json()
    assert ov["currencies"] == ["PKR"]
    assert ov["total_spent"] == [{"currency": "PKR", "amount": fixtures.PKR_NET_SPEND}]
    assert ov["transaction_count"] == 5  # spending rows only: the payment and the refund aren't purchases

    cats = client.get("/api/v1/analytics/categories?month=2025-11-15", headers=h).json()
    food = next(c for c in cats if c["name"] == "Food & Dining")
    assert Decimal(food["amount"]) == Decimal("14760")  # Imtiaz (set by hand) + Foodpanda (auto: food delivery)

    page = client.get("/api/v1/transactions?q=netflix", headers=h).json()
    assert page["total"] == 1 and page["items"][0]["original_currency"] == "USD"
    assert client.post(f"/api/v1/statements/{st['id']}/reprocess", headers=h).status_code == 409


def test_blocking_issues_prevent_import(client: TestClient, auth: dict):
    st = upload(client, auth, "enbd.xlsx", fixtures.aed_xlsx())
    rows = preview(client, auth, st["id"])["transactions"]
    r = client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={})
    assert r.status_code == 400 and len(r.json()["error"]["details"]["transaction_ids"]) == 1

    mawaqif = by_desc(rows, "MAWAQIF")
    fixed = client.patch(f"/api/v1/statements/{st['id']}/transactions/{mawaqif['id']}", headers=auth, json={"amount": "12.00"}).json()
    assert fixed["amount"] == "12.00" and not any(i["code"] == "missing_amount" for i in fixed["issues"])
    assert client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={}).status_code == 200


def test_excluded_rows_kept_but_not_counted(client: TestClient, auth: dict):
    st = upload(client, auth, "adcb.pdf", fixtures.aed_pdf())
    rows = preview(client, auth, st["id"])["transactions"]
    carrefour = by_desc(rows, "CARREFOUR")
    client.patch(f"/api/v1/statements/{st['id']}/transactions/{carrefour['id']}", headers=auth, json={"is_excluded": True})
    assert client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={}).json()["excluded"] == 1
    ov = client.get("/api/v1/analytics/overview?month=2025-11-15", headers=auth).json()
    # 120 + 92.13 + 28 − 60 refund; payment ignored; Carrefour excluded
    assert ov["total_spent"] == [{"currency": "AED", "amount": "180.13"}]
    all_rows = client.get("/api/v1/transactions?include_excluded=true", headers=auth).json()
    assert all_rows["total"] == 6


def test_multiple_currencies_never_mixed(client: TestClient, auth: dict):
    upload(client, auth, "adcb.pdf", fixtures.aed_pdf())
    upload(client, auth, "pk.csv", fixtures.PKR_CSV.encode())
    for s in client.get("/api/v1/statements", headers=auth).json():
        client.post(f"/api/v1/statements/{s['id']}/approve", headers=auth, json={})
    ov = client.get("/api/v1/analytics/overview?month=2025-11-15", headers=auth).json()
    assert ov["currencies"] == ["AED", "PKR"]  # user's default first
    assert (ov["currency"], ov["net_spend"]) == ("AED", "425.63")  # one currency per answer, never summed
    pk = client.get("/api/v1/analytics/overview?month=2025-11-15&currency=PKR", headers=auth).json()
    assert (pk["currency"], pk["net_spend"]) == ("PKR", fixtures.PKR_NET_SPEND)
    trend = client.get("/api/v1/analytics/monthly?months=2&until=2025-11-30&currency=PKR", headers=auth).json()
    assert [(m["month"], m["amount"]) for m in trend] == [("2025-10", "0.00"), ("2025-11", fixtures.PKR_NET_SPEND)]


# ----------------------------------------------------------------- retention & isolation

def test_delete_and_discard(client: TestClient, auth: dict):
    a = upload(client, auth, "a.pdf", fixtures.aed_pdf())
    client.post(f"/api/v1/statements/{a['id']}/approve", headers=auth, json={})
    assert client.get(f"/api/v1/statements/{a['id']}/file", headers=auth).status_code == 200
    kept = client.post(f"/api/v1/statements/{a['id']}/discard-file", headers=auth).json()
    assert kept["has_file"] is False
    assert client.get(f"/api/v1/statements/{a['id']}/file", headers=auth).status_code == 404
    assert client.get("/api/v1/transactions", headers=auth).json()["total"] == 6

    assert client.delete(f"/api/v1/statements/{a['id']}", headers=auth).status_code == 204
    assert client.get("/api/v1/transactions", headers=auth).json()["total"] == 0


def test_statement_isolation(client: TestClient):
    alice = register(client, "sa@example.com")
    bob = register(client, "sb@example.com")
    st = upload(client, alice, "a.csv", fixtures.PKR_CSV.encode())
    row = preview(client, alice, st["id"])["transactions"][0]
    for method, url in [
        ("get", f"/api/v1/statements/{st['id']}"),
        ("get", f"/api/v1/statements/{st['id']}/preview"),
        ("get", f"/api/v1/statements/{st['id']}/file"),
        ("post", f"/api/v1/statements/{st['id']}/discard-file"),
        ("delete", f"/api/v1/statements/{st['id']}"),
    ]:
        assert getattr(client, method)(url, headers=bob).status_code == 404, url
    r = client.patch(f"/api/v1/statements/{st['id']}/transactions/{row['id']}", headers=bob, json={"amount": "1"})
    assert r.status_code == 404
    assert client.get("/api/v1/statements", headers=bob).json() == []
    # Bob uploading the same bytes is not a "duplicate" of Alice's file.
    upload(client, bob, "a.csv", fixtures.PKR_CSV.encode())


def test_category_merge_moves_transactions(client: TestClient, auth: dict):
    st = upload(client, auth, "adcb.pdf", fixtures.aed_pdf())
    rows = preview(client, auth, st["id"])["transactions"]
    custom = client.post("/api/v1/categories", headers=auth, json={"name": "Coffee runs"}).json()
    sb = by_desc(rows, "STARBUCKS")
    client.patch(f"/api/v1/statements/{st['id']}/transactions/{sb['id']}", headers=auth, json={"category_id": custom["id"]})
    client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={})
    coffee = next(c for c in client.get("/api/v1/categories", headers=auth).json() if c["system_key"] == "coffee")
    client.post(f"/api/v1/categories/{custom['id']}/merge", headers=auth, json={"target_id": coffee["id"]})
    assert client.get(f"/api/v1/transactions/{sb['id']}", headers=auth).json()["category_id"] == coffee["id"]


def test_regressions_description_and_row_currency(client: TestClient):
    # A PKR user uploading an AED Excel statement: the Currency column decides, not the user's default.
    h = register_with_currency(client, "reg@example.com", "PKR")
    st = upload(client, h, "enbd.xlsx", fixtures.aed_xlsx())
    s = preview(client, h, st["id"])["statement"]
    assert (s["currency"], s["currency_source"]) == ("AED", "document")
    assert not any("never mixed" in w for w in s["warnings"])
    # Words before an amount must not be mistaken for a currency code ("THANK YOU 1,000.00").
    st2 = upload(client, h, "adcb.pdf", fixtures.aed_pdf())
    rows = preview(client, h, st2["id"])["transactions"]
    assert by_desc(rows, "PAYMENT")["original_description"] == "PAYMENT RECEIVED THANK YOU"
