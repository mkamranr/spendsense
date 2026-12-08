"""Cards are recognised from the statement and added when new (only the last four digits)."""

from fastapi.testclient import TestClient

from tests import fixtures
from tests.conftest import owner_engine
from tests.test_statements import preview, upload

from sqlalchemy import text


def pdf(card_line: str, month: str = "11", extra: list[str] | None = None) -> bytes:
    lines = ["ADCB TouchPoints Platinum Credit Card", card_line, f"Statement Period: 01/{month}/2026 to 28/{month}/2026",
             "Card Currency: AED", "", "Trans Date Post Date Description Amount",
             f"05/{month}/2026 06/{month}/2026 CARREFOUR MALL OF EMIRATES 245.50",
             f"07/{month}/2026 08/{month}/2026 ENOC STATION 1021 DUBAI 120.00", *(extra or [])]
    return fixtures._pdf_from_lines(lines)


def cards(client: TestClient, auth: dict) -> list[dict]:
    return client.get("/api/v1/cards", headers=auth).json()


def add_card(client: TestClient, auth: dict, last4: str, bank: str = "ADCB") -> dict:
    r = client.post("/api/v1/cards", headers=auth, json={"bank_name": bank, "card_name": "My card", "last_four_digits": last4,
                                                          "card_network": "Visa", "currency": "AED"})
    assert r.status_code == 201, r.text
    return r.json()


def test_new_card_is_added_from_the_statement(client: TestClient, auth: dict):
    st = upload(client, auth, "adcb-nov.pdf", pdf("Card Number: 4512 XXXX XXXX 1234"))
    p = preview(client, auth, st["id"])
    [card] = cards(client, auth)
    assert (card["bank_name"], card["card_name"], card["last_four_digits"], card["card_network"], card["currency"], card["source"]) == (
        "ADCB", "TouchPoints Platinum Credit Card", "1234", "Visa", "AED", "statement")
    assert p["statement"]["credit_card_id"] == card["id"]
    assert all(t["credit_card_id"] == card["id"] for t in p["transactions"])
    assert any("Added ADCB TouchPoints Platinum Credit Card ending 1234" in w for w in p["statement"]["warnings"])
    notes = client.get("/api/v1/notifications", headers=auth).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["kind"] == "card_added" and "1234" in n["title"] for n in items)

    # Next month's statement for the same card: linked, not added again.
    st2 = upload(client, auth, "adcb-dec.pdf", pdf("Card No: ************1234", month="12"))
    assert preview(client, auth, st2["id"])["statement"]["credit_card_id"] == card["id"]
    assert len(cards(client, auth)) == 1


def test_existing_card_is_matched(client: TestClient, auth: dict):
    mine = add_card(client, auth, "1234")
    add_card(client, auth, "9999")
    st = upload(client, auth, "a.pdf", pdf("Your card ending in 1234"))
    s = preview(client, auth, st["id"])["statement"]
    assert s["credit_card_id"] == mine["id"] and not any("card" in w.lower() for w in s["warnings"])
    assert len(cards(client, auth)) == 2


def test_same_digits_at_another_bank_is_a_different_card(client: TestClient, auth: dict):
    add_card(client, auth, "1234", bank="HSBC")
    st = upload(client, auth, "a.pdf", pdf("Card Number: 5243 12** **** 1234"))
    assert {(c["bank_name"], c["card_network"]) for c in cards(client, auth)} == {("HSBC", "Visa"), ("ADCB", "Mastercard")}
    assert preview(client, auth, st["id"])["statement"]["credit_card_id"] != cards(client, auth)[0]["id"]


def test_card_chosen_at_upload_wins(client: TestClient, auth: dict):
    chosen = add_card(client, auth, "5678")
    st = upload(client, auth, "a.pdf", pdf("Card Number: 4512 XXXX XXXX 1234"), credit_card_id=chosen["id"])
    s = preview(client, auth, st["id"])["statement"]
    assert s["credit_card_id"] == chosen["id"] and len(cards(client, auth)) == 1
    assert any("looks like it's for the card ending 1234" in w for w in s["warnings"])


def test_no_card_number_on_the_statement(client: TestClient, auth: dict):
    st = upload(client, auth, "a.pdf", pdf("Statement summary"))
    assert preview(client, auth, st["id"])["statement"]["credit_card_id"] is None and cards(client, auth) == []
    only = add_card(client, auth, "4444")
    st = upload(client, auth, "b.pdf", pdf("Statement summary", month="10"))
    s = preview(client, auth, st["id"])["statement"]
    assert s["credit_card_id"] == only["id"] and any("No card number was found" in w for w in s["warnings"])


def test_spreadsheet_header_and_supplementary_cards(client: TestClient, auth: dict):
    st = upload(client, auth, "enbd.xlsx", fixtures.aed_xlsx())  # "Card ending | 0917" above the table
    [card] = cards(client, auth)
    assert (card["bank_name"], card["last_four_digits"]) == ("Emirates NBD", "0917")
    assert preview(client, auth, st["id"])["statement"]["credit_card_id"] == card["id"]

    st = upload(client, auth, "a.pdf", pdf("Primary card XXXX-XXXX-XXXX-1111", extra=["Supplementary card XXXX-XXXX-XXXX-2222"]))
    s = preview(client, auth, st["id"])["statement"]
    assert [c["last_four_digits"] for c in cards(client, auth)] == ["0917", "1111"]
    assert any("supplementary card(s) ending 2222" in w for w in s["warnings"])


def test_full_card_numbers_are_never_stored(client: TestClient, auth: dict):
    st = upload(client, auth, "a.pdf", pdf("Card Number: 4111 1111 1111 1111"))
    assert preview(client, auth, st["id"])["statement"]["processing_status"] == "awaiting_review"
    assert [c["last_four_digits"] for c in cards(client, auth)] == ["1111"]
    with owner_engine.connect() as conn:
        tables = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
        dump = "\n".join(str(conn.execute(text(f'SELECT * FROM "{t}"')).all()) for t in tables)
    assert "4111111111111111" not in dump and "4111 1111 1111 1111" not in dump
