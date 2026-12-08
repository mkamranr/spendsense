"""Parsing of amounts and dates in the many shapes statements use."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.utils.currency import CURRENCIES, CURRENCY_ALIASES

# ---------------------------------------------------------------- amounts

# CR/DR may be glued to the number ("45.00CR"), so no word boundary is required before it.
_CRDR = re.compile(r"(?<![A-Za-z])(CR|DR|CREDIT|DEBIT)\b\.?", re.I)
_CODE = re.compile(r"\b([A-Z]{3})\b")


@dataclass(frozen=True)
class ParsedAmount:
    value: Decimal  # signed as written (negative if "-", "(…)" or trailing "-")
    marker: str | None  # "credit" / "debit" if the text said CR/DR
    currency: str | None


def detect_decimal_comma(samples: Iterable[str]) -> bool:
    """True when amounts are written 1.234,56 rather than 1,234.56."""
    comma = dot = 0
    for s in samples:
        s = _CRDR.sub("", s).strip().rstrip("-) ")
        if re.search(r"\d,\d{1,2}$", s):
            comma += 1
        elif re.search(r"\d\.\d{1,3}$", s):
            dot += 1
    return comma > dot


def parse_amount(text: str, decimal_comma: bool = False) -> ParsedAmount | None:
    s = (text or "").strip()
    if not s:
        return None
    marker = None
    m = _CRDR.search(s)
    if m:
        marker = "credit" if m.group(1).upper().startswith("C") else "debit"
        s = _CRDR.sub("", s)
    elif s.startswith("+") or s.endswith("+"):  # "+45.00" / "45.00+": banks that mark credits with a plus
        marker = "credit"
        s = s.replace("+", "")
    currency = None
    for token in _CODE.findall(s.upper()):
        if token in CURRENCIES:
            currency = token
            break
    for alias in sorted(CURRENCY_ALIASES, key=len, reverse=True):
        if alias in s.upper():
            currency = currency or CURRENCY_ALIASES[alias]
            s = s.upper().replace(alias, "")
            break
    if currency and currency in s.upper():
        s = s.upper().replace(currency, "")
    negative = False
    s = s.strip()
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    s = s.strip()
    if s.endswith("-"):
        negative, s = True, s[:-1]
    if re.sub(r"[^0-9.,\-]", "", s).startswith("-"):
        negative = True
    digits = re.sub(r"[^0-9.,]", "", s)
    if not re.search(r"\d", digits):
        return None
    if decimal_comma:
        digits = digits.replace(".", "").replace(",", ".")
    else:
        digits = digits.replace(",", "")
    if digits.count(".") > 1:
        head, _, tail = digits.rpartition(".")
        digits = head.replace(".", "") + "." + tail
    try:
        value = Decimal(digits)
    except InvalidOperation:
        return None
    return ParsedAmount(-value if negative else value, marker, currency)


# ---------------------------------------------------------------- dates

_FULL_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d",
    "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y",
    "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y",
    "%d %b %Y", "%d-%b-%Y", "%d %b %y", "%d-%b-%y", "%d %B %Y", "%d-%B-%Y", "%d%b%Y", "%d%b%y",
    "%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%B %d %Y",
)
# Formats without a year; the year is inferred from the statement period.
_YEARLESS_FORMATS = ("%d/%m", "%d-%m", "%d %b", "%d-%b", "%d%b", "%b %d", "%m/%d")
_DAY_FIRST = {f for f in _FULL_FORMATS + _YEARLESS_FORMATS if f.startswith("%d")}


@dataclass(frozen=True)
class DateFormat:
    fmt: str
    yearless: bool
    ambiguous: bool  # another day/month order would parse the same samples


def _clean_date(s: str) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    s = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?.*$", "", s) if re.match(r"\d{4}-\d{2}-\d{2}", s) else s
    return s.replace(",", ", ").replace(" ,", ",").replace(",  ", ", ")


def _try(s: str, fmt: str, yearless: bool) -> date | None:
    try:
        if yearless:
            return datetime.strptime(f"{s} 2000", f"{fmt} %Y").date()  # leap year so 29 Feb parses
        return datetime.strptime(s, fmt).date()
    except ValueError:
        return None


def choose_date_format(samples: list[str]) -> DateFormat | None:
    values = [_clean_date(s) for s in samples if s and s.strip()]
    if not values:
        return None
    scores: list[tuple[int, str, bool]] = []
    for yearless, formats in ((False, _FULL_FORMATS), (True, _YEARLESS_FORMATS)):
        for fmt in formats:
            ok = sum(1 for v in values if _try(v, fmt, yearless))
            if ok:
                scores.append((ok, fmt, yearless))
    if not scores:
        return None
    best = max(s[0] for s in scores)
    if best < max(1, int(len(values) * 0.6)):
        return None
    tied = [s for s in scores if s[0] == best]
    # Prefer full-year formats, then day-first (the common order outside the US).
    tied.sort(key=lambda s: (s[2], s[1] not in _DAY_FIRST))
    _, fmt, yearless = tied[0]
    ambiguous = any(t[1] != fmt and t[2] == yearless and (t[1] in _DAY_FIRST) != (fmt in _DAY_FIRST) for t in tied)
    return DateFormat(fmt, yearless, ambiguous)


def parse_date(s: str, fmt: DateFormat | None, reference: date | None) -> tuple[date | None, bool]:
    """Returns (date, year_was_inferred)."""
    if not fmt or not s or not s.strip():
        return None, False
    d = _try(_clean_date(s), fmt.fmt, fmt.yearless)
    if d is None:
        return None, False
    if not fmt.yearless:
        return d, False
    ref = reference or date.today()
    try:
        candidate = d.replace(year=ref.year)
    except ValueError:  # 29 Feb in a non-leap year
        candidate = d.replace(year=ref.year, day=28)
    if candidate > ref + timedelta(days=7):
        candidate = candidate.replace(year=ref.year - 1)
    return candidate, True


def parse_any_date(s: str) -> date | None:
    """For one-off values such as a printed statement period."""
    fmt = choose_date_format([s])
    d, _ = parse_date(s, fmt, None)
    return d
