"""Spending analytics (spec §10). All aggregation happens in PostgreSQL over indexed
columns; Python only shapes results. Every query is scoped to one user and one
currency — totals in different currencies are never combined."""

import statistics
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import Integer, and_, cast, extract, func, select
from sqlalchemy.orm import Session

from app.analytics.filters import (
    IS_FEE,
    IS_OFFSET,
    IS_PAYMENT,
    IS_PURCHASE,
    IS_SPEND,
    SIGNED,
    Filters,
    Period,
    month_start,
    shift_months,
)
from app.models import Category, CreditCard, ProcessingStatus, ReviewStatus, Statement, Transaction, User
from app.schemas.analytics import (
    CardSpend,
    CategorySpend,
    CategoryTrend,
    ComparisonOut,
    ComparisonRow,
    CurrencyTotal,
    DailyOut,
    DaySpend,
    LargestTransaction,
    MerchantAnalytics,
    MerchantSpend,
    MonthSpend,
    OverviewOut,
    PatternsOut,
    PeriodOut,
    WeekdaySpend,
)
from app.services.categorization_service import merchant_names
from app.utils.currency import quantize

ZERO = Decimal(0)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
# Gulf states with a Friday–Saturday weekend; elsewhere Saturday–Sunday.
_FRI_SAT_TZ = {"Asia/Riyadh", "Asia/Kuwait", "Asia/Qatar", "Asia/Bahrain", "Asia/Muscat", "Asia/Aden", "Asia/Baghdad"}


def weekend_for(user: User) -> list[int]:
    return [4, 5] if user.timezone in _FRI_SAT_TZ else [5, 6]


def _q(amount: Decimal | None, f: Filters) -> Decimal:
    return quantize(amount or ZERO, f.currency)


def _pct(current: Decimal, previous: Decimal) -> Decimal | None:
    if not previous:
        return None
    return ((current - previous) * 100 / abs(previous)).quantize(Decimal("0.1"))


def _period_out(p: Period) -> PeriodOut:
    return PeriodOut(start=p.start, end=p.end - timedelta(days=1))


def currencies_for(db: Session, user: User) -> list[str]:
    found = db.scalars(
        select(Transaction.currency).where(Transaction.user_id == user.id, Transaction.review_status == ReviewStatus.APPROVED).distinct()
    )
    return sorted(set(found), key=lambda c: (c != user.default_currency, c))


# ------------------------------------------------------------------ overview

def _sums(db: Session, f: Filters) -> dict[str, Decimal | int]:
    row = db.execute(
        select(
            func.coalesce(func.sum(SIGNED), 0),
            func.coalesce(func.sum(Transaction.amount).filter(IS_SPEND), 0),
            func.coalesce(func.sum(Transaction.amount).filter(IS_OFFSET), 0),
            func.coalesce(func.sum(Transaction.amount).filter(IS_FEE), 0),
            func.coalesce(func.sum(Transaction.amount).filter(IS_PAYMENT), 0),
            func.count().filter(IS_SPEND),
            func.coalesce(func.sum(Transaction.amount).filter(IS_PURCHASE), 0),
            func.count().filter(IS_PURCHASE),
            func.count().filter(and_(IS_SPEND, Transaction.category_id.is_(None))),
        ).where(*f.conditions())
    ).one()
    keys = ("net", "gross", "refunds", "fees", "payments", "count", "purchases", "purchase_count", "uncategorized")
    return dict(zip(keys, row, strict=True))


