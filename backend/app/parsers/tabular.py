"""Find the transaction table in CSV/Excel rows and map its columns."""

import re

from app.parsers.base import RawTxn
from app.utils.currency import CURRENCIES

# Ordered: earlier synonyms win. Matching is on normalised header text.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "date": ("transaction date", "trans date", "txn date", "tran date", "purchase date", "date"),
    "posting_date": ("posting date", "post date", "posted date", "posted", "value date", "settlement date", "process date"),
    "description": ("transaction description", "transaction details", "description", "details", "narration",
                    "narrative", "particulars", "merchant name", "merchant", "payee", "memo", "transaction"),
    "original_amount": ("original amount", "foreign amount", "fx amount", "transaction currency amount", "amount in original currency"),
    "original_currency": ("original currency", "foreign currency", "transaction currency", "fx currency"),
    "debit": ("debit amount", "debit", "debits", "withdrawal", "withdrawals", "charges", "money out", "dr"),
    "credit": ("credit amount", "credit", "credits", "deposit", "deposits", "payments", "money in", "cr"),
    "amount": ("billing amount", "billed amount", "transaction amount", "amount", "amt", "value"),
    "currency": ("billing currency", "currency", "ccy", "curr"),
    "reference": ("reference number", "reference no", "ref no", "reference", "ref", "transaction id", "auth code"),
}
_REQUIRED_ANY_AMOUNT = ("amount", "debit", "credit")


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (h or "").lower())).strip()


def _currency_in_header(h: str) -> str | None:
    for token in re.findall(r"[A-Z]{3}", (h or "").upper()):
        if token in CURRENCIES and token not in {"AMT"}:
            return token
    return None


def map_header(row: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    normed = [_norm(c) for c in row]
    for field, names in SYNONYMS.items():
        for name in names:
            for idx, h in enumerate(normed):
                if idx in mapping.values() or not h:
                    continue
                if h == name or (len(name) > 3 and (h.startswith(name + " ") or h.endswith(" " + name))):
                    mapping[field] = idx
                    break
            if field in mapping:
                break
    return mapping


def find_table(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    best: tuple[int, int, dict[str, int]] | None = None
    for i, row in enumerate(rows[:40]):
        m = map_header(row)
        if "date" not in m and "posting_date" in m:
            m["date"] = m.pop("posting_date")
        if "date" in m and "description" in m and any(k in m for k in _REQUIRED_ANY_AMOUNT):
            score = len(m)
            if best is None or score > best[0]:
                best = (score, i, m)
    return (best[1], best[2]) if best else None


def rows_to_raw(rows: list[list[str]]) -> tuple[list[RawTxn], str | None]:
    """Returns raw transactions plus a currency named in an amount header (e.g. 'Amount (PKR)')."""
    found = find_table(rows)
    if not found:
        return [], None
    header_idx, m = found
    header = rows[header_idx]
    header_currency = None
    for key in ("amount", "debit", "credit"):
        if key in m:
            header_currency = header_currency or _currency_in_header(header[m[key]])

    def get(row: list[str], key: str) -> str:
        idx = m.get(key)
        return row[idx].strip() if idx is not None and idx < len(row) and row[idx] is not None else ""

    out: list[RawTxn] = []
    blank_run = 0
    for offset, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
        if not any((c or "").strip() for c in row):
            blank_run += 1
            if blank_run >= 3 and out:
                break
            continue
        blank_run = 0
        desc = get(row, "description")
        if not get(row, "date") and not desc:
            continue
        if re.match(r"^(sub)?total|^closing balance|^opening balance", desc.lower()) and not get(row, "date"):
            continue
        out.append(
            RawTxn(
                date=get(row, "date"),
                posting_date=get(row, "posting_date"),
                description=desc,
                amount=get(row, "amount"),
                debit=get(row, "debit"),
                credit=get(row, "credit"),
                currency=get(row, "currency"),
                original_amount=get(row, "original_amount"),
                original_currency=get(row, "original_currency"),
                reference=get(row, "reference"),
                source_line=offset,
            )
        )
    return out, header_currency
