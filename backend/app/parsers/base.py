from dataclasses import dataclass, field
from decimal import Decimal


class ExtractionError(Exception):
    """Processing failed for a reason the user can act on; the message is shown to them."""


@dataclass
class Extracted:
    """What a file extractor produces: either tables (CSV/Excel) or page text (PDF/OCR)."""

    tables: list[list[list[str]]] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)
    page_count: int | None = None
    used_ocr: bool = False
    ocr_confidence: float | None = None  # 0..1, mean word confidence


@dataclass
class RawTxn:
    """One transaction as found in the document, still as strings."""

    date: str
    description: str
    posting_date: str = ""
    amount: str = ""
    debit: str = ""
    credit: str = ""
    currency: str = ""
    original_amount: str = ""
    original_currency: str = ""
    reference: str = ""
    source_line: int = 0


@dataclass
class Summary:
    """Statement-level facts printed on the document."""

    bank: str | None = None
    currency: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    opening_balance: Decimal | None = None
    closing_balance: Decimal | None = None
    total_debits: Decimal | None = None
    total_credits: Decimal | None = None