def overview(db: Session, user: User, f: Filters) -> OverviewOut:
    prev = f.period.previous()
    cur, before = _sums(db, f), _sums(db, f.with_period(prev))
    largest_row = db.execute(
        select(Transaction).where(*f.conditions(), IS_SPEND).order_by(Transaction.amount.desc(), Transaction.transaction_date.desc()).limit(1)
    ).scalar_one_or_none()
    largest = None
    if largest_row is not None:
        names = merchant_names(db, user.id, [largest_row.merchant_id])
        largest = LargestTransaction(
            id=largest_row.id, date=largest_row.transaction_date,
            description=largest_row.normalized_description or largest_row.original_description,
            merchant_name=names.get(largest_row.merchant_id), amount=_q(largest_row.amount, f),
        )
    cards_q = select(func.count()).select_from(CreditCard).where(CreditCard.user_id == user.id, CreditCard.is_active.is_(True))
    pending_q = select(func.count()).select_from(Statement).where(
        Statement.user_id == user.id, Statement.processing_status == ProcessingStatus.AWAITING_REVIEW
    )
    net, prev_net = _q(cur["net"], f), _q(before["net"], f)
    has_any = bool(cur["count"] or cur["refunds"] or cur["payments"])
    return OverviewOut(
        currency=f.currency,
        currencies=currencies_for(db, user),
        period=_period_out(f.period),
        previous_period=_period_out(prev),
        net_spend=net,
        previous_net_spend=prev_net,
        change_pct=_pct(net, prev_net) if before["count"] else None,
        gross_spend=_q(cur["gross"], f),
        refunds=_q(cur["refunds"], f),
        fees=_q(cur["fees"], f),
        payments=_q(cur["payments"], f),
        transaction_count=cur["count"],
        average_transaction=_q(Decimal(cur["purchases"]) / cur["purchase_count"], f) if cur["purchase_count"] else None,
        largest_transaction=largest,
        uncategorized_count=cur["uncategorized"],
        active_card_count=db.scalar(cards_q) or 0,
        pending_review_count=db.scalar(pending_q) or 0,
        has_data=has_any,
        total_spent=[CurrencyTotal(currency=f.currency, amount=net)] if has_any else [],
        previous_total_spent=[CurrencyTotal(currency=f.currency, amount=prev_net)] if before["count"] else [],
    )


# ------------------------------------------------------------------ months

def monthly(db: Session, f: Filters, months: int) -> list[MonthSpend]:
    """Months ending with the month that contains the period's last day."""
    last = month_start(f.period.end - timedelta(days=1))
    first = shift_months(last, -(months - 1))
    window = f.with_period(Period(first, shift_months(last, 1)))
    bucket = func.to_char(Transaction.transaction_date, "YYYY-MM")
    rows = {
        k: (net, gross, refunds, n)
        for k, net, gross, refunds, n in db.execute(
            select(
                bucket, func.sum(SIGNED), func.coalesce(func.sum(Transaction.amount).filter(IS_SPEND), 0),
                func.coalesce(func.sum(Transaction.amount).filter(IS_OFFSET), 0), func.count().filter(IS_SPEND),
            ).where(*window.conditions()).group_by(bucket)
        )
    }
    out = []
    for i in range(months):
        key = shift_months(first, i).strftime("%Y-%m")
        net, gross, refunds, n = rows.get(key, (ZERO, ZERO, ZERO, 0))
        out.append(MonthSpend(month=key, amount=_q(net, f), gross=_q(gross, f), refunds=_q(refunds, f), count=n))
    return out


# ------------------------------------------------------------------ categories

def _category_maps(db: Session, user_id: uuid.UUID) -> dict[uuid.UUID, Category]:
    return {c.id: c for c in db.scalars(select(Category).where(Category.user_id == user_id))}


def _by_category(db: Session, f: Filters) -> dict[uuid.UUID | None, tuple[Decimal, int]]:
    rows = db.execute(
        select(Transaction.category_id, func.sum(SIGNED), func.count().filter(IS_SPEND))
        .where(*f.conditions(), IS_SPEND | IS_OFFSET)
        .group_by(Transaction.category_id)
    )
    return {cid: (amt or ZERO, n) for cid, amt, n in rows}


def categories(db: Session, f: Filters, level: str = "group") -> list[CategorySpend]:
    cats = _category_maps(db, f.user_id)

    def key(cid: uuid.UUID | None) -> uuid.UUID | None:
        if level == "detail" or cid is None or cid not in cats:
            return cid
        c = cats[cid]
        return c.parent_id if c.parent_id in cats else c.id

    def roll(data: dict) -> dict[uuid.UUID | None, list]:
        out: dict[uuid.UUID | None, list] = defaultdict(lambda: [ZERO, 0])
        for cid, (amt, n) in data.items():
            out[key(cid)][0] += amt
            out[key(cid)][1] += n
        return out

    cur, prev = roll(_by_category(db, f)), roll(_by_category(db, f.with_period(f.period.previous())))
    total = sum((v[0] for v in cur.values() if v[0] > 0), ZERO) or Decimal(1)
    result = []
    for cid in set(cur) | set(prev):
        amt, n = cur.get(cid, [ZERO, 0])
        p_amt = prev.get(cid, [ZERO, 0])[0]
        if amt == 0 and p_amt == 0:
            continue
        c = cats.get(cid) if cid else None
        parent = cats.get(c.parent_id) if c and c.parent_id else None
        result.append(CategorySpend(
            category_id=cid, name=c.name if c else "Uncategorized", color=c.color if c else "#9a9cab",
            parent_name=parent.name if parent and level == "detail" else None,
            amount=_q(amt, f), previous_amount=_q(p_amt, f), change_pct=_pct(amt, p_amt),
            percentage=(max(amt, ZERO) * 100 / total).quantize(Decimal("0.1")), count=n,
        ))
    return sorted(result, key=lambda r: (r.amount, r.previous_amount), reverse=True)


