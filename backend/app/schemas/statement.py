import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import ProcessingStatus, ReviewStatus, TransactionType
from app.utils.currency import quantize, validate_currency


class StatementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    credit_card_id: uuid.UUID | None
    original_filename: str
    file_type: str
    file_size: int
    has_file: bool = False
    page_count: int | None
    password_protected: bool = False
    used_ocr: bool
    detected_bank: str | None
    statement_start_date: date | None
    statement_end_date: date | None
    period_source: str | None
    opening_balance: Decimal | None
    closing_balance: Decimal | None
    total_debits: Decimal | None
    total_credits: Decimal | None
    currency: str | None
    currency_source: str | None
    processing_status: ProcessingStatus
    progress: int
    error_message: str | None
    extraction_confidence: Decimal | None
    transaction_count: int
    reconciliation: dict
    warnings: list
    created_at: datetime
    processed_at: datetime | None
    imported_at: datetime | None


class StatementUpdate(BaseModel):
    credit_card_id: uuid.UUID | None = None
    statement_start_date: date | None = None
    statement_end_date: date | None = None
    currency: str | None = None

    _currency = field_validator("currency")(validate_currency)


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    statement_id: uuid.UUID | None
    credit_card_id: uuid.UUID | None
    row_index: int
    transaction_date: date | None
    posting_date: date | None
    original_description: str
    normalized_description: str
    category_id: uuid.UUID | None
    merchant_id: uuid.UUID | None
    merchant_name: str | None = None
    suggested_category_id: uuid.UUID | None
    suggestion_source: str | None
    suggestion_confidence: Decimal | None
    suggestion_reason: str | None
    categorization_confidence: Decimal | None
    transaction_type: TransactionType
    direction: str
    amount: Decimal | None
    currency: str
    original_amount: Decimal | None
    original_currency: str | None
    exchange_rate: Decimal | None
    reference_number: str | None
    categorization_source: str | None
    is_manually_categorized: bool
    review_status: ReviewStatus
    is_excluded: bool
    is_duplicate: bool
    duplicate_of_id: uuid.UUID | None
    extraction_confidence: Decimal | None
    issues: list
    notes: str | None

    @model_validator(mode="after")
    def _money_precision(self) -> "TransactionOut":
        if self.amount is not None:
            self.amount = quantize(self.amount, self.currency)
        if self.original_amount is not None and self.original_currency:
            self.original_amount = quantize(self.original_amount, self.original_currency)
        return self


class StatementPreview(BaseModel):
    statement: StatementOut
    transactions: list[TransactionOut]


class RowUpdate(BaseModel):
    """Edits during review. ``original_description`` is never changed; the edited
    text goes to ``normalized_description``."""

    transaction_date: date | None = None
    posting_date: date | None = None
    description: str | None = Field(default=None, min_length=1, max_length=255)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    direction: str | None = Field(default=None, pattern="^(debit|credit)$")
    transaction_type: TransactionType | None = None
    category_id: uuid.UUID | None = None
    # How far a category change reaches: this row only, future rows from the merchant, or all of them.
    category_scope: Literal["this", "merchant_future", "merchant_all"] = "this"
    is_excluded: bool | None = None
    is_duplicate: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)


class ApproveRequest(BaseModel):
    transaction_ids: list[uuid.UUID] | None = None  # None = every remaining row


class ApproveResult(BaseModel):
    imported: int
    excluded: int
    remaining: int
    statement: StatementOut


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int


class BulkUpdate(BaseModel):
    transaction_ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)
    category_id: uuid.UUID | None = None
    transaction_type: TransactionType | None = None
    is_excluded: bool | None = None
