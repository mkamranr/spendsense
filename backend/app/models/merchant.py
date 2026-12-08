import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPk, utcnow


class Merchant(UUIDPk, Base):
    """Built-in merchants have ``user_id`` NULL and a ``builtin_key``; merchants discovered
    in a user's statements belong to that user. Built-in defaults reference a category
    ``system_key`` because every user has their own copy of the category tree."""

    __tablename__ = "merchants"

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    builtin_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    normalized_name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_category_key: Mapped[str | None] = mapped_column(String(64))
    merchant_type: Mapped[str | None] = mapped_column(String(40))
    website: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(2))
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("merchants.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MerchantAlias(UUIDPk, Base):
    """``alias`` is cleaned, upper-case token text. ``matching_method``: ``prefix`` (the
    description starts with these tokens), ``contains`` (anywhere) or ``exact``."""

    __tablename__ = "merchant_aliases"
    __table_args__ = (
        Index(
            "uq_merchant_aliases_scope_alias",
            "alias",
            "user_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )

    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(120), nullable=False)
    matching_method: Mapped[str] = mapped_column(String(10), nullable=False, default="prefix")


class UserMerchantSetting(UUIDPk, Base):
    """A user's own name for any merchant (including built-in ones)."""

    __tablename__ = "user_merchant_settings"
    __table_args__ = (UniqueConstraint("user_id", "merchant_id", name="uq_user_merchant_settings_user_merchant"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    merchant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("merchants.id", ondelete="CASCADE"))
    display_name: Mapped[str | None] = mapped_column(String(120))