def category_trends(db: Session, f: Filters, months: int) -> list[CategoryTrend]:
    cats = _category_maps(db, f.user_id)
    last = month_start(f.period.end - timedelta(days=1))
    first = shift_months(last, -(months - 1))
    window = f.with_period(Period(first, shift_months(last, 1)))
    bucket = func.to_char(Transaction.transaction_date, "YYYY-MM")
    rows = db.execute(
        select(Transaction.category_id, bucket, func.sum(SIGNED), func.count().filter(IS_SPEND))
        .where(*window.conditions(), IS_SPEND | IS_OFFSET).group_by(Transaction.category_id, bucket)
    )
    grid: dict[uuid.UUID | None, dict[str, list]] = defaultdict(lambda: defaultdict(lambda: [ZERO, 0]))
    for cid, month, amt, n in rows:
        c = cats.get(cid) if cid else None
        top = (cats.get(c.parent_id) or c) if c else None
        cell = grid[top.id if top else None][month]
        cell[0] += amt or ZERO
        cell[1] += n
    keys = [shift_months(first, i).strftime("%Y-%m") for i in range(months)]
    grand = sum((sum((v[0] for v in m.values()), ZERO) for m in grid.values()), ZERO) or Decimal(1)
    out = []
    for cid, by_month in grid.items():
        series = [MonthSpend(month=k, amount=_q(by_month[k][0], f), gross=ZERO, refunds=ZERO, count=by_month[k][1]) for k in keys]
        values = [s.amount for s in series]
        total = sum(values, ZERO)
        if total == 0:
            continue
        avg = total / months
        # Highest/lowest over every month since the category first appears in the window:
        # a month with nothing spent after that genuinely is the lowest.
        first_active = next(i for i, s in enumerate(series) if s.count or s.amount)
        active = series[first_active:]
        c = cats.get(cid) if cid else None
        out.append(CategoryTrend(
            category_id=cid, name=c.name if c else "Uncategorized", color=c.color if c else "#9a9cab",
            series=series, total=_q(total, f), share_pct=(total * 100 / grand).quantize(Decimal("0.1")),
            average=_q(avg, f),
            highest_month=max(reversed(active), key=lambda s: s.amount).month,  # ties → most recent
            lowest_month=min(reversed(active), key=lambda s: s.amount).month if len(active) > 1 else None,
            trend=_trend(values, avg),
        ))
    return sorted(out, key=lambda t: t.total, reverse=True)


def _trend(values: list[Decimal], avg: Decimal) -> str:
    """Least-squares slope per month, relative to the average month (±10% = a trend)."""
    n = len(values)
    if n < 3 or not avg:
        return "flat"
    xs = range(n)
    mx = (n - 1) / 2
    slope = sum((x - mx) * float(v) for x, v in zip(xs, values, strict=True)) / sum((x - mx) ** 2 for x in xs)
    rel = slope / float(avg)
    return "up" if rel > 0.1 else "down" if rel < -0.1 else "flat"


# ------------------------------------------------------------------ merchants

def _merchant_rows(db: Session, f: Filters, order, limit: int) -> list[MerchantSpend]:  # noqa: ANN001
    amount = func.sum(SIGNED)
    n = func.count().filter(IS_SPEND)
    rows = db.execute(
        select(Transaction.merchant_id, amount, n, func.min(Transaction.transaction_date), func.max(Transaction.transaction_date))
        .where(*f.conditions(), Transaction.merchant_id.is_not(None), IS_SPEND | IS_OFFSET)
        .group_by(Transaction.merchant_id).order_by(*order(amount, n)).limit(limit)
    ).all()
    names = merchant_names(db, f.user_id, [r[0] for r in rows])
    return [
        MerchantSpend(merchant_id=mid, name=names.get(mid, "Unknown"), amount=_q(amt, f), count=cnt,
                      average=_q(amt / cnt, f) if cnt else ZERO, first_seen=lo, last_seen=hi)
        for mid, amt, cnt, lo, hi in rows
    ]


