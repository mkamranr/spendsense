"""Rule-based question → Plan. Handles the common questions with no AI at all; the
optional LLM planner is only tried when this returns None."""

import re
from datetime import date
from decimal import Decimal

from app.assistant.plans import Plan, PeriodSpec
from app.utils.currency import CURRENCIES

_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                       "october", "november", "december"], start=1)}
_MONTHS.update({k[:3]: v for k, v in list(_MONTHS.items())})

# Everyday words → category system_key. Longer phrases are tried first.
SYNONYMS = {
    "groceries": "grocery", "grocery": "grocery", "supermarket": "grocery", "food delivery": "food_delivery", "delivery": "food_delivery",
    "restaurants": "restaurants", "restaurant": "restaurants", "eating out": "restaurants", "dining out": "restaurants", "dining": "food",
    "food": "food", "coffee": "coffee", "cafes": "coffee", "fuel": "fuel", "petrol": "fuel", "gas station": "fuel", "parking": "parking",
    "taxi": "taxi", "taxis": "taxi", "rides": "taxi", "public transport": "public_transport", "car expenses": "transportation",
    "car": "transportation", "transport": "transportation", "transportation": "transportation", "shopping": "shopping",
    "online shopping": "online_shopping", "clothes": "clothing", "clothing": "clothing", "electronics": "electronics",
    "bills": "bills", "utilities": "utilities", "electricity": "utilities", "phone": "telecom", "mobile": "telecom", "internet": "telecom",
    "rent": "rent_housing", "insurance": "insurance", "subscriptions": "subscriptions", "subscription": "subscriptions",
    "software": "software", "government": "government", "health": "health", "healthcare": "healthcare", "doctor": "healthcare",
    "pharmacy": "pharmacy", "medicine": "pharmacy", "gym": "fitness", "fitness": "fitness", "beauty": "beauty", "travel": "travel",
    "flights": "travel", "hotels": "travel", "entertainment": "entertainment_events", "movies": "entertainment_events",
    "education": "education", "school": "education", "kids": "children", "pets": "pets", "gifts": "gifts", "charity": "donations",
    "donations": "donations", "fees": "bank_charges", "bank charges": "bank_charges", "interest": "bank_charges",
    "cash": "cash_withdrawal", "atm": "cash_withdrawal", "investments": "investments",
}


def _n(token: str) -> int | None:
    return int(token) if token.isdigit() else _NUM.get(token)


