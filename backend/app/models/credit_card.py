import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, SmallInteger, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk


class CreditCard(UUIDPk, Timestamps, Base):
    __tablename__ = "credit_cards"
    __table_args__ = (
        CheckConstraint("last_four_digits ~ '^[0-9]{4}$'", name="last_four_format"),
        CheckConstraint("statement_closing_day BETWEEN 1 AND 31", name="closing_day_range"),
        CheckConstraint("payment_due_day BETWEEN 1 AND 31", name="due_day_range"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False)
    card_name: Mapped[str] = mapped_column(String(120), nullable=False)
    nickname: Mapped[str | None] = mapped_column(String(60))
    last_four_digits: Mapped[str] = mapped_column(String(4), nullable=False)
    card_network: Mapped[str] = mapped_column(String(20), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    color: Mapped[str] = mapped_column(String(7), default="#5B4FE0", nullable=False)
    statement_closing_day: Mapped[int | None] = mapped_column(SmallInteger)
    payment_due_day: Mapped[int | None] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(12), default="manual", server_default="manual", nullable=False)  # manual | statement
    notes: Mapped[str | None] = mapped_column(Text)
