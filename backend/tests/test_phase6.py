"""Phase 6: recurring payments, notifications, reports, export, assistant, merchant analytics."""

import csv
import io
import json
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pdfplumber
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.analytics.filters import month_start, shift_months
from app.llm import openai_compatible
from app.services.recurring_service import detect
from tests import fixtures
from tests.conftest import register
from tests.test_statements import upload

TODAY = date.today()
M0 = month_start(TODAY)
M = {n: shift_months(M0, n) for n in range(-6, 1)}  # M[-1] = last full month


def history_rows() -> list[tuple[str, str, str]]:
    rows = []
    for i, n in enumerate(range(-6, 0)):
        m = M[n]
        rows.append((m.replace(day=5).isoformat(), "NETFLIX.COM", "59.00" if n >= -2 else "56.00"))      # price rise
        rows.append((m.replace(day=12).isoformat(), "DEWA ONLINE", ["410.00", "455.00", "390.00", "520.00", "480.00", "430.00"][i]))  # bill
        if n <= -4:
            rows.append((m.replace(day=20).isoformat(), "SPOTIFY P1A2B3", "21.99"))                          # cancelled 3 months ago
        rows.append((m.replace(day=8).isoformat(), "TALABAT DUBAI", ["85.00", "120.00", "96.00", "110.00", "140.00", "65.00"][i]))  # varies
        rows.append((m.replace(day=22).isoformat(), "VOX CINEMAS MOE", ["45.00", "80.00", "60.00", "95.00", "52.00", "600.00"][i]))  # entertainment spike last month
    d = M[-6] + timedelta(days=2)
    k = 0
    while d < M0:                                                                                           # weekly groceries, varying
        rows.append((d.isoformat(), "CARREFOUR CITY CENTRE", f"{[120, 260, 95, 310, 180, 220, 140][k % 7]}.00"))
        d += timedelta(days=7)
        k += 1
    for off, amt in ((3, "180.00"), (13, "75.00"), (58, "240.00"), (78, "90.00")):                       # irregular
        rows.append(((M[-6] + timedelta(days=off)).isoformat(), "ZARA DUBAI MALL", amt))
    rows.append((M[-1].replace(day=15).isoformat(), "SHARAF DG MALL OF EMIRATES", "4500.00"))            # large purchase
    rows.append((M0.isoformat(), "ADNOC 1234 ABU DHABI", "150.00"))                                        # this month
    return sorted(rows)


@pytest.fixture
def history(client: TestClient, auth: dict) -> dict:
    st = upload(client, auth, "history.csv", fixtures.statement_csv(history_rows()))
    r = client.post(f"/api/v1/statements/{st['id']}/approve", headers=auth, json={})
    assert r.status_code == 200, r.text
    return {"statement_id": st["id"]}


def recurring_by_name(client, h) -> dict:
    return {r["merchant_name"]: r for r in client.get("/api/v1/recurring", headers=h).json()}


# ------------------------------------------------------------------ recurring

def test_detect_unit_cases():
    d0 = date(2025, 1, 3)
    weekly = [(d0 + timedelta(days=7 * i), Decimal("15.00")) for i in range(6)]
    assert detect(weekly, "fitness", date(2025, 2, 20)).frequency == "weekly"
    quarterly = [(date(2024, m, 10), Decimal("300")) for m in (1, 4, 7, 10)]
    assert detect(quarterly, "insurance", date(2024, 11, 1)).frequency == "quarterly"
    yearly = [(date(2024, 3, 1), Decimal("399")), (date(2025, 3, 2), Decimal("399"))]
    y = detect(yearly, "software", date(2025, 4, 1))
    assert y.frequency == "yearly" and y.next_expected == date(2026, 3, 2)
    assert detect([(d0, Decimal(10)), (d0 + timedelta(days=9), Decimal(10)), (d0 + timedelta(days=50), Decimal(10))], None, d0) is None
    same_day = [(date(2025, m, 1), Decimal("20")) for m in range(1, 6)] + [(date(2025, 3, 1), Decimal("20"))]
    assert detect(same_day, "subscriptions", date(2025, 5, 15)).frequency == "monthly"


