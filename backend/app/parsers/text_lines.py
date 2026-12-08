"""Turn PDF / OCR page text into raw transactions and statement summary facts.

Statements print one transaction per line: one or two dates, a description, and
an amount (optionally followed by CR/DR), sometimes with a foreign-currency
amount before the billed amount."""

import re
from collections import Counter

from app.parsers.base import RawTxn, Summary
from app.parsers.values import parse_amount
from app.utils.currency import CURRENCIES

_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
DATE = (
    r"(?:\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?"
    rf"|\d{{1,2}}-{_MON}(?:-\d{{2,4}})?"
    rf"|\d{{1,2}} ?{_MON}(?:,? \d{{4}})?"
    rf"|{_MON} \d{{1,2}}(?:,? \d{{4}})?)"
)
# Credits may be marked "CR" (with or without a space) or with a plus sign before or after.
_AMOUNT = r"(?:\(?(?:\+\s?|-)?(?:[A-Z]{3}\s?)?-?\d{1,3}(?:[,.' ]\d{3})*(?:[.,]\d{1,3})\)?-?(?:\s?(?:CR|DR|Cr|Dr)|\+)?)"
_AMOUNT_INT = r"(?:\(?(?:\+\s?|-)?(?:[A-Z]{3}\s?)?-?\d{1,3}(?:[,.' ]\d{3})*\)?-?(?:\s?(?:CR|DR|Cr|Dr)|\+)?)"


def _line_re(zero_decimals: bool) -> re.Pattern[str]:
    amt = _AMOUNT_INT if zero_decimals else _AMOUNT
    return re.compile(
        rf"^\s*(?P<d1>{DATE})\s+(?:(?P<d2>{DATE})\s+)?(?P<desc>.+?)\s+(?P<amt>{amt})\s*$",
        re.I,
    )


_FX_IN_DESC = re.compile(r"\s+(?P<cur>[A-Z]{3})\s+(?P<amt>\d[\d,]*\.\d{1,3})\s*$")
_REF_IN_DESC = re.compile(r"\b(?:REF|REFERENCE|AUTH)[\s:#.]*([A-Z0-9]{5,})\b", re.I)
_SKIP_DESC = re.compile(r"^(?:opening|closing|previous|new|statement)\s+balance|^total\b|^balance\b|^sub-?total", re.I)


def parse_lines(pages: list[str], zero_decimals: bool = False) -> list[RawTxn]:
    pattern = _line_re(zero_decimals)
    out: list[RawTxn] = []
    line_no = 0
    for page in pages:
        for raw_line in page.splitlines():
            line_no += 1
            line = re.sub(r"[|]", " ", raw_line).strip()
            m = pattern.match(line)
            if not m:
                continue
            desc, amt = m.group("desc"), m.group("amt")
            prefix = re.match(r"^\(?-?([A-Za-z]{3})\s?", amt)
            if prefix and prefix.group(1).upper() not in CURRENCIES:
                desc, amt = f"{desc} {prefix.group(1)}", amt[prefix.end(1):].strip()
            desc = re.sub(r"\s{2,}", " ", desc).strip(" -")
            if _SKIP_DESC.match(desc) or len(desc) < 2:
                continue
            txn = RawTxn(date=m.group("d1"), posting_date=m.group("d2") or "", description=desc, amount=amt,
                         source_line=line_no)
            fx = _FX_IN_DESC.search(desc)
            if fx and fx.group("cur") in CURRENCIES:
                txn.original_currency, txn.original_amount = fx.group("cur"), fx.group("amt")
                txn.description = desc[: fx.start()].strip()
            ref = _REF_IN_DESC.search(txn.description)
            if ref:
                txn.reference = ref.group(1)
            out.append(txn)
    return out


# ---------------------------------------------------------------- summary

