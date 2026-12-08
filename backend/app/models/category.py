import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, SmallInteger, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk


class Category(UUIDPk, Timestamps, Base):
    """Every user owns a full copy of the default hierarchy (``is_system``) plus any
    custom categories, so renaming/disabling never leaks between users.
    ``system_key`` is a stable identifier for defaults that survives renames and is
    what the categorization engine targets."""

    __tablename__ = "categories"
    __table_args__ = (
        Index(
            "uq_categories_user_parent_name",
            "user_id",
            text("coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id", ondelete="SET NULL"))
    system_key: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255))
    icon: Mapped[str | None] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(7), default="#8B8D98", nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("categories.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