def test_recurring_detection_from_history(client: TestClient, auth: dict, history: dict):
    rec = recurring_by_name(client, auth)
    netflix = rec["Netflix"]
    assert netflix["frequency"] == "monthly" and netflix["expected_amount"] == "59.0000"
    assert netflix["annual_cost"] == "708.0000" and netflix["is_active"] and netflix["status"] == "detected"
    assert netflix["next_expected_date"] == M0.replace(day=5).isoformat()  # same day next month
    dewa = rec["DEWA"]
    assert dewa["frequency"] == "monthly" and dewa["amount_varies"] is True  # a bill, not a fixed subscription
    assert "Carrefour" not in rec and "Talabat" not in rec  # repeat visits with varying amounts aren't subscriptions
    assert "Zara" not in rec
    assert rec["Spotify"]["is_active"] is False  # stopped three months ago: possibly cancelled



def test_confirm_dismiss_survive_redetection(client: TestClient, auth: dict, history: dict):
    rec = recurring_by_name(client, auth)
    client.post(f"/api/v1/recurring/{rec['Netflix']['id']}/confirm", headers=auth)
    client.post(f"/api/v1/recurring/{rec['DEWA']['id']}/dismiss", headers=auth)
    after = recurring_by_name(client, auth)  # detect runs again here
    client.post("/api/v1/recurring/detect", headers=auth)
    after = recurring_by_name(client, auth)
    assert after["Netflix"]["status"] == "confirmed" and "DEWA" not in after
    with_dismissed = {r["merchant_name"]: r for r in client.get("/api/v1/recurring?include_dismissed=true", headers=auth).json()}
    assert with_dismissed["DEWA"]["status"] == "dismissed"
    client.post(f"/api/v1/recurring/{rec['DEWA']['id']}/restore", headers=auth)
    assert "DEWA" in recurring_by_name(client, auth)
    hist = client.get(f"/api/v1/recurring/{rec['Netflix']['id']}/history", headers=auth).json()
    assert len(hist) == 6


def test_manual_mark(client: TestClient, auth: dict, history: dict):
    zara = client.get("/api/v1/transactions?q=ZARA", headers=auth).json()["items"][0]
    r = client.post("/api/v1/recurring", headers=auth, json={"transaction_id": zara["id"], "frequency": "quarterly"})
    assert r.status_code == 201 and r.json()["status"] == "manual" and r.json()["frequency"] == "quarterly"
    client.post("/api/v1/recurring/detect", headers=auth)
    assert recurring_by_name(client, auth)["Zara"]["status"] == "manual"


# ------------------------------------------------------------------ notifications

def notes(client, h) -> dict:
    body = client.get("/api/v1/notifications", headers=h).json()
    return body


def test_notifications_after_import(client: TestClient, auth: dict, history: dict):
    body = notes(client, auth)
    kinds = [n["kind"] for n in body["items"]]
    assert "statement_ready" in kinds
    assert sorted(n["title"] for n in body["items"] if n["kind"] == "new_recurring") == [
        "Recurring payment found: DEWA", "Recurring payment found: Netflix", "Recurring payment found: Spotify"]
    assert "large_transaction" in kinds and any("4,500.00" in n["title"] for n in body["items"])
    assert "monthly_increase" in kinds
    spikes = [n for n in body["items"] if n["kind"] == "category_increase"]
    assert any("Entertainment & Travel" in n["title"] for n in spikes)
    assert body["unread"] == len(body["items"])


