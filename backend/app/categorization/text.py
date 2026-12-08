"""Turn a raw transaction description into a stable merchant key.

"ADNOC 1234 ABU DHABI AE", "ADNOC SERVICE STATION 45", "POS PURCHASE ADNOC*FUEL"
all reduce to tokens starting with ADNOC; the original description is never changed."""

import re

_PREFIXES = re.compile(
    r"^(?:(?:POS|ECOM|E-COM|ONLINE|CARD|DEBIT|CREDIT|VISA|MASTERCARD|MC|PURCHASE|PUR|PRCH|TXN|SALE|PAYMENT TO)\s+)+",
    re.I,
)
# Payment processors put the real merchant after an asterisk: "PAYPAL *SPOTIFY".
_PROCESSOR = re.compile(r"^(?:PAYPAL|PP|SQ|SUMUP|IZ|SP|TST|CKO|2CO|FS)\s*\*\s*", re.I)
_CODE = re.compile(r"^(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,}$")  # "2K4L91", "P1A2B3"
_NOISE = (
    re.compile(r"\b(?:REF|AUTH|TXN|TRN|RRN|ID|INV|ORDER|ORD)[\s:#.]*[A-Z0-9-]{3,}\b", re.I),
    re.compile(r"\b[X*]{2,}\d{2,4}\b", re.I),  # masked card numbers
    re.compile(r"\b\d{2}[/.-]\d{2}(?:[/.-]\d{2,4})?\b"),  # stray dates
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b"),  # times
)

# Trailing location words that vary between branches of the same merchant.
LOCATIONS = {
    "DUBAI", "ABU", "DHABI", "ABUDHABI", "SHARJAH", "AJMAN", "AL", "AIN", "ALAIN", "RAS", "KHAIMAH", "RAK", "FUJAIRAH",
    "UMM", "QUWAIN", "DXB", "AUH", "SHJ", "DEIRA", "JLT", "JBR", "MARINA", "BARSHA",
    "KARACHI", "LAHORE", "ISLAMABAD", "RAWALPINDI", "FAISALABAD", "MULTAN", "PESHAWAR", "QUETTA", "DHA", "KHI", "LHE", "ISB",
    "RIYADH", "JEDDAH", "DAMMAM", "MAKKAH", "MECCA", "MADINAH", "KHOBAR", "DOHA", "MUSCAT", "MANAMA", "KUWAIT",
    "MUMBAI", "DELHI", "BANGALORE", "BENGALURU", "HYDERABAD", "CHENNAI", "KOLKATA", "PUNE",
    "LONDON", "DUBLIN", "LUXEMBOURG", "AMSTERDAM", "SEATTLE", "SAN", "FRANCISCO", "NEW", "YORK", "SINGAPORE",
    "AE", "ARE", "UAE", "PK", "PAK", "SA", "SAU", "KSA", "IN", "IND", "QA", "QAT", "OM", "OMN", "BH", "BHR", "KW", "KWT",
    "US", "USA", "GB", "GBR", "UK", "IE", "IRL", "LU", "LUX", "NL", "NLD", "SG", "SGP", "CA", "CAN",
    "MALL", "BRANCH", "BR", "STORE", "STATION", "LLC", "L L C", "FZE", "FZCO", "FZ", "LTD", "PVT", "INC", "CO", "THE",
}


def tokens(text: str) -> list[str]:
    s = (text or "").upper()
    s = _PREFIXES.sub("", s)
    s = _PROCESSOR.sub("", s)
    for rx in _NOISE:
        s = rx.sub(" ", s)
    s = s.replace("'", "").replace("’", "")
    s = re.sub(r"[^A-Z0-9&%+]+", " ", s)
    return [t for t in s.split() if t and not _CODE.match(t)]


def strip_tail(toks: list[str]) -> list[str]:
    """Drop trailing locations, store numbers and codes like '1234' or 'B45'."""
    out = list(toks)
    while len(out) > 1 and (out[-1] in LOCATIONS or re.fullmatch(r"[A-Z]?\d+[A-Z]?", out[-1]) or len(out[-1]) == 1):
        out.pop()
    # Store/terminal numbers in the middle: "ENOC 1021 DUBAI" → "ENOC".
    return [t for i, t in enumerate(out) if i == 0 or not re.fullmatch(r"[A-Z]?\d{2,}[A-Z]?", t)]


def merchant_key(description: str) -> str:
    """Stable identity for an unknown merchant: cleaned tokens without locations or numbers."""
    head = strip_tail(tokens(description))[:3]
    while len(head) > 1 and head[-1] in _LOWER:
        head.pop()
    return " ".join(strip_tail(head))


_LOWER = {"OF", "AND", "THE", "FOR", "AT", "IN", "ON", "BY"}
_PARTICLES = {"AL", "EL", "LA", "LE", "DE", "DI", "DA", "BIN"}


def display_name(key: str) -> str:
    words = []
    for i, w in enumerate(key.split()):
        if w == "COM" and words:
            words[-1] += ".com"
        elif w in _LOWER and i > 0:
            words.append(w.lower())
        elif "&" in w or any(c.isdigit() for c in w) or (len(w) <= 3 and w.isalpha() and w not in _LOWER | _PARTICLES):
            words.append(w)
        else:
            words.append(w.capitalize())
    return " ".join(words)[:120] or "Unknown merchant"