def merchants(db: Session, f: Filters, limit: int = 10) -> MerchantAnalytics:
    top = _merchant_rows(db, f, lambda amt, n: (amt.desc(),), limit)
    frequent = _merchant_rows(db, f, lambda amt, n: (n.desc(), amt.desc()), limit)
    ever_before = select(Transaction.merchant_id).where(
        *f.conditions(include_period=False), Transaction.transaction_date < f.period.start, Transaction.merchant_id.is_not(None)
    )
    in_period = _merchant_rows(db, f, lambda amt, n: (amt.desc(),), 500)
    seen_before = set(db.scalars(ever_before.distinct()))
    new = [m for m in in_period if m.merchant_id not in seen_before][:limit]

    lookback = f.with_period(Period(shift_months(month_start(f.period.start), -3), f.period.start))
    recent_before = _merchant_rows(db, lookback, lambda amt, n: (amt.desc(),), 500)
    active_now = {m.merchant_id for m in in_period}
    inactive = [m for m in recent_before if m.merchant_id not in active_now and m.count >= 2][:limit]
    return MerchantAnalytics(top_by_spend=top, most_frequent=frequent, new_merchants=new, inactive_merchants=inactive)


# ------------------------------------------------------------------ daily, cards

def daily(db: Session, f: Filters) -> DailyOut:
    rows = {
        d: (amt, n)
        for d, amt, n in db.execute(
            select(Transaction.transaction_date, func.sum(SIGNED), func.count().filter(IS_SPEND))
            .where(*f.conditions()).group_by(Transaction.transaction_date)
        )
    }
    days = [f.period.start + timedelta(days=i) for i in range(f.period.days)]
    amounts = [rows.get(d, (ZERO, 0))[0] for d in days]
    spend_days = [a for a in amounts if a > 0]
    mean = sum(amounts, ZERO) / len(days) if days else ZERO
    median = Decimal(statistics.median(spend_days)) if spend_days else ZERO
    threshold = None
    if len(spend_days) >= 5:
        sd = Decimal(statistics.pstdev([float(a) for a in spend_days]))
        # Unusually high = at least twice a typical (median) spending day AND 1.5 standard
        # deviations above the mean, so a single big day doesn't make every other day "normal".
        threshold = max(median * 2, Decimal(statistics.mean(spend_days)) + sd * Decimal("1.5"))
    out = [
        DaySpend(date=d, amount=_q(a, f), count=rows.get(d, (ZERO, 0))[1], unusual=bool(threshold and a > threshold))
        for d, a in zip(days, amounts, strict=True)
    ]
    return DailyOut(days=out, average=_q(mean, f), median=_q(median, f), threshold=_q(threshold, f) if threshold else None)


def cards(db: Session, f: Filters) -> list[CardSpend]:
    rows = db.execute(
        select(Transaction.credit_card_id, func.sum(SIGNED), func.count().filter(IS_SPEND))
        .where(*f.conditions(), IS_SPEND | IS_OFFSET).group_by(Transaction.credit_card_id)
    ).all()
    known = {c.id: c for c in db.scalars(select(CreditCard).where(CreditCard.user_id == f.user_id))}
    total = sum((r[1] for r in rows if r[1] and r[1] > 0), ZERO) or Decimal(1)
    out = []
    for cid, amt, n in rows:
        c = known.get(cid) if cid else None
        out.append(CardSpend(
            card_id=cid, name=(c.nickname or c.card_name) if c else "No card", last_four=c.last_four_digits if c else None,
            color=c.color if c else "#9a9cab", amount=_q(amt, f), count=n,
            percentage=(max(amt or ZERO, ZERO) * 100 / total).quantize(Decimal("0.1")),
        ))
    return sorted(out, key=lambda c: c.amount, reverse=True)


# ------------------------------------------------------------------ comparisons

def _net(db: Session, f: Filters, p: Period) -> Decimal:
    return _q(db.scalar(select(func.coalesce(func.sum(SIGNED), 0)).where(*f.with_period(p).conditions())), f)


