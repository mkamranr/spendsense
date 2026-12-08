"""Credit/debit detection on single-amount statements (regression: a "45.00CR" with the
marker glued to the number was missed, the payment line then looked like an unmarked
positive credit, and every purchase on the statement was flipped to a refund)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.parsers.text_lines import parse_lines
from app.parsers.values import parse_amount
from app.services.normalization import build_drafts
from tests import fixtures
from tests.test_statements import preview, upload

PURCHASES = [
    ("20/10/2026 21/10/2026 NOOR AL SAFA AUTO SPA ABU DHABI ARE", "145.00"),
    ("20/10/2026 21/10/2026 NOOR AL SAFA AUTO SPA ABU DHABI ARE", "12.00"),
    ("22/10/2026 22/10/2026 MCDONALDS 1840264 ABU DHABI ARE", "16.00"),
    ("21/10/2026 22/10/2026 CAFETERIA TEA TREND B ABU DHABI ARE", "3.50"),
    ("21/10/2026 22/10/2026 KFC SHARJAH ARE", "52.00"),
    ("22/10/2026 23/10/2026 AMAZONUFR DI DUBAI ARE", "45.08"),
    ("23/10/2026 25/10/2026 PAY* ABU DHABI ARE", "60.00"),
    ("23/10/2026 25/10/2026 AL GHABAT CITY ABUDHABI ARE", "8.00"),
    ("23/10/2026 25/10/2026 KARAK MOHAMED BATOUN C ABU DHABI ARE", "3.00"),
    ("24/10/2026 25/10/2026 SHAY AL THAHABI CAFETE ABU DHABI ARE", "28.00"),
    ("24/10/2026 25/10/2026 NAWELNI GROCERY ABU DHABI ARE", "11.50"),
    ("24/10/2026 25/10/2026 FRESH & TASTY CAFE-BR ABU DHABI ARE", "12.00"),
    ("25/10/2026 26/10/2026 AL GHABAT CITY ABUDHABI ARE", "42.82"),
    ("25/10/2026 26/10/2026 AL AJWA RESTAURANT SOL ABU DHABI ARE", "23.50"),
    ("27/10/2026 28/10/2026 KARAK MOHAMED BATOUN C ABU DHABI ARE", "6.00"),
    ("27/10/2026 28/10/2026 EASY WAY LAUNDRY LLC S ABU DHABI ARE", "8.00"),
    ("27/10/2026 28/10/2026 AMAZONUFR DI DUBAI ARE", "68.97"),
    ("27/10/2026 28/10/2026 AL GHABAT CITY ABUDHABI ARE", "30.00"),
]
CREDITS = [  # (line, expected type)
    ("13/10/2026 14/10/2026 AMAZON.AE DUBAI ARE 45.00CR", "refund"),
    ("15/10/2026 15/10/2026 PAYMENT RECEIVED - THANK YOU 2,500.00CR", "payment"),
    ("16/10/2026 16/10/2026 MOBILE BANKING PAYMENT 1,000.00CR", "payment"),
    ("17/10/2026 17/10/2026 DIRECT DEBIT 750.00CR", "payment"),
    ("18/10/2026 18/10/2026 AMAZON PAYMENTS REFUND 20.00CR", "refund"),
]


def _drafts(lines: list[str]):
    return build_drafts(parse_lines(["\n".join(lines)]), statement_currency="AED", reference_date=date(2026, 10, 31)).drafts


@pytest.mark.parametrize("text,marker", [
    ("45.00CR", "credit"), ("45.00 CR", "credit"), ("1,234.00CR", "credit"), ("45.00Cr", "credit"), ("45.00 cr.", "credit"),
    ("45.00DR", "debit"), ("+45.00", "credit"), ("45.00+", "credit"), ("45.00", None), ("-45.00", None),
])
def test_credit_and_debit_markers(text: str, marker: str | None):
    assert parse_amount(text).marker == marker


def test_purchases_stay_purchases_when_credits_are_marked_cr():
    drafts = _drafts([f"{d} {a}" for d, a in PURCHASES] + [c for c, _ in CREDITS])
    assert len(drafts) == len(PURCHASES) + len(CREDITS)
    by_desc = {}
    for d in drafts:
        by_desc.setdefault(d.original_description, []).append(d)
    for d in drafts[: len(PURCHASES)]:
        assert (d.transaction_type.value, d.direction) == ("purchase", "debit"), d.original_description
    for d, (_, expected) in zip(drafts[len(PURCHASES):], CREDITS):
        assert (d.transaction_type.value, d.direction) == (expected, "credit"), d.original_description


def test_plus_sign_marks_credits():
    drafts = _drafts([f"{d} {a}" for d, a in PURCHASES[:5]] + ["13/10/2026 14/10/2026 AMAZON.AE DUBAI ARE +45.00",
                                                                 "14/10/2026 14/10/2026 NOON.COM DUBAI ARE 30.00+"])
    assert [d.transaction_type.value for d in drafts] == ["purchase"] * 5 + ["refund", "refund"]


def test_unmarked_statements_still_infer_the_sign():
    # No markers at all: credits printed negative (the common unmarked convention).
    drafts = _drafts(["01/10/2026 KFC SHARJAH 52.00", "02/10/2026 LULU 100.00", "03/10/2026 AMAZON.AE -45.00",
                      "04/10/2026 PAYMENT RECEIVED THANK YOU -500.00"])
    assert [(d.transaction_type.value, d.direction) for d in drafts] == [
        ("purchase", "debit"), ("purchase", "debit"), ("refund", "credit"), ("payment", "credit")]


def test_uploaded_pdf_statement(client: TestClient, auth: dict):
    lines = ["Credit Card Statement", "Statement Period: 01/10/2026 to 31/10/2026", "Card Currency: AED", "",
             "Transaction Date Posting Date Description Amount (AED)"]
    lines += [f"{d} {a}" for d, a in PURCHASES] + [c for c, _ in CREDITS]
    st = upload(client, auth, "oct-2026.pdf", fixtures._pdf_from_lines(lines))
    rows = preview(client, auth, st["id"])["transactions"]
    types = [r["transaction_type"] for r in rows]
    assert types.count("purchase") == len(PURCHASES), types
    assert types.count("payment") == 3 and types.count("refund") == 2
    overview_spend = sum(float(r["amount"]) for r in rows if r["transaction_type"] == "purchase")
    assert round(overview_spend, 2) == 575.37