def test_notifications_dedupe_read_and_settings(client: TestClient, auth: dict, history: dict):
    from app.core.database import system_session
    from app.models import Statement, User
    from app.services import notification_service

    before = len(notes(client, auth)["items"])
    with system_session() as db:
        user = db.query(User).one()
        notification_service.after_import(db, user, db.get(Statement, __import__("uuid").UUID(history["statement_id"])))
    assert len(notes(client, auth)["items"]) == before  # same events don't notify twice

    first = notes(client, auth)["items"][0]
    client.post(f"/api/v1/notifications/{first['id']}/read", headers=auth)
    assert notes(client, auth)["unread"] == before - 1
    client.post("/api/v1/notifications/read-all", headers=auth)
    assert notes(client, auth)["unread"] == 0

    s = client.put("/api/v1/notifications/settings", headers=auth, json={"kinds": {"statement_ready": False}, "large_transaction_multiple": 10}).json()
    assert s["kinds"]["statement_ready"] is False and s["large_transaction_multiple"] == 10
    upload(client, auth, "more.csv", fixtures.statement_csv([(M0.isoformat(), "LULU HYPERMARKET", "80.00")]))
    assert not any(n["kind"] == "statement_ready" and "more.csv" in n["title"] for n in notes(client, auth)["items"])


def test_notifications_isolated(client: TestClient, auth: dict, history: dict):
    other = register(client, "n2@example.com")
    assert notes(client, other)["items"] == []
    nid = notes(client, auth)["items"][0]["id"]
    assert client.post(f"/api/v1/notifications/{nid}/read", headers=other).status_code == 404
    assert client.delete(f"/api/v1/notifications/{nid}", headers=other).status_code == 404


# ------------------------------------------------------------------ reports

def generate(client, h, **body) -> tuple[dict, bytes]:
    r = client.post("/api/v1/reports/generate", headers=h, json=body)
    assert r.status_code == 202, r.text
    rep = client.get(f"/api/v1/reports/{r.json()['id']}", headers=h).json()
    assert rep["status"] == "ready", rep
    dl = client.get(f"/api/v1/reports/{rep['id']}/download", headers=h)
    assert dl.status_code == 200
    return rep, dl.content


@pytest.mark.parametrize("rtype", ["monthly", "annual", "category", "merchant", "card", "recurring", "transactions"])
@pytest.mark.parametrize("fmt", ["pdf", "csv", "xlsx"])
def test_reports_every_type_and_format(client: TestClient, auth: dict, history: dict, rtype: str, fmt: str):
    params = {"year": M[-1].year} if rtype == "annual" else {"month": M[-1].strftime("%Y-%m")}
    rep, content = generate(client, auth, report_type=rtype, format=fmt, **params)
    assert rep["filename"].endswith(f".{fmt}")
    if fmt == "csv":
        text = content.decode("utf-8-sig")
        assert list(csv.reader(io.StringIO(text)))[0][0]
    elif fmt == "xlsx":
        wb = load_workbook(io.BytesIO(content))
        assert wb["Summary"]["A1"].value and len(wb.sheetnames) >= 2
    else:
        assert content.startswith(b"%PDF")
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            assert "SpendSense" in pdf.pages[0].extract_text()


def test_monthly_report_numbers_match_analytics(client: TestClient, auth: dict, history: dict):
    month = M[-1].strftime("%Y-%m")
    net = client.get(f"/api/v1/analytics/overview?month={month}-01", headers=auth).json()["net_spend"]
    _, pdf_bytes = generate(client, auth, report_type="monthly", format="pdf", month=month)
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        text = "\n".join(p.extract_text() for p in pdf.pages)
    assert f"AED {Decimal(net):,}" in text and "Net spending" in text and "SHARAF DG" in text
    _, xlsx = generate(client, auth, report_type="monthly", format="xlsx", month=month)
    wb = load_workbook(io.BytesIO(xlsx))
    summary = {wb["Summary"].cell(r, 1).value: wb["Summary"].cell(r, 2).value for r in range(4, 16)}
    assert summary["Net spending"] == f"AED {Decimal(net):,}"
    tx = wb["Transactions"]
    assert tx["G1"].value == "Amount (AED)" and tx["G2"].number_format == "#,##0.00"
    _, csv_bytes = generate(client, auth, report_type="transactions", format="csv", month=month)
    assert "4500.00" in csv_bytes.decode("utf-8-sig")
    j = client.get(f"/api/v1/reports/monthly?month={month}", headers=auth).json()
    assert dict(j["summary"])["Net spending"] == f"AED {Decimal(net):,}"


