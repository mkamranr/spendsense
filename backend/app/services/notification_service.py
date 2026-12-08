"""In-app notifications and spending alerts (spec §12). No external service is used."""

import statistics
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.analytics.filters import Filters, Period, month_start, shift_months
from app.core.exceptions import NotFound
from app.models import Notification, NotificationSettings, ReviewStatus, Statement, Transaction, TransactionType, User
from app.utils.currency import quantize

KINDS = {
    "statement_ready": "A statement is ready for review",
    "uncategorized": "Imported transactions need a category",
    "monthly_increase": "Monthly spending is above the previous month",
    "category_increase": "A category rose sharply",
    "large_transaction": "An unusually large transaction",
    "new_recurring": "A new recurring payment was found",
    "card_added": "A new card was added from a statement",
}


def get_settings(db: Session, user_id: uuid.UUID) -> NotificationSettings:
    s = db.scalar(select(NotificationSettings).where(NotificationSettings.user_id == user_id))
    if s is None:
        # Two worker threads can finish statements for the same user at once: insert-if-absent.
        from sqlalchemy.dialects.postgresql import insert

        db.execute(insert(NotificationSettings).values(user_id=user_id, kinds={}).on_conflict_do_nothing(index_elements=["user_id"]))
        db.commit()
        s = db.scalar(select(NotificationSettings).where(NotificationSettings.user_id == user_id))
    return s


def update_settings(db: Session, user_id: uuid.UUID, changes: dict) -> NotificationSettings:
    s = get_settings(db, user_id)
    kinds = changes.pop("kinds", None)
    if kinds:
        s.kinds = {**(s.kinds or {}), **{k: bool(v) for k, v in kinds.items() if k in KINDS}}
    for k, v in changes.items():
        setattr(s, k, v)
    db.commit()
    return s


def notify(db: Session, user_id: uuid.UUID, kind: str, title: str, body: str, dedupe_key: str,
           link: str | None = None, severity: str = "info") -> Notification | None:
    s = get_settings(db, user_id)
    if not s.enabled or not (s.kinds or {}).get(kind, True):
        return None
    if db.scalar(select(Notification.id).where(Notification.user_id == user_id, Notification.dedupe_key == dedupe_key)):
        return None
    n = Notification(user_id=user_id, kind=kind, title=title[:160], body=body[:500], dedupe_key=dedupe_key[:160], link=link, severity=severity)
    db.add(n)
    return n


def money(amount: Decimal, currency: str) -> str:
    return f"{currency} {quantize(amount, currency):,}"


# ------------------------------------------------------------------ triggers

def statement_ready(db: Session, st: Statement) -> None:
    notify(db, st.user_id, "statement_ready", f"{st.original_filename} is ready for review",
           f"{st.transaction_count} transactions were extracted. Check them, then import.", f"ready:{st.id}", f"/statements/{st.id}")
    db.commit()


