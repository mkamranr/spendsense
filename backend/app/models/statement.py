import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk

MONEY = Numeric(18, 4)


class ProcessingStatus(enum.StrEnum):
    PASSWORD_REQUIRED = "password_required"  # protected file waiting for the user's password
    UPLOADED = "uploaded"
    QUEUED = "queued"
    EXTRACTING = "extracting"
    NORMALIZING = "normalizing"
    CATEGORIZING = "categorizing"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"


class Statement(UUIDPk, Timestamps, Base):
    __tablename__ = "statements"
    __table_args__ = (UniqueConstraint("user_id", "file_hash", name="uq_statements_user_file_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credit_card_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("credit_cards.id", ondelete="SET NULL"), index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str | None] = mapped_column(String(512))  # NULL once the original is deleted
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int | None] = mapped_column(SmallInteger)
    # The upload was password- or permission-protected; the stored copy is unlocked
    # (or, while PASSWORD_REQUIRED, still encrypted). The password itself is never stored.
    password_protected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    used_ocr: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    detected_bank: Mapped[str | None] = mapped_column(String(80))

    statement_start_date: Mapped[date | None] = mapped_column(Date)
    statement_end_date: Mapped[date | None] = mapped_column(Date)
    period_source: Mapped[str | None] = mapped_column(String(12))  # extracted | user | inferred
    opening_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    closing_balance: Mapped[Decimal | None] = mapped_column(MONEY)
    total_debits: Mapped[Decimal | None] = mapped_column(MONEY)  # as printed on the statement
    total_credits: Mapped[Decimal | None] = mapped_column(MONEY)
    currency: Mapped[str | None] = mapped_column(String(3))
    currency_source: Mapped[str | None] = mapped_column(String(12))  # user | document | card | default

    processing_status: Mapped[ProcessingStatus] = mapped_column(
        Enum(ProcessingStatus, name="processing_status", values_callable=lambda e: [m.value for m in e]),
        default=ProcessingStatus.UPLOADED,
        nullable=False,
    )
    progress: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(500))
    extraction_confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    transaction_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reconciliation: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def has_file(self) -> bool:
        return self.storage_path is not None
