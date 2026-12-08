"""Spec §17.4 document retention: delete originals while keeping transactions, delete
all financial data, delete the account, and automatic retention of statement files."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, Forbidden
from app.core.logging import log
from app.core.security import verify_password
from app.models import (
    AIInsight,
    CategorizationEvent,
    CategorizationRule,
    CreditCard,
    Merchant,
    Notification,
    ProcessingStatus,
    RecurringPayment,
    RefreshToken,
    Report,
    Statement,
    Transaction,
    User,
    UserMerchantSetting,
)
from app.services import audit, storage

RETENTION_CHOICES = (None, 0, 7, 30, 90, 180, 365)  # days after import; None keeps files
LOCKED_UPLOAD_DAYS = 7  # a protected upload nobody unlocked is deleted after this
REPORT_DAYS = 30  # generated reports and exports are re-creatable; files expire
TOKEN_DAYS = 30  # revoked or expired refresh tokens are kept this long for reuse detection
_MAINTENANCE_LOCK = 0x5E5D_0001  # pg advisory lock: one maintenance run at a time


def confirm_password(user: User, password: str) -> None:
    if not verify_password(user.password_hash, password):
        raise Forbidden("That password isn't right.")


def set_statement_retention(db: Session, user: User, days: int | None) -> int:
    """Saves the setting and applies it to existing statements straight away."""
    if days not in RETENTION_CHOICES:
        raise AppError("Choose one of the offered retention periods.")
    user.statement_retention_days = days
    audit.record(db, user.id, "settings.retention", "user", user.id, days=days)
    db.commit()
    return _expire_statement_files(db, datetime.now(UTC), user_id=user.id)


def after_import(db: Session, st: Statement, user: User) -> None:
    """'Delete right after import': the original goes once every row is decided."""
    if user.statement_retention_days == 0 and st.storage_path and st.processing_status == ProcessingStatus.COMPLETED:
        storage.delete(st.storage_path)
        st.storage_path = None
        audit.record(db, user.id, "statement.file_expired", "statement", st.id, retention_days=0)


def _expire_statement_files(db: Session, now: datetime, user_id: uuid.UUID | None = None) -> int:
    q = (
        select(Statement, User.statement_retention_days)
        .join(User, User.id == Statement.user_id)
        .where(
            User.statement_retention_days.is_not(None),
            Statement.storage_path.is_not(None),
            Statement.processing_status == ProcessingStatus.COMPLETED,
            Statement.imported_at.is_not(None),
        )
    )
    if user_id:
        q = q.where(Statement.user_id == user_id)
    n = 0
    for st, days in db.execute(q).all():
        if st.imported_at <= now - timedelta(days=days):
            storage.delete(st.storage_path)
            st.storage_path = None
            audit.record(db, st.user_id, "statement.file_expired", "statement", st.id, retention_days=days)
            n += 1
    db.commit()
    return n


def delete_financial_data(db: Session, user: User) -> dict[str, int]:
    """Everything derived from statements goes; the account, categories, rules and
    settings stay. Merchants you made rules or settings for are kept."""
    uid = user.id
    counts = {"transactions": db.scalar(select(func.count()).where(Transaction.user_id == uid)) or 0,
              "statements": db.scalar(select(func.count()).where(Statement.user_id == uid)) or 0}
    for model in (CategorizationEvent, Notification, RecurringPayment, AIInsight, Report):
        db.execute(delete(model).where(model.user_id == uid))
    db.execute(delete(Transaction).where(Transaction.user_id == uid))
    db.execute(delete(Statement).where(Statement.user_id == uid))
    db.execute(delete(CreditCard).where(CreditCard.user_id == uid))
    kept = exists().where(CategorizationRule.merchant_id == Merchant.id) | exists().where(UserMerchantSetting.merchant_id == Merchant.id)
    db.execute(delete(Merchant).where(Merchant.user_id == uid, ~kept))  # their aliases cascade
    audit.record(db, uid, "data.delete_all", "user", uid, **counts)
    db.commit()
    storage.delete_user_files(uid)  # statements, reports, exports
    return counts


def delete_account(db: Session, user: User) -> None:
    uid = user.id
    db.delete(user)  # every owned row cascades
    db.commit()
    storage.delete_user_files(uid)
    log.info("account.deleted")


def run_maintenance(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Hourly housekeeping (also `python -m app.maintenance`). Safe to run anywhere:
    a PostgreSQL advisory lock keeps concurrent runs from overlapping."""
    now = now or datetime.now(UTC)
    if not db.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": _MAINTENANCE_LOCK}):
        return {"skipped": 1}
    try:
        out = {"statement_files": _expire_statement_files(db, now)}

        locked = db.scalars(select(Statement).where(
            Statement.processing_status == ProcessingStatus.PASSWORD_REQUIRED,
            Statement.created_at < now - timedelta(days=LOCKED_UPLOAD_DAYS),
        )).all()
        for st in locked:
            storage.delete(st.storage_path)
            audit.record(db, st.user_id, "statement.locked_expired", "statement", st.id)
            db.delete(st)
        out["locked_uploads"] = len(locked)

        reports = db.scalars(select(Report).where(Report.created_at < now - timedelta(days=REPORT_DAYS))).all()
        for r in reports:
            storage.delete(r.storage_path)
            db.delete(r)
        out["reports"] = len(reports)

        old = now - timedelta(days=TOKEN_DAYS)
        out["refresh_tokens"] = db.execute(delete(RefreshToken).where(
            or_(RefreshToken.expires_at < old, RefreshToken.revoked_at < old)
        )).rowcount
        db.commit()
        if any(out.values()):
            log.info("maintenance.done", **out)
        return out
    finally:
        db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _MAINTENANCE_LOCK})
        db.commit()
