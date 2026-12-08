import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MatchType = Literal["exact", "contains", "starts_with", "ends_with", "regex", "merchant", "country"]


class RuleIn(BaseModel):
    rule_name: str | None = Field(default=None, max_length=120)
    match_type: MatchType
    match_value: str | None = Field(default=None, max_length=200)
    merchant_id: uuid.UUID | None = None
    min_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    max_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    category_id: uuid.UUID
    priority: int = Field(default=100, ge=1, le=999)
    is_active: bool = True


class RuleUpdate(BaseModel):
    rule_name: str | None = Field(default=None, max_length=120)
    match_type: MatchType | None = None
    match_value: str | None = Field(default=None, max_length=200)
    merchant_id: uuid.UUID | None = None
    min_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    max_amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    category_id: uuid.UUID | None = None
    priority: int | None = Field(default=None, ge=1, le=999)
    is_active: bool | None = None


class RuleTest(BaseModel):
    match_type: MatchType
    match_value: str | None = Field(default=None, max_length=200)
    merchant_id: uuid.UUID | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_name: str
    match_type: str
    match_value: str | None
    merchant_id: uuid.UUID | None
    min_amount: Decimal | None
    max_amount: Decimal | None
    category_id: uuid.UUID
    priority: int
    is_active: bool
    source: str
    match_count: int
    created_at: datetime
    description: str = ""


class RuleTestResult(BaseModel):
    count: int
    samples: list[dict]


class MerchantOut(BaseModel):
    id: uuid.UUID
    name: str
    builtin_name: str | None
    is_builtin: bool
    country: str | None
    website: str | None
    default_category_id: uuid.UUID | None
    rule_category_id: uuid.UUID | None
    rule_id: uuid.UUID | None
    transaction_count: int
    last_seen: date | None
    aliases: list[str]


class MerchantUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)


class MerchantCategory(BaseModel):
    category_id: uuid.UUID | None
    apply_to_existing: bool = True


class MerchantMerge(BaseModel):
    target_id: uuid.UUID


class AliasIn(BaseModel):
    merchant_id: uuid.UUID
    alias: str = Field(min_length=2, max_length=120)
    matching_method: Literal["prefix", "contains", "exact"] = "prefix"


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_category_id: uuid.UUID | None
    to_category_id: uuid.UUID | None
    source: str
    confidence: Decimal | None
    rule_id: uuid.UUID | None
    created_at: datetime