def comparison(db: Session, f: Filters) -> ComparisonOut:
    """Spec §10.2. Averages only count months since the first imported transaction."""
    current = _net(db, f, f.period)
    first_txn = db.scalar(select(func.min(Transaction.transaction_date)).where(*f.conditions(include_period=False)))
    rows = []

    def row(label: str, amount: Decimal | None) -> None:
        rows.append(ComparisonRow(label=label, amount=amount,
                                  difference=_q(current - amount, f) if amount is not None else None,
                                  change_pct=_pct(current, amount) if amount else None))

    prev = f.period.previous()
    row("Previous month" if f.period.is_calendar_month else "Previous period",
        _net(db, f, prev) if first_txn and first_txn < f.period.start else None)
    if f.period.is_calendar_month:
        ly = Period(shift_months(f.period.start, -12), shift_months(f.period.start, -11))
        row("Same month last year", _net(db, f, ly) if first_txn and first_txn < ly.end else None)
        for n in (3, 6, 12):
            start = shift_months(f.period.start, -n)
            months = [Period(shift_months(start, i), shift_months(start, i + 1)) for i in range(n)]
            usable = [p for p in months if first_txn and p.end > month_start(first_txn)]
            avg = sum((_net(db, f, p) for p in usable), ZERO) / len(usable) if usable else None
            row(f"Average of previous {n} months", _q(avg, f) if avg is not None else None)
    return ComparisonOut(current=current, rows=rows, highlights=highlights(db, f))


def highlights(db: Session, f: Filters) -> list[str]:
    """Plain, descriptive sentences — observations, not financial advice (spec §10.5, §24.2)."""
    cats = [c for c in categories(db, f) if c.amount > 0]
    total = sum((c.amount for c in cats), ZERO)
    out: list[str] = []
    if not total:
        return out
    top = cats[:3]
    share = sum((c.amount for c in top), ZERO) * 100 / total
    if len(top) >= 2:
        names = ", ".join(c.name for c in top[:-1]) + f" and {top[-1].name}"
        out.append(f"{share:.0f}% of your spending went to {names}.")
    movers = [c for c in cats if c.change_pct is not None and c.previous_amount >= total * Decimal("0.03")]
    if movers:
        up = max(movers, key=lambda c: c.change_pct or 0)
        if up.change_pct and up.change_pct >= 15:
            out.append(f"{up.name} spending rose {up.change_pct:.0f}% compared with the previous period.")
        down = min(movers, key=lambda c: c.change_pct or 0)
        if down.change_pct and down.change_pct <= -15:
            out.append(f"{down.name} spending fell {abs(down.change_pct):.0f}%.")
    m = merchants(db, f, limit=3).top_by_spend
    if len(m) >= 3:
        m_share = sum((x.amount for x in m), ZERO) * 100 / total
        out.append(f"Your three largest merchants ({', '.join(x.name for x in m)}) account for {m_share:.0f}% of spending.")
    return out


# ------------------------------------------------------------------ patterns

def patterns(db: Session, user: User, f: Filters) -> PatternsOut:
    weekend = weekend_for(user)
    dow = cast(extract("isodow", Transaction.transaction_date), Integer) - 1  # 0 = Monday
    rows = {d: (amt or ZERO, n) for d, amt, n in db.execute(
        select(dow, func.sum(SIGNED), func.count().filter(IS_SPEND)).where(*f.conditions()).group_by(dow))}
    day_counts = [0] * 7
    for i in range(f.period.days):
        day_counts[(f.period.start + timedelta(days=i)).weekday()] += 1
    by_weekday = [
        WeekdaySpend(weekday=d, label=WEEKDAYS[d], amount=_q(rows.get(d, (ZERO, 0))[0], f), count=rows.get(d, (ZERO, 0))[1],
                     average_per_day=_q(rows.get(d, (ZERO, 0))[0] / day_counts[d], f) if day_counts[d] else ZERO)
        for d in range(7)
    ]
    wk_total = sum((w.amount for w in by_weekday if w.weekday not in weekend), ZERO)
    we_total = sum((w.amount for w in by_weekday if w.weekday in weekend), ZERO)
    wk_days = sum(day_counts[d] for d in range(7) if d not in weekend)
    we_days = sum(day_counts[d] for d in weekend)

    amounts = [a for (a,) in db.execute(select(Transaction.amount).where(*f.conditions(), IS_PURCHASE))]
    large_threshold = small_threshold = None
    large: list[LargestTransaction] = []
    small: list[MerchantSpend] = []
    if len(amounts) >= 5:
        med = Decimal(statistics.median(amounts))
        large_threshold = _q(max(med * 3, Decimal(statistics.quantiles(amounts, n=10)[-1])), f)
        small_threshold = _q(med / 2, f)
        big = list(db.scalars(select(Transaction).where(*f.conditions(), IS_PURCHASE, Transaction.amount >= large_threshold)
                              .order_by(Transaction.amount.desc()).limit(5)))
        names = merchant_names(db, f.user_id, [t.merchant_id for t in big])
        large = [LargestTransaction(id=t.id, date=t.transaction_date, description=t.normalized_description or t.original_description,
                                    merchant_name=names.get(t.merchant_id), amount=_q(t.amount, f)) for t in big]
        rows_small = db.execute(
            select(Transaction.merchant_id, func.sum(Transaction.amount), func.count())
            .where(*f.conditions(), IS_PURCHASE, Transaction.amount <= small_threshold, Transaction.merchant_id.is_not(None))
            .group_by(Transaction.merchant_id).having(func.count() >= 3).order_by(func.count().desc()).limit(5)
        ).all()
        snames = merchant_names(db, f.user_id, [r[0] for r in rows_small])
        small = [MerchantSpend(merchant_id=m, name=snames.get(m, "Unknown"), amount=_q(a, f), count=n, average=_q(a / n, f))
                 for m, a, n in rows_small]

    cats = categories(db, f)
    movers = [c for c in cats if c.previous_amount > 0 and c.change_pct is not None]
    return PatternsOut(
        weekday_total=wk_total, weekend_total=we_total,
        weekday_daily_average=_q(wk_total / wk_days, f) if wk_days else ZERO,
        weekend_daily_average=_q(we_total / we_days, f) if we_days else ZERO,
        weekend_days=weekend, by_weekday=by_weekday,
        large_purchases=large, large_threshold=large_threshold,
        frequent_small=small, small_threshold=small_threshold,
        biggest_increases=sorted([c for c in movers if (c.change_pct or 0) > 0], key=lambda c: c.amount - c.previous_amount, reverse=True)[:3],
        biggest_decreases=sorted([c for c in movers if (c.change_pct or 0) < 0], key=lambda c: c.amount - c.previous_amount)[:3],
    )


