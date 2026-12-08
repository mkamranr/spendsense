"""The only things the assistant can do (spec §9.5: "a controlled query service with
predefined analytics functions"; never SQL). Rule parser and LLM both produce a Plan;
the executor runs it with the normal analytics code."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.analytics.filters import Period, month_start, shift_months

Intent = Literal["spend_total", "compare_periods", "top_merchants", "top_categories", "category_change",
                 "list_transactions", "subscriptions", "average_monthly"]
INTENTS: tuple[str, ...] = Intent.__args__  # type: ignore[attr-defined]


class PeriodSpec(BaseModel):
    kind: Literal["this_month", "last_month", "this_year", "last_year", "last_n_months", "last_n_days", "month", "year", "all"] = "this_month"
    n: int | None = Field(default=None, ge=1, le=366)
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    year: int | None = Field(default=None, ge=2000, le=2100)

    @model_validator(mode="after")
    def _complete(self) -> "PeriodSpec":
        if self.kind in ("last_n_months", "last_n_days") and not self.n:
            raise ValueError("n is required")
        if self.kind == "last_n_months" and self.n > 36:
            raise ValueError("at most 36 months")
        if self.kind == "month" and not self.month:
            raise ValueError("month is required")
        if self.kind == "year" and not self.year:
            raise ValueError("year is required")
        return self

    def resolve(self, today: date, first_data: date | None) -> Period:
        this = month_start(today)
        if self.kind == "this_month":
            return Period(this, shift_months(this, 1))
        if self.kind == "last_month":
            return Period(shift_months(this, -1), this)
        if self.kind == "this_year":
            return Period(date(today.year, 1, 1), date(today.year + 1, 1, 1))
        if self.kind == "last_year":
            return Period(date(today.year - 1, 1, 1), date(today.year, 1, 1))
        if self.kind == "last_n_months":
            return Period(shift_months(this, -(self.n - 1)), shift_months(this, 1))
        if self.kind == "last_n_days":
            return Period(today - timedelta(days=self.n - 1), today + timedelta(days=1))
        if self.kind == "month":
            m = date.fromisoformat(self.month + "-01")
            return Period(m, shift_months(m, 1))
        if self.kind == "year":
            return Period(date(self.year, 1, 1), date(self.year + 1, 1, 1))
        return Period(first_data or date(today.year, 1, 1), today + timedelta(days=1))

    def previous(self, today: date) -> "PeriodSpec | None":
        """The period just before this one ("compare X with the month before")."""
        this = month_start(today)
        if self.kind == "this_month":
            return PeriodSpec(kind="last_month")
        if self.kind == "last_month":
            return PeriodSpec(kind="month", month=f"{shift_months(this, -2):%Y-%m}")
        if self.kind == "month":
            return PeriodSpec(kind="month", month=f"{shift_months(date.fromisoformat(self.month + '-01'), -1):%Y-%m}")
        if self.kind == "this_year":
            return PeriodSpec(kind="last_year")
        if self.kind == "last_year":
            return PeriodSpec(kind="year", year=today.year - 2)
        if self.kind == "year":
            return PeriodSpec(kind="year", year=self.year - 1)
        return None

    def label(self, today: date) -> str:
        if self.kind == "this_month":
            return "this month"
        if self.kind == "last_month":
            return "last month"
        if self.kind == "this_year":
            return f"in {today.year}"
        if self.kind == "last_year":
            return f"in {today.year - 1}"
        if self.kind == "last_n_months":
            return f"in the last {self.n} months" if self.n > 1 else "this month"
        if self.kind == "last_n_days":
            return f"in the last {self.n} days"
        if self.kind == "month":
            m = date.fromisoformat(self.month + "-01")
            return f"in {m:%B %Y}"
        if self.kind == "year":
            return f"in {self.year}"
        return "since your first transaction"


class Plan(BaseModel):
    intent: Intent
    period: PeriodSpec = Field(default_factory=PeriodSpec)
    compare_to: PeriodSpec | None = None
    category: str | None = Field(default=None, max_length=80)
    merchant: str | None = Field(default=None, max_length=80)
    min_amount: Decimal | None = Field(default=None, ge=0, le=Decimal("1e12"))
    max_amount: Decimal | None = Field(default=None, ge=0, le=Decimal("1e12"))
    by: Literal["amount", "count"] = "amount"
    limit: int = Field(default=5, ge=1, le=20)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    @field_validator("category", "merchant")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None