def test_report_validation_and_isolation(client: TestClient, auth: dict, history: dict):
    bad = client.post("/api/v1/reports/generate", headers=auth, json={"report_type": "monthly", "format": "docx"})
    assert bad.status_code == 422
    rep, _ = generate(client, auth, report_type="recurring", format="csv")
    other = register(client, "r2@example.com")
    assert client.get(f"/api/v1/reports/{rep['id']}/download", headers=other).status_code == 404
    assert client.get("/api/v1/reports", headers=other).json() == []
    assert client.delete(f"/api/v1/reports/{rep['id']}", headers=auth).status_code == 204


def test_full_export(client: TestClient, auth: dict, history: dict):
    other = register(client, "x2@example.com")
    upload(client, other, "o.csv", fixtures.statement_csv([("2025-01-02", "OTHER PERSON SHOP", "1.00")]))
    rep, content = generate(client, auth, report_type="full_export", format="zip", include_files=True)
    z = zipfile.ZipFile(io.BytesIO(content))
    names = set(z.namelist())
    assert {"README.txt", "profile.json", "transactions.csv", "transactions.json", "categories.json", "recurring.json", "rules.json"} <= names
    assert any(n.startswith("statements/") for n in names)
    rows = list(csv.DictReader(io.StringIO(z.read("transactions.csv").decode("utf-8-sig"))))
    assert len(rows) == len(history_rows())
    blob = b"".join(z.read(n) for n in names if not n.startswith("statements/"))
    for secret in (b"password_hash", b"$argon2", b"encrypted_api_key", b"OTHER PERSON", b"x2@example.com"):
        assert secret not in blob, secret


# ------------------------------------------------------------------ assistant

def ask(client, h, q) -> dict:
    r = client.post("/api/v1/assistant/ask", headers=h, json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def test_assistant_spec_questions(client: TestClient, auth: dict, history: dict):
    a = ask(client, auth, "How much did I spend on fuel this month?")
    assert a["source"] == "rules" and a["plan"]["intent"] == "spend_total" and "AED 150.00" in a["answer"]

    a = ask(client, auth, "How much did I spend at restaurants in the last three months?")
    assert a["plan"]["period"] == {"kind": "last_n_months", "n": 3}
    assert "Restaurants" in a["interpretation"] or "Food Delivery" in a["interpretation"]

    a = ask(client, auth, "Which merchant received the most money?")
    assert a["plan"]["intent"] == "top_merchants" and "ADNOC" in a["answer"]

    a = ask(client, auth, "Compare my grocery expenses this month with last month.")
    assert a["plan"]["intent"] == "compare_periods" and " vs " in a["answer"] and a["table"]

    a = ask(client, auth, "How much did I spend on subscriptions this year?")
    assert a["plan"]["intent"] == "subscriptions" and "recurring payment" in a["answer"]

    a = ask(client, auth, "Which category increased the most last month?")
    assert a["plan"]["intent"] == "category_change" and a["plan"]["period"]["kind"] == "last_month"

    a = ask(client, auth, "Show transactions above AED 500.")
    assert a["plan"]["intent"] == "list_transactions" and a["plan"]["min_amount"] == "500"
    assert any("4,500.00" in row[2] for row in a["table"]["rows"])

    a = ask(client, auth, "Show me all transactions related to car expenses over AED 200 during the last six months.")
    assert a["plan"]["category"] == "transportation" and a["plan"]["period"] == {"kind": "last_n_months", "n": 6}


def test_assistant_compare_defaults_to_the_period_before(client: TestClient, auth: dict, history: dict):
    """'last month with the month before' must not compare last month with itself."""
    a = ask(client, auth, "Compare my grocery expenses last month with the month before")
    two_ago = shift_months(month_start(date.today()), -2)
    assert a["table"]["rows"][0][0] == "last month"
    assert a["table"]["rows"][1][0] == f"in {two_ago:%B %Y}"
    a = ask(client, auth, "Compare spending this year vs last year")
    assert [r[0] for r in a["table"]["rows"]] == [f"in {date.today().year}", f"in {date.today().year - 1}"]


def test_assistant_numbers_come_from_the_database(client: TestClient, auth: dict, history: dict):
    month = M[-1]
    a = ask(client, auth, f"How much did I spend in {month:%B %Y}?")
    net = client.get(f"/api/v1/analytics/overview?month={month}", headers=auth).json()["net_spend"]
    assert f"AED {Decimal(net):,}" in a["answer"]


def test_assistant_unknown_question_without_ai(client: TestClient, auth: dict, history: dict):
    a = ask(client, auth, "What's the weather like in Dubai?")
    assert a["source"] is None and a["examples"]


class PlannerMock:
    def __init__(self, reply: dict):
        self.reply, self.requests = reply, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        self.requests.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(self.reply)}}]})