_PERIOD = re.compile(
    rf"(?:statement|billing)?\s*period\s*(?:from)?\s*[:\-]?\s*(?P<a>{DATE})\s*(?:to|-|–|until|through)\s*(?P<b>{DATE})",
    re.I,
)
_FROM_TO = re.compile(rf"\bfrom\s+(?P<a>{DATE})\s+to\s+(?P<b>{DATE})", re.I)
_STATEMENT_DATE = re.compile(rf"statement\s+date\s*[:\-]?\s*(?P<d>{DATE})", re.I)
_MONEY = r"(?P<v>\(?-?(?:[A-Z]{3}\s?)?\d[\d,]*(?:\.\d{1,3})?\)?(?:\s?(?:CR|DR))?)"
_TOTALS = {
    "opening_balance": re.compile(rf"(?:opening|previous|last statement)\s+balance\s*[:\-]?\s*{_MONEY}", re.I),
    "closing_balance": re.compile(rf"(?:closing|new|statement|current)\s+balance\s*[:\-]?\s*{_MONEY}", re.I),
    "total_debits": re.compile(
        rf"total\s+(?:purchases|debits|charges|new charges|purchases\s*(?:&|and)\s*charges|spend)\s*[:\-]?\s*{_MONEY}", re.I
    ),
    "total_credits": re.compile(rf"total\s+(?:credits|payments(?:\s*(?:&|and)\s*credits)?)\s*[:\-]?\s*{_MONEY}", re.I),
}
_CURRENCY_LABEL = re.compile(r"(?:card\s+|statement\s+|billing\s+)?currency\s*[:\-]?\s*([A-Z]{3})\b", re.I)
_CODE_NEAR_AMOUNT = re.compile(r"(?:\b([A-Z]{3})\s?\d[\d,]*\.\d{2}\b|\(([A-Z]{3})\))")

BANKS = {
    "ADCB": ("ADCB", "ABU DHABI COMMERCIAL BANK"),
    "Emirates NBD": ("EMIRATES NBD", "EMIRATESNBD"),
    "First Abu Dhabi Bank": ("FIRST ABU DHABI BANK", "BANKFAB"),
    "Mashreq": ("MASHREQ",),
    "Dubai Islamic Bank": ("DUBAI ISLAMIC BANK",),
    "RAKBANK": ("RAKBANK", "NATIONAL BANK OF RAS AL KHAIMAH"),
    "HSBC": ("HSBC",),
    "Citibank": ("CITIBANK", "CITI CARDS"),
    "Standard Chartered": ("STANDARD CHARTERED",),
    "HBL": ("HABIB BANK LIMITED", "HBL"),
    "Meezan Bank": ("MEEZAN BANK",),
    "UBL": ("UNITED BANK LIMITED", "UBL"),
    "MCB": ("MCB BANK",),
    "Bank Alfalah": ("BANK ALFALAH",),
    "Chase": ("JPMORGAN CHASE", "CHASE"),
    "American Express": ("AMERICAN EXPRESS",),
    "Capital One": ("CAPITAL ONE",),
    "Barclays": ("BARCLAYS",),
    "HDFC Bank": ("HDFC BANK",),
    "ICICI Bank": ("ICICI BANK",),
    "Al Rajhi Bank": ("AL RAJHI",),
}


def detect_bank(text: str) -> str | None:
    upper = text.upper()
    for bank, needles in BANKS.items():
        for n in needles:
            if re.search(rf"(?<![A-Z]){re.escape(n)}(?![A-Z])", upper):
                return bank
    return None


def detect_currency(text: str) -> str | None:
    m = _CURRENCY_LABEL.search(text)
    if m and m.group(1).upper() in CURRENCIES:
        return m.group(1).upper()
    counts = Counter(c for pair in _CODE_NEAR_AMOUNT.findall(text) for c in pair if c and c in CURRENCIES)
    return counts.most_common(1)[0][0] if counts else None


def extract_summary(pages: list[str], decimal_comma: bool = False) -> Summary:
    text = "\n".join(pages)
    head = "\n".join(pages[:2])
    s = Summary(bank=detect_bank(head), currency=detect_currency(text))
    m = _PERIOD.search(text) or _FROM_TO.search(text)
    if m:
        s.period_start, s.period_end = m.group("a"), m.group("b")
    elif sd := _STATEMENT_DATE.search(text):
        s.period_end = sd.group("d")
    for field, rx in _TOTALS.items():
        if mm := rx.search(text):
            parsed = parse_amount(mm.group("v"), decimal_comma)
            if parsed is not None:
                setattr(s, field, abs(parsed.value))
    return s
