"""Report content (spec §13). Builders return a format-neutral ``ReportData``; renderers turn
it into PDF, CSV or XLSX, so every format carries the same numbers. One currency per
report — currencies are never combined."""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.filters import Filters, Period, shift_months
from app.models import Category, CreditCard, Transaction, User
from app.services import analytics_service, recurring_service
from app.services.categorization_service import merchant_names

REPORT_TYPES = {
    "monthly": "Monthly expense report",
    "annual": "Annual expense report",
    "category": "Category breakdown",
    "merchant": "Merchant breakdown",
    "card": "Credit card comparison",
    "recurring": "Recurring payments report",
    "transactions": "Transaction details",
}


@dataclass
class Section:
    title: str
    columns: list[str]
    kinds: list[str]  # text | money | int | pct | date
    rows: list[list]
    chart: str | None = None  # "bar": first column labels, first money column values
    note: str | None = None


@dataclass
class ReportData:
    title: str
    subtitle: str
    currency: str
    summary: list[tuple[str, str]] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)


def _label(f: Filters) -> str:
    end = f.period.end - timedelta(days=1)
    if f.period.is_calendar_month:
        return f.period.start.strftime("%B %Y")
    if f.period.start.month == 1 and f.period.start.day == 1 and end.month == 12 and end.day == 31 and end.year == f.period.start.year:
        return str(f.period.start.year)
    return f"{f.period.start:%d %b %Y} – {end:%d %b %Y}"


def _filters_note(db: Session, f: Filters) -> str:
    parts = []
    if f.card_id:
        c = db.get(CreditCard, f.card_id)
        parts.append(f"card {c.nickname or c.card_name} ••{c.last_four_digits}" if c else "one card")
    if f.category_ids:
        c = db.get(Category, f.category_ids[0])
        parts.append(f"category {c.name}" if c else "one category")
    return (" · " + ", ".join(parts)) if parts else ""


def _summary(db: Session, user: User, f: Filters) -> list[tuple[str, str]]:
    o = analytics_service.overview(db, user, f)
    cur = f.currency
    m = lambda v: f"{cur} {v:,}" if v is not None else "—"  # noqa: E731
    out = [
        ("Net spending", m(o.net_spend)),
        ("Purchases & charges", m(o.gross_spend)),
        ("Refunds", m(o.refunds)),
        ("Fees & interest", m(o.fees)),
        ("Card payments (not spending)", m(o.payments)),
        ("Transactions", str(o.transaction_count)),
        ("Average purchase", m(o.average_transaction)),
        ("Previous period", m(o.previous_net_spend)),
        ("Change", f"{o.change_pct:+}%" if o.change_pct is not None else "—"),
    ]
    if o.largest_transaction:
        lt = o.largest_transaction
        out.append(("Largest transaction", f"{m(lt.amount)} · {lt.merchant_name or lt.description} · {lt.date:%d %b %Y}" if lt.date else m(lt.amount)))
    return out


def _categories(db: Session, f: Filters, level: str = "group") -> Section:
    rows = [[(f"{c.parent_name} › " if c.parent_name else "") + c.name, c.amount, c.percentage, c.previous_amount,
             c.change_pct, c.count] for c in analytics_service.categories(db, f, level)]
    return Section("Spending by category", ["Category", "Amount", "Share %", "Previous period", "Change %", "Transactions"],
                   ["text", "money", "pct", "money", "pct", "int"], rows, chart="bar")


def _merchants(db: Session, f: Filters, limit: int) -> Section:
    data = analytics_service.merchants(db, f, limit=limit).top_by_spend
    return Section("Top merchants", ["Merchant", "Amount", "Visits", "Average", "First", "Last"],
                   ["text", "money", "int", "money", "date", "date"],
                   [[m.name, m.amount, m.count, m.average, m.first_seen, m.last_seen] for m in data])


def _cards(db: Session, f: Filters) -> Section:
    data = analytics_service.cards(db, f)
    return Section("Spending by card", ["Card", "Amount", "Share %", "Transactions"], ["text", "money", "pct", "int"],
                   [[c.name + (f" ••{c.last_four}" if c.last_four else ""), c.amount, c.percentage, c.count] for c in data], chart="bar")


def transactions_section(db: Session, f: Filters, limit: int = 50_000) -> Section:
    txns = list(db.scalars(select(Transaction).where(*f.conditions()).order_by(Transaction.transaction_date, Transaction.row_index).limit(limit)))
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.user_id == f.user_id))}
    cards = {c.id: c for c in db.scalars(select(CreditCard).where(CreditCard.user_id == f.user_id))}
    names = merchant_names(db, f.user_id, [t.merchant_id for t in txns])
    rows = []
    for t in txns:
        signed = t.amount if t.direction == "debit" else -t.amount
        c = cats.get(t.category_id) if t.category_id else None
        card = cards.get(t.credit_card_id) if t.credit_card_id else None
        rows.append([t.transaction_date, t.normalized_description or t.original_description, names.get(t.merchant_id, ""),
                     c.name if c else "", t.transaction_type.value.replace("_", " "), card.nickname or card.card_name if card else "", signed])
    return Section("Transactions", ["Date", "Description", "Merchant", "Category", "Type", "Card", "Amount"],
                   ["date", "text", "text", "text", "text", "text", "money"], rows,
                   note="Debits are positive, credits (refunds, payments) negative. Card payments are listed but never counted as spending.")


