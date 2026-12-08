import uuid
from datetime import date

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentUser, DbSession
from app.models import TransactionType
from app.schemas.statement import BulkUpdate, RowUpdate, TransactionOut, TransactionPage
from app.services import transaction_service
from app.services.serializers import transaction_out, transactions_out

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=TransactionPage)
def list_transactions(
    user: CurrentUser,
    db: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    q: str | None = Query(None, max_length=100),
    card_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    merchant_id: uuid.UUID | None = None,
    uncategorized: bool = False,
    transaction_type: TransactionType | None = None,
    currency: str | None = Query(None, min_length=3, max_length=3),
    date_from: date | None = None,
    date_to: date | None = None,
    include_excluded: bool = False,
) -> TransactionPage:
    items, total = transaction_service.list_transactions(
        db, user.id, page=page, page_size=page_size, q=q, card_id=card_id, category_id=category_id, merchant_id=merchant_id,
        uncategorized=uncategorized, transaction_type=transaction_type, currency=currency,
        date_from=date_from, date_to=date_to, include_excluded=include_excluded,
    )
    return TransactionPage(items=transactions_out(db, user.id, items), total=total, page=page, page_size=page_size)


@router.get("/{txn_id}", response_model=TransactionOut)
def get_transaction(txn_id: uuid.UUID, user: CurrentUser, db: DbSession) -> TransactionOut:
    return transaction_out(db, user.id, transaction_service.get_transaction(db, user.id, txn_id))


@router.put("/{txn_id}", response_model=TransactionOut)
def update_transaction(txn_id: uuid.UUID, data: RowUpdate, user: CurrentUser, db: DbSession) -> TransactionOut:
    return transaction_out(db, user.id, transaction_service.update_transaction(db, user.id, txn_id, data))


@router.post("/bulk-update")
def bulk_update(data: BulkUpdate, user: CurrentUser, db: DbSession) -> dict[str, int]:
    return {"updated": transaction_service.bulk_update(db, user.id, data)}


@router.delete("/{txn_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transaction(txn_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    transaction_service.delete_transaction(db, user.id, txn_id)
