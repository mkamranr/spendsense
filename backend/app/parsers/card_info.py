"""Which card a statement belongs to: the last four digits, the network and the product
name printed in its header.

Only the last four digits ever leave this module (spec: never store full card numbers).
Masked numbers ("4512 XXXX XXXX 1234", "************1234") and labelled endings ("Card
ending 1234") are read; an unmasked number is accepted only next to a card-number label
and when it passes the Luhn check, and even then only its last four digits are kept.
"""

import re
from dataclasses import dataclass

MASK = "X*•#"
_MASKED = re.compile(r"(?<![\w*•#])([0-9" + re.escape(MASK) + r"x][0-9" + re.escape(MASK) + r"x \-]{10,26}\d{4})(?![\w*•#])")
_ENDING = re.compile(
    r"\bcard\b[^\n\d]{0,30}?\b(?:ending|ending\s+(?:in|with)|ends\s+(?:in|with)|last\s+(?:4|four)\s+digits)\b\s*[:\-]?\s*(\d{4})\b",
    re.I,
)
_LABELLED_FULL = re.compile(r"\bcard\s*(?:no\.?|number|num|#)\s*[:\-]?\s*((?:\d[ \-]?){13,19})\b", re.I)

NETWORK_WORDS = (
    ("Amex", r"AMERICAN\s+EXPRESS|\bAMEX\b"),
    ("Mastercard", r"MASTER\s?CARD"),
    ("Visa", r"\bVISA\b"),
    ("Diners", r"\bDINERS\b"),
    ("UnionPay", r"UNION\s?PAY"),
    ("JCB", r"\bJCB\b"),
    ("Discover", r"\bDISCOVER\b"),
)
_PRODUCT = re.compile(r"^\s*(?P<name>[A-Za-z0-9&'+.\- ]{2,70}?\b(?:credit\s+card|card))\s*$", re.I)
_NOT_PRODUCT = re.compile(r"\b(number|no\.?|ending|currency|limit|statement|summary|holder|member|account|type|details|payment|transactions?)\b", re.I)


@dataclass(frozen=True)
class CardInfo:
    last_four: str
    network: str | None = None
    product: str | None = None
    other_last_fours: tuple[str, ...] = ()  # supplementary cards printed on the same statement


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def network_from_bin(prefix: str) -> str | None:
    """Card network from the leading digits (issuer identification number)."""
    if not prefix or not prefix[0].isdigit():
        return None
    two = int(prefix[:2]) if len(prefix) >= 2 and prefix[:2].isdigit() else None
    four = int(prefix[:4]) if len(prefix) >= 4 and prefix[:4].isdigit() else None
    if prefix[0] == "4":
        return "Visa"
    if two in (34, 37):
        return "Amex"
    if two is not None and 51 <= two <= 55 or four is not None and 2221 <= four <= 2720:
        return "Mastercard"
    if two in (36, 38) or (four is not None and 3000 <= four <= 3059):
        return "Diners"
    if two == 35:
        return "JCB"
    if two == 62:
        return "UnionPay"
    if prefix.startswith("6011") or two == 65 or (four is not None and 6440 <= four <= 6499):
        return "Discover"
    return None


def _from_masked(text: str) -> list[tuple[str, str | None]]:
    found = []
    for m in _MASKED.finditer(text):
        compact = re.sub(r"[ \-]", "", m.group(1)).upper()
        masks = sum(1 for ch in compact if ch in MASK)
        if not (13 <= len(compact) <= 19) or masks < 4 or not compact[-4:].isdigit():
            continue
        if not re.fullmatch(r"[0-9" + re.escape(MASK) + r"]+", compact):
            continue
        lead = re.match(r"\d+", compact)
        found.append((compact[-4:], network_from_bin(lead.group(0)) if lead and len(lead.group(0)) >= 1 else None))
    return found


def detect_card(text: str, bank: str | None = None) -> CardInfo | None:
    """`text` is the statement's header area (first page, or the rows above a table)."""
    candidates: list[tuple[str, str | None]] = _from_masked(text)
    candidates += [(m.group(1), None) for m in _ENDING.finditer(text)]
    for m in _LABELLED_FULL.finditer(text):
        digits = re.sub(r"\D", "", m.group(1))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            candidates.append((digits[-4:], network_from_bin(digits[:6])))
        digits = ""  # the full number is dropped right here
    if not candidates:
        return None

    order: list[str] = []
    networks: dict[str, str | None] = {}
    for last4, net in candidates:
        if last4 not in order:
            order.append(last4)
        networks[last4] = networks.get(last4) or net
    primary = order[0]
    network = networks.get(primary)
    if network is None:
        upper = text.upper()
        network = next((name for name, rx in NETWORK_WORDS if re.search(rx, upper)), None)
    return CardInfo(primary, network, _product(text, bank), tuple(order[1:]))


def _product(text: str, bank: str | None) -> str | None:
    """The card's product name from a header line such as 'ADCB TouchPoints Platinum Credit Card'."""
    for line in text.splitlines()[:40]:
        m = _PRODUCT.match(line)
        if not m or _NOT_PRODUCT.search(m.group("name")):
            continue
        name = m.group("name")
        if bank:
            from app.parsers.text_lines import BANKS

            for needle in (bank, *BANKS.get(bank, ())):
                name = re.sub(rf"(?i)^\s*{re.escape(needle)}\b\s*", "", name)
        name = re.sub(r"\s+", " ", name).strip(" -")
        if len(name) >= 4 and name.lower() not in ("card", "credit card"):
            return name[:120]
    return None
