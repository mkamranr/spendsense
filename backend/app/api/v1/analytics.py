import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.analytics.filters import Filters, Period, expand_category, month_start, shift_months
from app.api.dependencies import CurrentUser, DbSession
from app.core.exceptions import AppError
from app.models import TransactionType
from app.schemas.analytics import (
    CardSpend,
    CategorySpend,
    CategoryTrend,
    ComparisonOut,
    DailyOut,
    MerchantAnalytics,
    MonthSpend,
    OverviewOut,
    PatternsOut,
)
from app.services import analytics_service as svc
from app.utils.currency import validate_currency

router = APIRouter(prefix="/analytics", tags=["analytics"])


def analytics_filters(
    user: CurrentUser,
    db: DbSession,
    month: date | None = Query(None, description="Any date in a calendar month (default: this month)"),
    date_from: date | None = None,
    date_to: date | None = Query(None, description="Inclusive"),
    currency: str | None = Query(None, min_length=3, max_length=3, description="Default: your default currency"),
    card_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = Query(None, description="A top-level category includes its subcategories"),
    uncategorized: bool = False,
    merchant_id: uuid.UUID | None = None,
    transaction_type: Annotated[list[TransactionType] | None, Query()] = None,
) -> Filters:
    """Every analytics endpoint accepts the same filters, so every chart responds to them."""
    if date_from or date_to:
        if not (date_from and date_to):
            raise AppError("Give both date_from and date_to.")
        if date_from > date_to:
            raise AppError("date_from is after date_to.")
        if (date_to - date_from).days > 366 * 3:
            raise AppError("Choose a range of at most three years.")
        period = Period(date_from, date_to + timedelta(days=1))
    else:
        start = month_start(month or date.today())
        period = Period(start, shift_months(start, 1))
    try:
        cur = validate_currency(currency) if currency else user.default_currency
    except ValueError as exc:
        raise AppError(str(exc)) from exc
    return Filters(
        user_id=user.id, currency=cur, period=period, card_id=card_id,
        category_ids=expand_category(db, user.id, category_id) if category_id else (),
        uncategorized=uncategorized, merchant_id=merchant_id, types=tuple(transaction_type or ()),
    )


F = Annotated[Filters, Depends(analytics_filters)]


@router.get("/overview", response_model=OverviewOut)
def overview(f: F, user: CurrentUser, db: DbSession) -> OverviewOut:
    return svc.overview(db, user, f)


@router.get("/monthly", response_model=list[MonthSpend])
def monthly(f: F, db: DbSession, months: int = Query(6, ge=1, le=24), until: date | None = None) -> list[MonthSpend]:
    if until:  # Phase 2 parameter: the month to end on
        start = month_start(until)
        f = f.with_period(Period(start, shift_months(start, 1)))
    return svc.monthly(db, f, months)


@router.get("/categories", response_model=list[CategorySpend])
def categories(f: F, db: DbSession, level: Literal["group", "detail"] = "group") -> list[CategorySpend]:
    return svc.categories(db, f, level)


@router.get("/category-trends", response_model=list[CategoryTrend])
def category_trends(f: F, db: DbSession, months: int = Query(6, ge=3, le=24)) -> list[CategoryTrend]:
    return svc.category_trends(db, f, months)


@router.get("/merchants", response_model=MerchantAnalytics)
def merchants(f: F, db: DbSession, limit: int = Query(10, ge=1, le=50)) -> MerchantAnalytics:
    return svc.merchants(db, f, limit)


@router.get("/daily", response_model=DailyOut)
def daily(f: F, db: DbSession) -> DailyOut:
    return svc.daily(db, f)


@router.get("/cards", response_model=list[CardSpend])
def cards(f: F, db: DbSession) -> list[CardSpend]:
    return svc.cards(db, f)


@router.get("/comparison", response_model=ComparisonOut)
def comparison(f: F, db: DbSession) -> ComparisonOut:
    return svc.comparison(db, f)


@router.get("/patterns", response_model=PatternsOut)
def patterns(f: F, user: CurrentUser, db: DbSession) -> PatternsOut:
    return svc.patterns(db, user, f)
