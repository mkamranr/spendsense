"""Filters shared by every analytics query (spec §5.2 "Dashboard Filters")."""

import uuid
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session

from app.models import Category, ReviewStatus, Transaction
from app.models.transaction import OFFSET_TYPES, SPEND_TYPES, TransactionType


def month_start(d: date) -> date:
    return d.replace(day=1)


def shift_months(d: date, months: int) -> date:
    idx = d.year * 12 + d.month - 1 + months
    return date(idx // 12, idx % 12 + 1, 1)


@dataclass(frozen=True)
class Period:
    start: date  # inclusive
    end: date  # exclusive

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    @property
    def is_calendar_month(self) -> bool:
        return self.start.day == 1 and self.end == shift_months(self.start, 1)

    def previous(self) -> "Period":
        """The prior calendar month for a month; otherwise the same-length window just before."""
        if self.is_calendar_month:
            return Period(shift_months(self.start, -1), self.start)
        return Period(self.start - timedelta(days=self.days), self.start)


@dataclass(frozen=True)
class Filters:
    user_id: uuid.UUID
    currency: str
    period: Period
    card_id: uuid.UUID | None = None
    category_ids: tuple[uuid.UUID, ...] = field(default_factory=tuple)  # already expanded to children
    uncategorized: bool = False
    merchant_id: uuid.UUID | None = None
    types: tuple[TransactionType, ...] = field(default_factory=tuple)

    def with_period(self, period: Period) -> "Filters":
        return replace(self, period=period)

    def conditions(self, *, include_period: bool = True) -> list:
        c = [
            Transaction.user_id == self.user_id,
            Transaction.review_status == ReviewStatus.APPROVED,
            Transaction.is_excluded.is_(False),
            Transaction.amount.is_not(None),
            Transaction.currency == self.currency,
        ]
        if include_period:
            c += [Transaction.transaction_date >= self.period.start, Transaction.transaction_date < self.period.end]
        if self.card_id:
            c.append(Transaction.credit_card_id == self.card_id)
        if self.uncategorized:
            c.append(Transaction.category_id.is_(None))
        elif self.category_ids:
            c.append(Transaction.category_id.in_(self.category_ids))
        if self.merchant_id:
            c.append(Transaction.merchant_id == self.merchant_id)
        if self.types:
            c.append(Transaction.transaction_type.in_(self.types))
        return c


def expand_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> tuple[uuid.UUID, ...]:
    """A top-level category includes its subcategories."""
    rows = db.scalars(
        select(Category.id).where(
            Category.user_id == user_id,
            Category.deleted_at.is_(None),
            or_(Category.id == category_id, Category.parent_id == category_id),
        )
    )
    return tuple(rows)


# Net spending contribution of a row: purchases, cash advances, fees and interest add;
# refunds and reversals subtract; card payments and adjustments are ignored (spec §19).
SIGNED = case(
    (and_(Transaction.transaction_type.in_(SPEND_TYPES), Transaction.direction == "debit"), Transaction.amount),
    (and_(Transaction.transaction_type.in_(OFFSET_TYPES), Transaction.direction == "credit"), -Transaction.amount),
    else_=0,
)
IS_SPEND = and_(Transaction.transaction_type.in_(SPEND_TYPES), Transaction.direction == "debit")
IS_OFFSET = and_(Transaction.transaction_type.in_(OFFSET_TYPES), Transaction.direction == "credit")
IS_PAYMENT = and_(Transaction.transaction_type == TransactionType.PAYMENT, Transaction.direction == "credit")
IS_PURCHASE = and_(Transaction.transaction_type == TransactionType.PURCHASE, Transaction.direction == "debit")
IS_FEE = and_(Transaction.transaction_type.in_((TransactionType.FEE, TransactionType.INTEREST)), Transaction.direction == "debit")
