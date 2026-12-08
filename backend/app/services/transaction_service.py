import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFound
from app.analytics.filters import expand_category
from app.models import ReviewStatus, Transaction, TransactionType
from app.schemas.statement import BulkUpdate, RowUpdate
from app.services import audit
from app.services.statement_service import apply_edits


def list_transactions(
    db: Session,
    user_id: uuid.UUID,
    *,
    page: int,
    page_size: int,
    q: str | None = None,
    card_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    merchant_id: uuid.UUID | None = None,
    uncategorized: bool = False,
    transaction_type: TransactionType | None = None,
    currency: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_excluded: bool = False,
) -> tuple[list[Transaction], int]:
    stmt = select(Transaction).where(Transaction.user_id == user_id, Transaction.review_status == ReviewStatus.APPROVED)
    if not include_excluded:
        stmt = stmt.where(Transaction.is_excluded.is_(False))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transaction.normalized_description.ilike(like), Transaction.original_description.ilike(like)))
    if card_id:
        stmt = stmt.where(Transaction.credit_card_id == card_id)
    if uncategorized:
        stmt = stmt.where(Transaction.category_id.is_(None))
    elif category_id:
        stmt = stmt.where(Transaction.category_id.in_(expand_category(db, user_id, category_id)))
    if merchant_id:
        stmt = stmt.where(Transaction.merchant_id == merchant_id)
    if transaction_type:
        stmt = stmt.where(Transaction.transaction_type == transaction_type)
    if currency:
        stmt = stmt.where(Transaction.currency == currency.upper())
    if date_from:
        stmt = stmt.where(Transaction.transaction_date >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.transaction_date <= date_to)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Transaction.transaction_date.desc().nulls_last(), Transaction.row_index)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total


def get_transaction(db: Session, user_id: uuid.UUID, txn_id: uuid.UUID) -> Transaction:
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == txn_id, Transaction.user_id == user_id, Transaction.review_status == ReviewStatus.APPROVED
        )
    )
    if txn is None:
        raise NotFound("Transaction not found.")
    return txn


def update_transaction(db: Session, user_id: uuid.UUID, txn_id: uuid.UUID, data: RowUpdate) -> Transaction:
    txn = get_transaction(db, user_id, txn_id)
    apply_edits(db, user_id, txn, data)
    audit.record(db, user_id, "transaction.update", "transaction", txn.id, fields=sorted(data.model_dump(exclude_unset=True)))
    db.commit()
    return txn


def bulk_update(db: Session, user_id: uuid.UUID, data: BulkUpdate) -> int:
    changes = data.model_dump(exclude_unset=True, exclude={"transaction_ids"})
    txns = list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.id.in_(data.transaction_ids),
                Transaction.review_status == ReviewStatus.APPROVED,
            )
        )
    )
    if len(txns) != len(set(data.transaction_ids)):
        raise NotFound("Some transactions were not found.")
    for t in txns:
        apply_edits(db, user_id, t, dict(changes))
    audit.record(db, user_id, "transaction.bulk_update", "transaction", None, count=len(txns), fields=sorted(changes))
    db.commit()
    return len(txns)


def delete_transaction(db: Session, user_id: uuid.UUID, txn_id: uuid.UUID) -> None:
    txn = get_transaction(db, user_id, txn_id)
    db.delete(txn)
    audit.record(db, user_id, "transaction.delete", "transaction", txn_id)
    db.commit()
