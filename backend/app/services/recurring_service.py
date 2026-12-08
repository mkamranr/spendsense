"""Recurring payment detection (spec §11).

A merchant's purchases count as recurring when the gaps between them are regular (weekly,
monthly, quarterly or yearly, within a tolerance) and the amounts are stable. Variable
amounts are only accepted for bill-type categories (utilities, telecom, rent, insurance…),
so weekly grocery runs are never mistaken for a subscription (§11: "do not assume every
repeated merchant transaction is a subscription"). The user's confirm/dismiss decisions
survive re-detection.
"""

import statistics
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFound
from app.models import Category, Merchant, RecurringPayment, ReviewStatus, Transaction, TransactionType
from app.services import audit
from app.utils.currency import quantize

# name: (typical days, tolerance days, periods per year)
FREQUENCIES = {
    "weekly": (7, 2, Decimal(52)),
    "monthly": (30, 6, Decimal(12)),
    "quarterly": (91, 12, Decimal(4)),
    "yearly": (365, 20, Decimal(1)),
}
BILL_KEYS = {"utilities", "telecom", "rent_housing", "insurance", "car_insurance", "bills", "education", "government"}
SUBSCRIPTION_KEYS = {"subscriptions", "software", "fitness", "telecom", "insurance", "car_insurance"}
MIN_CONFIDENCE = 0.6


@dataclass
class Candidate:
    frequency: str
    interval_days: int
    expected_amount: Decimal
    amount_varies: bool
    occurrences: int
    first: date
    last: date
    next_expected: date
    confidence: Decimal
    is_active: bool


MONTHS_PER = {"monthly": 1, "quarterly": 3, "yearly": 12}


def next_due(last: date, frequency: str) -> date:
    """Billing follows the calendar: same day next month/quarter/year (clamped to month end)."""
    if frequency == "weekly":
        return last + timedelta(days=7)
    idx = last.year * 12 + last.month - 1 + MONTHS_PER[frequency]
    y, m = divmod(idx, 12)
    m += 1
    days_in = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(last.day, days_in))


def detect(points: list[tuple[date, Decimal]], category_key: str | None, today: date) -> Candidate | None:
    """``points`` are one merchant's purchases in one currency."""
    by_day: dict[date, Decimal] = {}
    for d, a in points:
        by_day[d] = by_day.get(d, Decimal(0)) + a  # two charges on one day count as one payment
    days = sorted(by_day)
    if len(days) < 2:
        return None
    gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
    median_gap = statistics.median(gaps)
    freq = next((name for name, (typical, tol, _) in FREQUENCIES.items() if abs(median_gap - typical) <= tol), None)
    if freq is None:
        return None
    typical, tol, per_year = FREQUENCIES[freq]
    min_count = 2 if freq == "yearly" else 3
    if len(days) < min_count:
        return None
    regular = sum(1 for g in gaps if abs(g - median_gap) <= tol) / len(gaps)
    amounts = [by_day[d] for d in days]
    med_amount = Decimal(statistics.median(amounts))
    if med_amount <= 0:
        return None
    # Amount consistency, two ways; either is enough:
    #  - closeness to the median (tolerates a one-off odd charge)
    #  - steadiness between consecutive payments (tolerates one price change: 56 → 59 → 59)
    # Amounts that jump around every time (a grocery run) fail both.
    near = lambda a, b: abs(a - b) <= max(b * Decimal("0.05"), Decimal("1"))  # noqa: E731
    by_median = sum(1 for a in amounts if near(a, med_amount)) / len(amounts)
    by_step = sum(1 for a, b in zip(amounts, amounts[1:], strict=False) if near(b, a)) / (len(amounts) - 1)
    within = max(by_median, by_step)
    spread = Decimal(statistics.pstdev([float(a) for a in amounts])) / med_amount if len(amounts) > 1 else Decimal(0)
    is_bill = category_key in BILL_KEYS
    amount_varies = within < 0.75
    if amount_varies and not (is_bill and spread <= Decimal("0.4")):
        return None  # changing amounts at a non-bill merchant: shopping habit, not a subscription
    if regular < 0.75:
        return None
    if amount_varies:
        expected = Decimal(statistics.mean(amounts[-3:]))  # bills: the recent average
    elif amounts[-1] == amounts[-2]:
        expected = amounts[-1]  # stable at the latest price (handles price rises)
    else:
        expected = med_amount
    interval = round(median_gap)
    next_expected = next_due(days[-1], freq)
    count_score = min(len(days) / (4 if freq == "yearly" else 6), 1)
    amount_score = 1.0 if not amount_varies else 0.6
    category_bonus = 1.0 if category_key in SUBSCRIPTION_KEYS or is_bill else 0.0
    confidence = Decimal(str(round(0.45 * regular + 0.25 * amount_score + 0.2 * count_score + 0.1 * category_bonus, 2)))
    if confidence < Decimal(str(MIN_CONFIDENCE)):
        return None
    return Candidate(
        frequency=freq, interval_days=interval, expected_amount=expected, amount_varies=amount_varies,
        occurrences=len(days), first=days[0], last=days[-1], next_expected=next_expected, confidence=confidence,
        is_active=today <= next_expected + timedelta(days=2 * tol),
    )


def _category_key(cats: dict[uuid.UUID, Category], cid: uuid.UUID | None) -> str | None:
    c = cats.get(cid) if cid else None
    return c.system_key if c else None