def _periods(q: str) -> list[tuple[int, PeriodSpec]]:
    found: list[tuple[int, PeriodSpec]] = []
    for m in re.finditer(r"(?:last|past|previous)\s+(\d+|\w+)\s+months?", q):
        n = _n(m.group(1))
        if n:
            found.append((m.start(), PeriodSpec(kind="last_n_months", n=min(n, 36))))
    for m in re.finditer(r"(?:last|past)\s+(\d+|\w+)\s+days?", q):
        n = _n(m.group(1))
        if n:
            found.append((m.start(), PeriodSpec(kind="last_n_days", n=min(n, 366))))
    for m in re.finditer(r"(?:last|past) week|this week", q):
        found.append((m.start(), PeriodSpec(kind="last_n_days", n=7)))
    for pattern, kind in ((r"this month|so far this month|current month", "this_month"), (r"last month|previous month|past month", "last_month"),
                          (r"this year|year to date|so far this year|ytd", "this_year"), (r"last year|previous year", "last_year")):
        for m in re.finditer(pattern, q):
            found.append((m.start(), PeriodSpec(kind=kind)))
    for m in re.finditer(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b(?:\s+(\d{4}))?", q):
        if m.group(1) == "may" and not m.group(2):
            continue  # "may" is usually a verb
        year = m.group(2)
        if year or not re.search(r"(?:last|this|past) (?:year|month)", q[max(0, m.start() - 12): m.start()]):
            y = int(year) if year else date.today().year
            month = _MONTHS[m.group(1)]
            if not year and month > date.today().month:
                y -= 1  # "in November" asked in March means last November
            found.append((m.start(), PeriodSpec(kind="month", month=f"{y}-{month:02d}")))
    for m in re.finditer(r"\b(?:in|for|during)\s+(20\d{2})\b", q):
        if not re.search(r"(january|february|march|april|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\s+" + m.group(1), q):
            found.append((m.start(), PeriodSpec(kind="year", year=int(m.group(1)))))
    if re.search(r"\b(ever|all time|in total overall|since i started)\b", q):
        found.append((0, PeriodSpec(kind="all")))
    # Overlapping matches ("last 3 months" also contains "last ... month") — keep the earliest-starting, longest-meaning one.
    found.sort(key=lambda x: x[0])
    deduped: list[tuple[int, PeriodSpec]] = []
    for pos, p in found:
        if deduped and abs(deduped[-1][0] - pos) <= 2:
            continue
        deduped.append((pos, p))
    return deduped


def _category(q: str, categories: dict[str, str]) -> str | None:
    """``categories``: lower-case name → system_key or name. Exact names beat synonyms."""
    text = q.replace("&", "and")
    for name in sorted(categories, key=len, reverse=True):
        if len(name) >= 3 and re.search(rf"\b{re.escape(name.replace('&', 'and'))}\b", text):
            return categories[name]
    for word in sorted(SYNONYMS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(word)}\b", text):
            return SYNONYMS[word]
    return None


def _merchant(q: str, merchants: list[str]) -> str | None:
    for name in sorted(merchants, key=len, reverse=True):
        clean = name.lower().strip()
        if len(clean) >= 3 and re.search(rf"(?<![\w]){re.escape(clean)}(?![\w])", q):
            return name
    return None


def _amounts(q: str) -> tuple[Decimal | None, Decimal | None, str | None]:
    cur_tokens = r"(?:([a-z]{3})\s*)?"
    lo = re.search(r"(?:above|over|more than|greater than|at least|bigger than|>\s*=?)\s*" + cur_tokens + r"([\d,]+(?:\.\d+)?)\s*([a-z]{3})?", q)
    hi = re.search(r"(?:below|under|less than|at most|smaller than|<\s*=?)\s*" + cur_tokens + r"([\d,]+(?:\.\d+)?)\s*([a-z]{3})?", q)
    currency = None
    out = []
    for m in (lo, hi):
        if m:
            out.append(Decimal(m.group(2).replace(",", "")))
            for c in (m.group(1), m.group(3)):
                if c and c.upper() in CURRENCIES:
                    currency = c.upper()
        else:
            out.append(None)
    return out[0], out[1], currency


def parse(question: str, categories: dict[str, str], merchants: list[str]) -> Plan | None:
    q = " " + re.sub(r"\s+", " ", question.lower().strip().rstrip("?.!")) + " "
    periods = _periods(q)
    lo, hi, currency = _amounts(q)
    if currency is None:
        for tok in re.findall(r"\b([a-z]{3})\b", q):
            if tok.upper() in CURRENCIES and tok not in {"all", "top", "for", "and", "the", "how", "did", "per", "car", "atm", "gym", "pet"}:
                currency = tok.upper()
                break
    category, merchant = _category(q, categories), _merchant(q, merchants)
    period = periods[0][1] if periods else None
    base = {"category": category, "merchant": merchant, "currency": currency}

    if re.search(r"subscription|recurring", q) and not re.search(r"show|list", q):
        return Plan(intent="subscriptions", period=period or PeriodSpec(kind="this_year"), **{**base, "category": "subscriptions"})
    if re.search(r"\bcompare|\bvs\.?\b|versus|compared (?:to|with)", q):
        other = periods[1][1] if len(periods) > 1 else None
        return Plan(intent="compare_periods", period=period or PeriodSpec(), compare_to=other, **base)
    if re.search(r"(increase|increased|grew|went up|rose|jumped)\b.*\b(most|biggest|largest)|biggest (increase|jump|change)|change the most", q):
        return Plan(intent="category_change", period=period or PeriodSpec(), **base)
    if re.search(r"\b(show|list|find|display|which)\b.*\b(transactions?|purchases?|payments?|charges?)\b", q) or (lo or hi):
        return Plan(intent="list_transactions", period=period or PeriodSpec(kind="last_n_months", n=12), min_amount=lo, max_amount=hi, limit=20, **base)
    if re.search(r"merchant|store|shop\b|where .*(most|spend|spent)|who .* (most|money)", q):
        by = "count" if re.search(r"often|frequent|visits?|times", q) else "amount"
        return Plan(intent="top_merchants", period=period or PeriodSpec(), by=by, limit=5, **{**base, "merchant": None})
    if re.search(r"(top|biggest|largest|main) categor|which categor|what categor", q):
        return Plan(intent="top_categories", period=period or PeriodSpec(), limit=5, **{**base, "category": None})
    if re.search(r"average|per month|monthly", q):
        return Plan(intent="average_monthly", period=period or PeriodSpec(kind="last_n_months", n=6), **base)
    if re.search(r"how much|spent|spend|spending|total|cost me|paid|pay", q) and (category or merchant or period):
        return Plan(intent="spend_total", period=period or PeriodSpec(), **base)
    return None
