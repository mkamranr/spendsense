import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow
from app.models.statement import MONEY


class RecurringPayment(UUIDPk, Timestamps, Base):
    """A repeating charge (spec §11, §15.10). ``status``: detected (found automatically),
    confirmed / dismissed (the user's decision, kept across re-detection), manual (marked by
    the user). ``is_active`` turns false when an expected payment is well overdue."""

    __tablename__ = "recurring_payments"
    __table_args__ = (UniqueConstraint("user_id", "merchant_id", "currency", name="uq_recurring_user_merchant_currency"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id", ondelete="CASCADE"))
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="SET NULL"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    expected_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    amount_varies: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # bills: utilities, telecom…
    frequency: Mapped[str] = mapped_column(String(10), nullable=False)  # weekly | monthly | quarterly | yearly
    interval_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    occurrences: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_payment_date: Mapped[date | None] = mapped_column(Date)
    last_payment_date: Mapped[date | None] = mapped_column(Date)
    next_expected_date: Mapped[date | None] = mapped_column(Date)
    annual_cost: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="detected", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Notification(UUIDPk, Base):
    """In-app notification (spec §12). ``dedupe_key`` stops the same event notifying twice."""

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), default="info", nullable=False)  # info | warning
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    link: Mapped[str | None] = mapped_column(String(300))
    dedupe_key: Mapped[str] = mapped_column(String(160), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class NotificationSettings(UUIDPk, Base):
    __tablename__ = "notification_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_notification_settings_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    kinds: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)  # kind -> bool; missing = on
    monthly_increase_pct: Mapped[int] = mapped_column(SmallInteger, default=10, nullable=False)
    category_increase_pct: Mapped[int] = mapped_column(SmallInteger, default=30, nullable=False)
    category_min_share_pct: Mapped[int] = mapped_column(SmallInteger, default=5, nullable=False)
    large_transaction_multiple: Mapped[int] = mapped_column(SmallInteger, default=4, nullable=False)


class Report(UUIDPk, Base):
    __tablename__ = "reports"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    report_type: Mapped[str] = mapped_column(String(20), nullable=False)
    format: Mapped[str] = mapped_column(String(5), nullable=False)  # pdf | csv | xlsx | zip
    params: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="queued", nullable=False)  # queued | running | ready | failed
    title: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    filename: Mapped[str | None] = mapped_column(String(200))
    storage_path: Mapped[str | None] = mapped_column(String(300))
    size: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
