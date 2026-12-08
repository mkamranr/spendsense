import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.currency import validate_currency

CardNetwork = Literal["Visa", "Mastercard", "Amex", "Diners", "Discover", "UnionPay", "JCB", "Other"]
HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"


class CardBase(BaseModel):
    bank_name: str = Field(min_length=1, max_length=120)
    card_name: str = Field(min_length=1, max_length=120)
    nickname: str | None = Field(default=None, max_length=60)
    # Only the last four digits are ever accepted — never a full PAN, CVV or PIN.
    last_four_digits: str = Field(pattern=r"^[0-9]{4}$")
    card_network: CardNetwork
    currency: str = "AED"
    color: str = Field(default="#5B4FE0", pattern=HEX_COLOR)
    statement_closing_day: int | None = Field(default=None, ge=1, le=31)
    payment_due_day: int | None = Field(default=None, ge=1, le=31)
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=1000)

    _currency = field_validator("currency")(validate_currency)


class CardCreate(CardBase):
    pass


class CardUpdate(BaseModel):
    bank_name: str | None = Field(default=None, min_length=1, max_length=120)
    card_name: str | None = Field(default=None, min_length=1, max_length=120)
    nickname: str | None = Field(default=None, max_length=60)
    last_four_digits: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    card_network: CardNetwork | None = None
    currency: str | None = None
    color: str | None = Field(default=None, pattern=HEX_COLOR)
    statement_closing_day: int | None = Field(default=None, ge=1, le=31)
    payment_due_day: int | None = Field(default=None, ge=1, le=31)
    is_active: bool | None = None
    notes: str | None = Field(default=None, max_length=1000)

    _currency = field_validator("currency")(validate_currency)


class CardOut(CardBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: str = "manual"  # "statement": added automatically from an uploaded statement
    created_at: datetime
    updated_at: datetime
