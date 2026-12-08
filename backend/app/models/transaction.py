import enum
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, Enum, ForeignKey, Index, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk
from app.models.statement import MONEY


class TransactionType(enum.StrEnum):
    PURCHASE = "purchase"
    REFUND = "refund"
    REVERSAL = "reversal"
    PAYMENT = "payment"
    CASH_ADVANCE = "cash_advance"
    FEE = "fee"
    INTEREST = "interest"
    ADJUSTMENT = "adjustment"
    UNKNOWN = "unknown"


# Types that count as spending, and those that offset it. Payments never count (spec §19).
SPEND_TYPES = (TransactionType.PURCHASE, TransactionType.CASH_ADVANCE, TransactionType.FEE, TransactionType.INTEREST)
OFFSET_TYPES = (TransactionType.REFUND, TransactionType.REVERSAL)


class ReviewStatus(enum.StrEnum):
    PENDING = "pending"  # extracted, awaiting the user's review
    APPROVED = "approved"  # imported; counts in analytics


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    return Enum(cls, name=name, values_callable=lambda e: [m.value for m in e])


class Transaction(UUIDPk, Timestamps, Base):
    """``amount`` is always positive, in ``currency`` (the statement/card currency);
    ``direction`` says whether it was charged (debit) or credited to the card."""

    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_user_date", "user_id", "transaction_date"),
        Index("ix_transactions_dup_key", "user_id", "credit_card_id", "transaction_date", "amount"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credit_card_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("credit_cards.id", ondelete="SET NULL"), index=True
    )
    statement_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("statements.id", ondelete="SET NULL"), index=True
    )
    row_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    transaction_date: Mapped[date | None] = mapped_column(Date, index=True)
    posting_date: Mapped[date | None] = mapped_column(Date)
    original_description: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    merchant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("merchants.id", ondelete="SET NULL"), index=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    transaction_type: Mapped[TransactionType] = mapped_column(
        _enum(TransactionType, "transaction_type"), default=TransactionType.PURCHASE, nullable=False, index=True
    )
    direction: Mapped[str] = mapped_column(String(6), nullable=False, default="debit")  # debit | credit
    amount: Mapped[Decimal | None] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    original_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    original_currency: Mapped[str | None] = mapped_column(String(3))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    reference_number: Mapped[str | None] = mapped_column(String(64))

    # What the engine proposed, kept even after the user picks something else (review "Suggested" column).
    suggested_category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="SET NULL"))
    suggestion_source: Mapped[str | None] = mapped_column(String(20))
    suggestion_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    suggestion_reason: Mapped[str | None] = mapped_column(String(200))  # AI suggestions explain themselves
    categorization_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categorization_rules.id", ondelete="SET NULL")
    )
    categorization_source: Mapped[str | None] = mapped_column(String(20))
    categorization_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    is_manually_categorized: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    review_status: Mapped[ReviewStatus] = mapped_column(
        _enum(ReviewStatus, "review_status"), default=ReviewStatus.PENDING, nullable=False, index=True
    )
    is_excluded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("transactions.id", ondelete="SET NULL"))
    extraction_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    issues: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