def run_detection(db: Session, user_id: uuid.UUID, today: date | None = None) -> list[RecurringPayment]:
    """Re-detect from all imported purchases. Returns rows that are new this run."""
    today = today or date.today()
    rows = db.execute(
        select(Transaction.merchant_id, Transaction.currency, Transaction.transaction_date, Transaction.amount, Transaction.category_id)
        .where(
            Transaction.user_id == user_id, Transaction.review_status == ReviewStatus.APPROVED, Transaction.is_excluded.is_(False),
            Transaction.transaction_type == TransactionType.PURCHASE, Transaction.direction == "debit",
            Transaction.merchant_id.is_not(None), Transaction.transaction_date.is_not(None), Transaction.amount.is_not(None),
        )
        .order_by(Transaction.transaction_date)
    ).all()
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.user_id == user_id))}
    groups: dict[tuple, list] = {}
    category_of: dict[tuple, uuid.UUID | None] = {}
    for mid, cur, d, amt, cid in rows:
        groups.setdefault((mid, cur), []).append((d, amt))
        category_of[(mid, cur)] = cid or category_of.get((mid, cur))
    existing = {(r.merchant_id, r.currency): r for r in db.scalars(select(RecurringPayment).where(RecurringPayment.user_id == user_id))}
    new: list[RecurringPayment] = []
    for key, points in groups.items():
        cid = category_of.get(key)
        cand = detect(points, _category_key(cats, cid), today)
        row = existing.get(key)
        if cand is None:
            if row and row.status == "detected":
                db.delete(row)  # no longer looks recurring; user decisions are kept
            continue
        if row is None:
            row = RecurringPayment(user_id=user_id, merchant_id=key[0], currency=key[1], status="detected")
            db.add(row)
            new.append(row)
        if row.status == "manual" and row.frequency != cand.frequency:
            continue  # the user's chosen frequency wins
        row.category_id = cid
        row.frequency, row.interval_days, row.amount_varies = cand.frequency, cand.interval_days, cand.amount_varies
        row.expected_amount = quantize(cand.expected_amount, key[1])
        row.occurrences, row.first_payment_date, row.last_payment_date = cand.occurrences, cand.first, cand.last
        row.next_expected_date, row.confidence, row.is_active = cand.next_expected, cand.confidence, cand.is_active
        row.annual_cost = quantize(row.expected_amount * FREQUENCIES[cand.frequency][2], key[1])
    db.commit()
    return [r for r in new if r.status == "detected"]


def list_recurring(db: Session, user_id: uuid.UUID, include_dismissed: bool = False) -> list[RecurringPayment]:
    q = select(RecurringPayment).where(RecurringPayment.user_id == user_id)
    if not include_dismissed:
        q = q.where(RecurringPayment.status != "dismissed")
    return list(db.scalars(q.order_by(RecurringPayment.is_active.desc(), RecurringPayment.annual_cost.desc())))


def get(db: Session, user_id: uuid.UUID, rid: uuid.UUID) -> RecurringPayment:
    r = db.scalar(select(RecurringPayment).where(RecurringPayment.id == rid, RecurringPayment.user_id == user_id))
    if r is None:
        raise NotFound("Recurring payment not found.")
    return r


def set_status(db: Session, user_id: uuid.UUID, rid: uuid.UUID, status: str) -> RecurringPayment:
    r = get(db, user_id, rid)
    r.status = status
    audit.record(db, user_id, f"recurring.{status}", "recurring_payment", r.id)
    db.commit()
    return r


def mark_transaction(db: Session, user_id: uuid.UUID, txn_id: uuid.UUID, frequency: str) -> RecurringPayment:
    """The user says "this is a recurring payment" (spec §11: manually mark)."""
    if frequency not in FREQUENCIES:
        raise AppError("Choose weekly, monthly, quarterly or yearly.")
    t = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user_id))
    if t is None:
        raise NotFound("Transaction not found.")
    if t.merchant_id is None or t.amount is None or t.transaction_date is None:
        raise AppError("This transaction has no merchant, date or amount, so it can't be tracked as recurring.")
    r = db.scalar(select(RecurringPayment).where(RecurringPayment.user_id == user_id, RecurringPayment.merchant_id == t.merchant_id,
                                                 RecurringPayment.currency == t.currency))
    typical = FREQUENCIES[frequency][0]
    if r is None:
        r = RecurringPayment(user_id=user_id, merchant_id=t.merchant_id, currency=t.currency, occurrences=1, first_payment_date=t.transaction_date,
                             confidence=Decimal("1.00"))
        db.add(r)
    r.status, r.frequency, r.interval_days, r.category_id = "manual", frequency, typical, t.category_id
    r.expected_amount, r.amount_varies = t.amount, False
    r.last_payment_date = max(filter(None, [r.last_payment_date, t.transaction_date]))
    r.next_expected_date = next_due(r.last_payment_date, frequency)
    r.annual_cost = quantize(t.amount * FREQUENCIES[frequency][2], t.currency)
    r.is_active = True
    audit.record(db, user_id, "recurring.manual", "recurring_payment", r.id)
    db.commit()
    return r


def history(db: Session, user_id: uuid.UUID, r: RecurringPayment) -> list[Transaction]:
    return list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.merchant_id == r.merchant_id, Transaction.currency == r.currency,
        Transaction.review_status == ReviewStatus.APPROVED, Transaction.transaction_type == TransactionType.PURCHASE,
    ).order_by(Transaction.transaction_date.desc()).limit(36)))


def merchant_display(db: Session, user_id: uuid.UUID, rows: list[RecurringPayment]) -> dict[uuid.UUID, str]:
    from app.services.categorization_service import merchant_names

    names = merchant_names(db, user_id, [r.merchant_id for r in rows])
    missing = {r.merchant_id for r in rows} - set(names)
    for m in db.scalars(select(Merchant).where(Merchant.id.in_(missing))):
        names[m.id] = m.normalized_name
    return names
