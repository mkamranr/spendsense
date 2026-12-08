import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow

MATCH_TYPES = ("exact", "contains", "starts_with", "ends_with", "regex", "merchant", "country")


class CategorizationRule(UUIDPk, Timestamps, Base):
    """User-defined rule (spec §8.3). Text match types compare against both the original
    description and the merchant name. Amount bounds, when set, must also hold."""

    __tablename__ = "categorization_rules"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    match_type: Mapped[str] = mapped_column(String(12), nullable=False)
    match_value: Mapped[str | None] = mapped_column(String(200))
    merchant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("merchants.id", ondelete="CASCADE"), index=True)
    min_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    max_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="CASCADE"), nullable=False)
    priority: Mapped[int] = mapped_column(SmallInteger, default=100, nullable=False)  # lower runs first
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(12), default="manual", nullable=False)  # manual | correction
    match_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class CategorizationEvent(UUIDPk, Base):
    """Audit trail of every category change on a transaction (spec §8.4)."""

    __tablename__ = "categorization_events"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    transaction_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("transactions.id", ondelete="CASCADE"), index=True)
    from_category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="SET NULL"))
    to_category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    rule_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categorization_rules.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
