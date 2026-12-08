"""Raw extracted rows → normalized transaction drafts (pure functions, no DB)."""

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.models.transaction import TransactionType as T
from app.parsers.base import RawTxn
from app.parsers.values import DateFormat, ParsedAmount, choose_date_format, detect_decimal_comma, parse_amount, parse_date
from app.utils.currency import CURRENCIES, quantize

BLOCKING = {"missing_date", "missing_amount"}

_TYPE_RULES: tuple[tuple[T, re.Pattern[str], str | None], ...] = (
    # (type, pattern, required direction or None)
    (T.PAYMENT, re.compile(r"\bPAYMENT\b.*\b(RECEIVED|THANK|THANKYOU|RECVD)\b|\bTHANK\s?YOU\b|\bAUTO\s?PAY|\bCC\s+PAYMENT\b|\bPAYMENT\s*-\s*(ONLINE|MOBILE|IBFT|TRANSFER)|\bCARD PAYMENT\b|\bPAYMENT RECEIVED\b", re.I), "credit"),
    (T.REVERSAL, re.compile(r"\bREVERS(AL|ED)\b|\bCHARGE\s?BACK\b|\bVOID\b", re.I), None),
    (T.REFUND, re.compile(r"\bREFUND|\bRETURN(ED)?\b|\bCREDIT VOUCHER\b|\bMERCHANDISE CREDIT\b", re.I), None),
    # A credit that says how it was paid is a card payment (never spending). Checked after
    # refunds and reversals, so "AMAZON PAYMENTS REFUND" stays a refund.
    (T.PAYMENT, re.compile(r"\bPAYMENTS?\b|\bDIRECT\s+DEBIT\b|\bAUTO[\s-]?DEBIT\b|\bSTANDING\s+(INSTRUCTION|ORDER)\b|"
                           r"\b(BANK|FUNDS?|ONLINE|MOBILE|INTERNET)\s+TRANSFER\b|\bIBFT\b", re.I), "credit"),
    (T.INTEREST, re.compile(r"\bINTEREST\b|\bFINANCE CHARGE|\bPROFIT CHARGE|\bMARK-?UP CHARGE", re.I), None),
    (T.FEE, re.compile(r"\bFEES?\b|\bANNUAL\s+(MEMBERSHIP|CHARGE)|\bLATE PAYMENT\b|\bOVER\s?LIMIT\b|\bSERVICE CHARGE\b|\bVAT ON\b|\bFED ON\b|\bEXCISE\b|\bCROSS[- ]BORDER\b", re.I), None),
    (T.CASH_ADVANCE, re.compile(r"\bCASH\s+(ADVANCE|WITHDRAWAL)\b|\bATM\b", re.I), "debit"),
    (T.ADJUSTMENT, re.compile(r"\bCASH\s?BACK\b|\bREWARDS?\b|\bADJUSTMENT\b|\bWAIVER\b|\bREBATE\b", re.I), None),
)


def classify_type(description: str, direction: str) -> tuple[T, bool]:
    """Returns (type, confident)."""
    for ttype, rx, needs in _TYPE_RULES:
        if rx.search(description) and (needs is None or needs == direction):
            return ttype, True
    if direction == "credit":
        return T.REFUND, False  # unexplained credit: most often a refund, but flag it
    return T.PURCHASE, True


_NOISE = (
    re.compile(r"\b(?:REF|AUTH|TXN|TRN|ID)[\s:#.]*[A-Z0-9]{4,}\b", re.I),
    re.compile(r"\b\d{6,}\b"),  # long terminal / reference numbers
    re.compile(r"\bX{2,}\d{2,4}\b|\*{2,}\d{2,4}\b", re.I),  # masked card numbers
    re.compile(r"^(?:POS|PURCHASE|ECOM|E-COM|ONLINE|CARD)\s+(?:PURCHASE\s+)?", re.I),
)


def normalize_description(text: str) -> str:
    s = (text or "").upper()
    for rx in _NOISE:
        s = rx.sub(" ", s)
    s = re.sub(r"[^\w&'./\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -.")[:255]


@dataclass
class Draft:
    row_index: int
    transaction_date: date | None
    posting_date: date | None
    original_description: str
    normalized_description: str
    transaction_type: T
    direction: str
    amount: Decimal | None
    currency: str
    original_amount: Decimal | None = None
    original_currency: str | None = None
    exchange_rate: Decimal | None = None
    reference_number: str | None = None
    confidence: Decimal = Decimal("1.00")
    issues: list[dict] = field(default_factory=list)
    is_duplicate: bool = False
    duplicate_of_id: uuid.UUID | None = None

    def add_issue(self, code: str, message: str, severity: str = "warning") -> None:
        self.issues.append({"code": code, "message": message, "severity": severity})


@dataclass
class NormalizeResult:
    drafts: list[Draft]
    date_format: DateFormat | None
    warnings: list[str]


