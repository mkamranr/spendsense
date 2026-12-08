import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class CurrencyTotal(BaseModel):
    currency: str
    amount: Decimal


class PeriodOut(BaseModel):
    start: date
    end: date  # inclusive, for display


class LargestTransaction(BaseModel):
    id: uuid.UUID
    date: date | None
    description: str
    merchant_name: str | None
    amount: Decimal


class OverviewOut(BaseModel):
    """Summary cards (spec §5.2). Every amount is in ``currency``; currencies are never mixed."""

    currency: str
    currencies: list[str]  # all currencies the user has imported, default first
    period: PeriodOut
    previous_period: PeriodOut
    net_spend: Decimal
    previous_net_spend: Decimal
    change_pct: Decimal | None
    gross_spend: Decimal
    refunds: Decimal
    fees: Decimal
    payments: Decimal
    transaction_count: int
    average_transaction: Decimal | None
    largest_transaction: LargestTransaction | None
    uncategorized_count: int
    active_card_count: int
    pending_review_count: int
    has_data: bool
    # Back-compat with the Phase 2 dashboard shape.
    total_spent: list[CurrencyTotal]
    previous_total_spent: list[CurrencyTotal]


class CategorySpend(BaseModel):
    category_id: uuid.UUID | None
    name: str
    color: str
    parent_name: str | None = None
    amount: Decimal
    previous_amount: Decimal
    change_pct: Decimal | None
    percentage: Decimal
    count: int


class MonthSpend(BaseModel):
    month: str  # YYYY-MM
    amount: Decimal
    gross: Decimal
    refunds: Decimal
    count: int


class MerchantSpend(BaseModel):
    merchant_id: uuid.UUID | None
    name: str
    amount: Decimal
    count: int
    average: Decimal
    first_seen: date | None = None
    last_seen: date | None = None


class MerchantAnalytics(BaseModel):
    top_by_spend: list[MerchantSpend]
    most_frequent: list[MerchantSpend]
    new_merchants: list[MerchantSpend]
    inactive_merchants: list[MerchantSpend]  # active in the 3 months before, none in this period


class DaySpend(BaseModel):
    date: date
    amount: Decimal
    count: int
    unusual: bool


class DailyOut(BaseModel):
    days: list[DaySpend]
    average: Decimal
    median: Decimal
    threshold: Decimal | None  # days above this are flagged as unusually high


class CardSpend(BaseModel):
    card_id: uuid.UUID | None
    name: str
    last_four: str | None
    color: str
    amount: Decimal
    count: int
    percentage: Decimal


class ComparisonRow(BaseModel):
    label: str
    amount: Decimal | None
    difference: Decimal | None
    change_pct: Decimal | None


class ComparisonOut(BaseModel):
    current: Decimal
    rows: list[ComparisonRow]
    highlights: list[str]


class CategoryTrend(BaseModel):
    category_id: uuid.UUID | None
    name: str
    color: str
    series: list[MonthSpend]
    total: Decimal
    share_pct: Decimal
    average: Decimal
    highest_month: str | None
    lowest_month: str | None
    trend: str  # up | down | flat


class WeekdaySpend(BaseModel):
    weekday: int  # 0 = Monday
    label: str
    amount: Decimal
    count: int
    average_per_day: Decimal


class PatternsOut(BaseModel):
    weekday_total: Decimal
    weekend_total: Decimal
    weekday_daily_average: Decimal
    weekend_daily_average: Decimal
    weekend_days: list[int]
    by_weekday: list[WeekdaySpend]
    large_purchases: list[LargestTransaction]
    large_threshold: Decimal | None
    frequent_small: list[MerchantSpend]
    small_threshold: Decimal | None
    biggest_increases: list[CategorySpend]
    biggest_decreases: list[CategorySpend]