def build(db: Session, user: User, report_type: str, f: Filters) -> ReportData:
    title = REPORT_TYPES[report_type]
    data = ReportData(title=title, subtitle=f"{_label(f)} · {f.currency}{_filters_note(db, f)}", currency=f.currency)
    if report_type in ("monthly", "annual", "category", "merchant", "card"):
        data.summary = _summary(db, user, f)
    if report_type == "monthly":
        data.sections = [_categories(db, f), _merchants(db, f, 15), _cards(db, f), transactions_section(db, f)]
    elif report_type == "annual":
        months = (f.period.end.year - f.period.start.year) * 12 + f.period.end.month - f.period.start.month
        series = analytics_service.monthly(db, f.with_period(f.period), max(1, months))
        monthly = Section("Month by month", ["Month", "Net spending", "Purchases", "Refunds", "Transactions"],
                          ["text", "money", "money", "money", "int"],
                          [[date.fromisoformat(m.month + "-01").strftime("%b %Y"), m.amount, m.gross, m.refunds, m.count] for m in series], chart="bar")
        trends = analytics_service.category_trends(db, f, max(3, min(24, months)))
        keys = [s.month for s in trends[0].series] if trends else []
        matrix = Section("Categories by month", ["Category", *[date.fromisoformat(k + "-01").strftime("%b") for k in keys], "Total"],
                         ["text", *["money"] * len(keys), "money"],
                         [[t.name, *[s.amount for s in t.series], t.total] for t in trends])
        data.sections = [monthly, _categories(db, f), matrix, _merchants(db, f, 25), _cards(db, f)]
    elif report_type == "category":
        data.sections = [_categories(db, f), _categories(db, f, "detail")]
        data.sections[1].title, data.sections[1].chart = "Subcategories", None
    elif report_type == "merchant":
        m = analytics_service.merchants(db, f, limit=50)
        data.sections = [_merchants(db, f, 100),
                         Section("Most frequent", ["Merchant", "Visits", "Amount", "Average"], ["text", "int", "money", "money"],
                                 [[x.name, x.count, x.amount, x.average] for x in m.most_frequent]),
                         Section("New merchants this period", ["Merchant", "Amount", "First seen"], ["text", "money", "date"],
                                 [[x.name, x.amount, x.first_seen] for x in m.new_merchants])]
    elif report_type == "card":
        sections = [_cards(db, f)]
        for c in db.scalars(select(CreditCard).where(CreditCard.user_id == user.id)):
            cf = Filters(user_id=f.user_id, currency=f.currency, period=f.period, card_id=c.id)
            cat = _categories(db, cf)
            if cat.rows:
                cat.title, cat.chart = f"{c.nickname or c.card_name} ••{c.last_four_digits} by category", None
                sections.append(cat)
        data.sections = sections
    elif report_type == "recurring":
        rows = [r for r in recurring_service.list_recurring(db, user.id) if r.currency == f.currency]
        names = recurring_service.merchant_display(db, user.id, rows)
        active = [r for r in rows if r.is_active]
        data.summary = [("Active recurring payments", str(len(active))),
                        ("Total per year", f"{f.currency} {sum((r.annual_cost for r in active), Decimal(0)):,}"),
                        ("Total per month (average)", f"{f.currency} {sum((r.annual_cost for r in active), Decimal(0)) / 12:,.2f}")]
        data.subtitle = f"As of {date.today():%d %b %Y} · {f.currency}"
        data.sections = [Section("Recurring payments", ["Merchant", "Frequency", "Expected", "Per year", "Last paid", "Next expected", "Status"],
                                 ["text", "text", "money", "money", "date", "date", "text"],
                                 [[names.get(r.merchant_id, "?"), r.frequency, r.expected_amount, r.annual_cost, r.last_payment_date, r.next_expected_date,
                                   ("active" if r.is_active else "possibly cancelled") + ("" if r.status == "detected" else f" · {r.status}")] for r in rows],
                                 chart=None)]
    elif report_type == "transactions":
        data.sections = [transactions_section(db, f)]
        total_debit = sum((r[-1] for r in data.sections[0].rows if r[-1] > 0), Decimal(0))
        data.summary = [("Transactions listed", str(len(data.sections[0].rows))), ("Total debits", f"{f.currency} {total_debit:,}")]
    return data


def period_for(params: dict) -> Period:
    if params.get("date_from") and params.get("date_to"):
        return Period(date.fromisoformat(params["date_from"]), date.fromisoformat(params["date_to"]) + timedelta(days=1))
    if params.get("year"):
        y = int(params["year"])
        return Period(date(y, 1, 1), date(y + 1, 1, 1))
    m = date.fromisoformat((params.get("month") or date.today().strftime("%Y-%m")) + "-01")
    return Period(m, shift_months(m, 1))