def _direction_from_amount(p: ParsedAmount | None, debit_sign: int) -> str:
    if p is None:
        return "debit"
    if p.marker:
        return p.marker
    if p.value == 0:
        return "debit"
    return "debit" if (p.value > 0) == (debit_sign > 0) else "credit"


def build_drafts(
    raws: list[RawTxn],
    *,
    statement_currency: str,
    reference_date: date | None,
    base_confidence: float = 1.0,
) -> NormalizeResult:
    warnings: list[str] = []
    amount_samples = [r.amount or r.debit or r.credit for r in raws]
    decimal_comma = detect_decimal_comma(s for s in amount_samples if s)
    date_fmt = choose_date_format([r.date for r in raws])
    post_fmt = choose_date_format([r.posting_date for r in raws if r.posting_date]) or date_fmt
    if date_fmt is None:
        warnings.append("Transaction dates could not be read. Check the dates below before importing.")
    elif date_fmt.ambiguous:
        order = "day/month" if date_fmt.fmt.startswith("%d") else "month/day"
        warnings.append(f"Dates could be read as day/month or month/day; SpendSense assumed {order}. Check a few dates.")

    parsed = [parse_amount(r.amount, decimal_comma) if r.amount else None for r in raws]

    # Polarity of unmarked amounts. A statement that marks credits (CR or +) prints charges
    # unmarked, and one that marks debits (DR) prints credits unmarked: markers win.
    # Only with no markers at all do we infer it from the payment line or the usual sign.
    unmarked = [(r, p) for r, p in zip(raws, parsed) if p is not None and p.marker is None and p.value != 0]
    markers = {p.marker for p in parsed if p is not None and p.marker}
    payment_signs = [1 if p.value > 0 else -1 for r, p in unmarked if _TYPE_RULES[0][1].search(r.description)]
    if "credit" in markers:
        debit_sign = 1
    elif "debit" in markers:
        debit_sign = -1
    elif payment_signs:
        credit_sign = 1 if sum(payment_signs) > 0 else -1
        debit_sign = -credit_sign
    else:
        negatives = sum(1 for _, p in unmarked if p.value < 0)
        debit_sign = -1 if negatives > len(unmarked) / 2 else 1

    drafts: list[Draft] = []
    for i, (r, p) in enumerate(zip(raws, parsed)):
        if r.debit or r.credit:
            d = parse_amount(r.debit, decimal_comma) if r.debit else None
            c = parse_amount(r.credit, decimal_comma) if r.credit else None
            if d is not None and d.value != 0:
                p, direction = d, "debit"
            elif c is not None and c.value != 0:
                p, direction = c, "credit"
            else:
                p, direction = d or c, "debit"
        else:
            direction = _direction_from_amount(p, debit_sign)

        row_currency = (r.currency or "").strip().upper()
        currency = row_currency if row_currency in CURRENCIES else (p.currency if p and p.currency else statement_currency)

        txn_date, inferred = parse_date(r.date, date_fmt, reference_date)
        post_date, _ = parse_date(r.posting_date, post_fmt, reference_date) if r.posting_date else (None, False)
        ttype, confident = classify_type(r.description, direction)

        draft = Draft(
            row_index=i,
            transaction_date=txn_date,
            posting_date=post_date,
            original_description=r.description or "(no description)",
            normalized_description=normalize_description(r.description),
            transaction_type=ttype,
            direction=direction,
            amount=quantize(abs(p.value), currency) if p is not None else None,
            currency=currency,
            reference_number=(r.reference or None) and r.reference[:64],
            confidence=Decimal(str(round(base_confidence, 2))),
        )

        if r.original_amount:
            o = parse_amount(r.original_amount, decimal_comma)
            ocur = (r.original_currency or (o.currency if o else "") or "").upper()
            if o is not None and ocur in CURRENCIES and ocur != currency:
                draft.original_amount = quantize(abs(o.value), ocur)
                draft.original_currency = ocur
                if draft.amount and draft.original_amount:
                    draft.exchange_rate = (draft.amount / draft.original_amount).quantize(Decimal("0.00000001"))

        if txn_date is None:
            draft.add_issue("missing_date", "Date could not be read.", "error")
        elif inferred:
            draft.add_issue("year_inferred", "The statement doesn't print the year; it was inferred.", "info")
        if draft.amount is None:
            draft.add_issue("missing_amount", "Amount could not be read.", "error")
        elif draft.amount == 0:
            draft.add_issue("zero_amount", "Amount is zero.")
        if not confident:
            draft.add_issue("type_guess", "Credit with no clear reason; marked as a refund. Check the type.", "info")

        penalty = Decimal("0")
        for issue in draft.issues:
            penalty += {"error": Decimal("0.5"), "warning": Decimal("0.2"), "info": Decimal("0.05")}[issue["severity"]]
        draft.confidence = max(Decimal("0.05"), draft.confidence - penalty)
        drafts.append(draft)

    return NormalizeResult(drafts=drafts, date_format=date_fmt, warnings=warnings)