# ------------------------------------------------------------------ one merchant (advanced merchant analytics)

def merchant_detail(db: Session, user: User, f: Filters, merchant_id: uuid.UUID) -> dict:
    from app.models import Merchant, RecurringPayment
    from app.services.categorization_service import merchant_names

    m = db.get(Merchant, merchant_id)
    if m is None or (m.user_id not in (None, user.id)):
        return {}
    mf = Filters(user_id=f.user_id, currency=f.currency, period=f.period, card_id=f.card_id, merchant_id=merchant_id)
    o = overview(db, user, mf)
    all_time = mf.conditions(include_period=False)
    dates = [d for (d,) in db.execute(select(Transaction.transaction_date).where(*all_time, IS_SPEND).order_by(Transaction.transaction_date))]
    gaps = [(b - a).days for a, b in zip(dates, dates[1:], strict=False) if b != a]
    total_all = db.scalar(select(func.coalesce(func.sum(SIGNED), 0)).where(*all_time)) or ZERO
    main_cat = db.scalar(select(Transaction.category_id).where(*all_time, Transaction.category_id.is_not(None))
                         .group_by(Transaction.category_id).order_by(func.count().desc()).limit(1))
    share = None
    cat_name = None
    if main_cat:
        c = db.get(Category, main_cat)
        top = c if not c.parent_id else db.get(Category, c.parent_id)
        cat_name = c.name
        cat_total = next((x.amount for x in categories(db, f) if x.category_id == top.id), None)
        if cat_total:
            share = (o.net_spend * 100 / cat_total).quantize(Decimal("0.1")) if cat_total > 0 else None
    rec = db.scalar(select(RecurringPayment).where(RecurringPayment.user_id == user.id, RecurringPayment.merchant_id == merchant_id,
                                                   RecurringPayment.currency == f.currency, RecurringPayment.status != "dismissed"))
    return {
        "merchant_id": merchant_id,
        "name": merchant_names(db, user.id, [merchant_id]).get(merchant_id, m.normalized_name),
        "currency": f.currency,
        "category": cat_name,
        "period": {"net_spend": o.net_spend, "visits": o.transaction_count, "average": o.average_transaction,
                   "change_pct": o.change_pct, "share_of_category_pct": share},
        "all_time": {"net_spend": _q(total_all, f), "visits": len(dates), "first_seen": dates[0] if dates else None,
                     "last_seen": dates[-1] if dates else None,
                     "average_days_between_visits": round(statistics.mean(gaps), 1) if gaps else None},
        "monthly": monthly(db, mf, 12),
        "cards": cards(db, mf),
        "recurring": None if rec is None else {"frequency": rec.frequency, "expected_amount": rec.expected_amount,
                                               "annual_cost": rec.annual_cost, "status": rec.status, "is_active": rec.is_active},
    }
