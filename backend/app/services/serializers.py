import uuid

from sqlalchemy.orm import Session

from app.models import Transaction
from app.schemas.statement import TransactionOut
from app.services.categorization_service import merchant_names


def transactions_out(db: Session, user_id: uuid.UUID, txns: list[Transaction]) -> list[TransactionOut]:
    """TransactionOut with the user's display name for each merchant."""
    names = merchant_names(db, user_id, [t.merchant_id for t in txns])
    out = []
    for t in txns:
        item = TransactionOut.model_validate(t)
        item.merchant_name = names.get(t.merchant_id) if t.merchant_id else None
        out.append(item)
    return out


def transaction_out(db: Session, user_id: uuid.UUID, txn: Transaction) -> TransactionOut:
    return transactions_out(db, user_id, [txn])[0]