def _ai(client, h, reply):
    mock = PlannerMock(reply)
    openai_compatible.TRANSPORT = httpx.MockTransport(mock)
    client.post("/api/v1/ai/providers", headers=h, json={"provider_name": "Local", "preset": "ollama", "provider_type": "local",
                                                          "base_url": "http://ollama:11434/v1", "model_name": "m", "configuration": {"retries": 0}})
    client.put("/api/v1/ai/settings", headers=h, json={"ai_enabled": True, "privacy_level": "local"})
    return mock


def test_assistant_ai_planner(client: TestClient, auth: dict, history: dict):
    mock = _ai(client, auth, {"intent": "spend_total", "category": "Subscriptions", "period": {"kind": "last_n_months", "n": 3}})
    try:
        a = ask(client, auth, "how pricey was my streaming habit lately")
        assert a["source"] == "ai" and a["plan"]["category"] == "Subscriptions"
        assert "AED" in a["answer"]  # computed by the executor, not written by the model
        sent = mock.requests[0]["messages"][1]["content"]
        assert json.loads(sent) == {"question": "how pricey was my streaming habit lately"}  # no transactions or amounts sent
        assert ask(client, auth, "How much did I spend on fuel this month?")["source"] == "rules"  # AI not needed
        assert len(mock.requests) == 1
    finally:
        openai_compatible.TRANSPORT = None


@pytest.mark.parametrize("reply", [
    {"intent": "drop_table", "period": {"kind": "all"}},
    {"intent": "spend_total", "category": "Crypto Yachts"},
    {"intent": "list_transactions", "limit": 10_000},
    {"sql": "SELECT * FROM users"},
])
def test_assistant_rejects_invalid_ai_plans(client: TestClient, auth: dict, history: dict, reply: dict):
    _ai(client, auth, reply)
    try:
        a = ask(client, auth, "how pricey was my streaming habit lately")
        assert a["source"] is None and a["table"] is None
    finally:
        openai_compatible.TRANSPORT = None


# ------------------------------------------------------------------ merchant analytics

def test_merchant_detail(client: TestClient, auth: dict, history: dict):
    netflix = next(m for m in client.get("/api/v1/merchants", headers=auth).json() if m["name"] == "Netflix")
    d = client.get(f"/api/v1/analytics/merchant/{netflix['id']}?month={M[-1]}", headers=auth).json()
    assert d["period"]["net_spend"] == "59.00" and d["all_time"]["visits"] == 6
    assert 28 <= d["all_time"]["average_days_between_visits"] <= 31.5
    assert d["recurring"]["frequency"] == "monthly" and len(d["monthly"]) == 12
    other = register(client, "md2@example.com")
    assert client.get(f"/api/v1/analytics/merchant/{netflix['id']}", headers=other).json()["all_time"]["visits"] == 0