def after_import(db: Session, user: User, st: Statement) -> None:
    """Runs after a statement is approved: alerts, then recurring detection."""
    from app.services import analytics_service, recurring_service

    s = get_settings(db, user.id)
    txns = list(db.scalars(select(Transaction).where(Transaction.statement_id == st.id, Transaction.review_status == ReviewStatus.APPROVED,
                                                     Transaction.is_excluded.is_(False))))
    uncategorized = sum(1 for t in txns if t.category_id is None and t.transaction_type != TransactionType.PAYMENT)
    if uncategorized:
        notify(db, user.id, "uncategorized", f"{uncategorized} transaction{'s' if uncategorized != 1 else ''} need a category",
               f"From {st.original_filename}. Categorizing them makes your dashboard complete.", f"uncat:{st.id}", "/transactions?uncategorized=true")

    this_month = month_start(datetime.now(UTC).date())
    for currency in {t.currency for t in txns}:
        dates = [t.transaction_date for t in txns if t.currency == currency and t.transaction_date]
        # Judge the latest *complete* month the statement covers; a month still in progress
        # would always look low against a full one.
        complete = [d for d in dates if month_start(d) < this_month]
        if not dates:
            continue
        m = month_start(max(complete)) if complete else None
        if m is None:
            continue
        period = Period(m, shift_months(m, 1))
        f = Filters(user_id=user.id, currency=currency, period=period)
        o = analytics_service.overview(db, user, f)
        label = m.strftime("%B %Y")
        if o.change_pct is not None and o.change_pct >= s.monthly_increase_pct and o.previous_net_spend > 0:
            notify(db, user.id, "monthly_increase", f"{label}: spending up {o.change_pct:.0f}%",
                   f"{money(o.net_spend, currency)} vs {money(o.previous_net_spend, currency)} the month before.",
                   f"monthly:{currency}:{m:%Y-%m}", f"/?month={m:%Y-%m}", "warning")
        total = o.net_spend or Decimal(0)
        for c in analytics_service.categories(db, f):
            if (c.category_id and c.change_pct is not None and c.previous_amount > 0 and c.change_pct >= s.category_increase_pct
                    and total > 0 and c.amount * 100 / total >= s.category_min_share_pct):
                notify(db, user.id, "category_increase", f"{c.name} up {c.change_pct:.0f}% in {label}",
                       f"{money(c.amount, currency)} vs {money(c.previous_amount, currency)} the month before.",
                       f"category:{currency}:{m:%Y-%m}:{c.category_id}", f"/analytics?month={m:%Y-%m}&category_id={c.category_id}", "warning")

        dates_all = dates
        recent = [a for (a,) in db.execute(select(Transaction.amount).where(
            Transaction.user_id == user.id, Transaction.currency == currency, Transaction.review_status == ReviewStatus.APPROVED,
            Transaction.transaction_type == TransactionType.PURCHASE, Transaction.direction == "debit",
            Transaction.transaction_date >= max(dates_all) - timedelta(days=180)))]
        if len(recent) >= 10:
            threshold = Decimal(statistics.median(recent)) * s.large_transaction_multiple
            for t in txns:
                if t.currency == currency and t.transaction_type == TransactionType.PURCHASE and t.amount and t.amount >= threshold:
                    notify(db, user.id, "large_transaction", f"Large purchase: {money(t.amount, currency)}",
                           f"{t.normalized_description or t.original_description} on {t.transaction_date:%d %b %Y}, "
                           f"about {t.amount / (threshold / s.large_transaction_multiple):.0f}× your typical purchase.",
                           f"large:{t.id}", f"/transactions?date_from={t.transaction_date}&date_to={t.transaction_date}", "warning")

    for r in recurring_service.run_detection(db, user.id):
        name = recurring_service.merchant_display(db, user.id, [r]).get(r.merchant_id, "A merchant")
        notify(db, user.id, "new_recurring", f"Recurring payment found: {name}",
               f"About {money(r.expected_amount, r.currency)} {r.frequency} — {money(r.annual_cost, r.currency)} a year. Confirm or dismiss it.",
               f"recurring:{r.merchant_id}:{r.currency}", "/subscriptions")
    db.commit()


# ------------------------------------------------------------------ reading

def list_notifications(db: Session, user_id: uuid.UUID, limit: int = 50) -> tuple[list[Notification], int]:
    items = list(db.scalars(select(Notification).where(Notification.user_id == user_id).order_by(Notification.created_at.desc()).limit(limit)))
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))) or 0
    return items, unread


def mark_read(db: Session, user_id: uuid.UUID, nid: uuid.UUID | None = None) -> None:
    q = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if nid:
        if not db.scalar(select(Notification.id).where(Notification.id == nid, Notification.user_id == user_id)):
            raise NotFound("Notification not found.")
        q = q.where(Notification.id == nid)
    db.execute(q.values(read_at=datetime.now(UTC)))
    db.commit()


def delete(db: Session, user_id: uuid.UUID, nid: uuid.UUID) -> None:
    n = db.scalar(select(Notification).where(Notification.id == nid, Notification.user_id == user_id))
    if n is None:
        raise NotFound("Notification not found.")
    db.delete(n)
    db.commit()

