import hashlib
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, Conflict, NotFound, TooManyRequests, WrongStatementPassword
from app.models import Category, ProcessingStatus, ReviewStatus, Statement, Transaction, TransactionType
from app.core.rate_limit import SlidingWindowLimiter
from app.parsers import protection
from app.parsers.detect import UnsupportedFile, check_unlocked, safe_display_name, sniff
from app.schemas.statement import ApproveResult, RowUpdate, StatementOut, StatementUpdate
from app.core.logging import log
from app.services import audit, card_service, categorization_service, retention_service, storage
from app.services.normalization import BLOCKING, classify_type
from app.utils.currency import quantize, validate_currency

# Wrong statement passwords: generous for typos, but stops scripted guessing.
unlock_limiter = SlidingWindowLimiter(max_attempts=10, window_seconds=600)

PROCESSING = (
    ProcessingStatus.UPLOADED,
    ProcessingStatus.QUEUED,
    ProcessingStatus.EXTRACTING,
    ProcessingStatus.NORMALIZING,
    ProcessingStatus.CATEGORIZING,
)


def upload(
    db: Session,
    user_id: uuid.UUID,
    filename: str,
    data: bytes,
    credit_card_id: uuid.UUID | None,
    period_start: date | None,
    period_end: date | None,
    currency: str | None,
) -> Statement:
    try:
        file_type = sniff(filename, data)
    except UnsupportedFile as exc:
        raise AppError(str(exc)) from exc
    if credit_card_id:
        card_service.get_card(db, user_id, credit_card_id)  # ownership check
    if (period_start is None) != (period_end is None):
        raise AppError("Give both a start and an end date for the statement period, or neither.")
    if period_start and period_end and period_start > period_end:
        raise AppError("The statement period starts after it ends.")
    try:
        currency = validate_currency(currency) if currency else None
    except ValueError as exc:
        raise AppError(str(exc)) from exc

    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Statement).where(Statement.user_id == user_id, Statement.file_hash == digest))
    if existing:
        raise Conflict(
            f"You already uploaded this file as “{existing.original_filename}”.",
            details={"statement_id": str(existing.id)},
        )

    try:
        protected = protection.check(file_type, data)
        stored = protected.data
        if stored is not data:  # opened without asking (owner password / Excel default key)
            file_type = check_unlocked(file_type, stored)
    except (protection.ProtectionError, UnsupportedFile) as exc:
        raise AppError(str(exc)) from exc

    st = Statement(
        id=uuid.uuid4(),
        user_id=user_id,
        credit_card_id=credit_card_id,
        original_filename=safe_display_name(filename),
        file_hash=digest,
        file_type=file_type,
        file_size=len(stored),
        password_protected=protected.needs_password or stored is not data,
        statement_start_date=period_start,
        statement_end_date=period_end,
        period_source="user" if period_end else None,
        currency=currency,
        currency_source="user" if currency else None,
        processing_status=ProcessingStatus.PASSWORD_REQUIRED if protected.needs_password else ProcessingStatus.QUEUED,
        progress=0,
        reconciliation={},
        warnings=[],
    )
    # A file that needs a password is kept as received: it is still encrypted at rest.
    st.storage_path = storage.save(user_id, st.id, file_type, stored)
    db.add(st)
    audit.record(db, user_id, "statement.upload", "statement", st.id, file_type=file_type, size=len(data),
                 password_protected=st.password_protected)
    db.commit()
    return st


def unlock(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID, password: str) -> Statement:
    """Decrypts a password-protected statement and replaces the stored encrypted file
    with the unlocked copy. The password is used once, in memory, and never kept."""
    st = get_statement(db, user_id, statement_id)
    if st.processing_status != ProcessingStatus.PASSWORD_REQUIRED:
        raise Conflict("This statement isn't waiting for a password.")
    key = f"{user_id}:{statement_id}"
    if unlock_limiter.is_blocked(key):
        raise TooManyRequests("Too many wrong passwords. Wait 10 minutes and try again.")
    encrypted = storage.read(st.storage_path)
    try:
        unlocked = protection.unlock(st.file_type, encrypted, password)
        file_type = check_unlocked(st.file_type, unlocked)
    except protection.WrongPassword:
        unlock_limiter.record_failure(key)
        audit.record(db, user_id, "statement.unlock_failed", "statement", st.id)
        db.commit()
        raise WrongStatementPassword("That password didn't open the statement. Check it and try again.") from None
    except (protection.ProtectionError, UnsupportedFile) as exc:
        raise AppError(str(exc)) from None
    finally:
        password = ""  # noqa: F841 - drop our reference as early as possible
    unlock_limiter.reset(key)

    old_path = st.storage_path
    st.file_type, st.file_size = file_type, len(unlocked)
    st.storage_path = storage.save(user_id, st.id, file_type, unlocked)  # overwrites the encrypted copy
    if old_path != st.storage_path:
        storage.delete(old_path)
    st.processing_status, st.progress, st.error_message = ProcessingStatus.QUEUED, 0, None
    audit.record(db, user_id, "statement.unlock", "statement", st.id)
    db.commit()
    return st


def list_statements(db: Session, user_id: uuid.UUID) -> list[Statement]:
    return list(db.scalars(select(Statement).where(Statement.user_id == user_id).order_by(Statement.created_at.desc())))


def get_statement(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID) -> Statement:
    st = db.scalar(select(Statement).where(Statement.id == statement_id, Statement.user_id == user_id))
    if st is None:
        raise NotFound("Statement not found.")
    return st


def statement_rows(db: Session, st: Statement) -> list[Transaction]:
    return list(
        db.scalars(select(Transaction).where(Transaction.statement_id == st.id).order_by(Transaction.row_index))
    )


def update_statement(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID, data: StatementUpdate) -> Statement:
    st = get_statement(db, user_id, statement_id)
    if st.processing_status == ProcessingStatus.COMPLETED:
        raise Conflict("This statement is already imported.")
    changes = data.model_dump(exclude_unset=True)
    if "credit_card_id" in changes:
        if changes["credit_card_id"]:
            card_service.get_card(db, user_id, changes["credit_card_id"])
        st.credit_card_id = changes["credit_card_id"]
        db.execute(update(Transaction).where(Transaction.statement_id == st.id).values(credit_card_id=st.credit_card_id))
    if "statement_start_date" in changes or "statement_end_date" in changes:
        start = changes.get("statement_start_date", st.statement_start_date)
        end = changes.get("statement_end_date", st.statement_end_date)
        if start and end and start > end:
            raise AppError("The statement period starts after it ends.")
        st.statement_start_date, st.statement_end_date, st.period_source = start, end, "user"
    if changes.get("currency"):
        st.currency, st.currency_source = changes["currency"], "user"
    db.commit()
    return st


def require_reprocessable(db: Session, st: Statement) -> None:
    if st.processing_status == ProcessingStatus.PASSWORD_REQUIRED:
        raise Conflict("Enter the statement's password first.")
    if st.processing_status in PROCESSING:
        raise Conflict("This statement is still being processed.")
    approved = db.scalar(
        select(func.count()).where(Transaction.statement_id == st.id, Transaction.review_status == ReviewStatus.APPROVED)
    )
    if approved:
        raise Conflict("Some transactions from this statement are already imported, so it can't be reprocessed.")
    if not st.storage_path:
        raise Conflict("The original file was deleted, so this statement can't be reprocessed.")
    st.processing_status, st.progress, st.error_message = ProcessingStatus.QUEUED, 0, None
    db.commit()


def _pending_row(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID, txn_id: uuid.UUID) -> Transaction:
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == txn_id, Transaction.statement_id == statement_id, Transaction.user_id == user_id
        )
    )
    if txn is None:
        raise NotFound("Transaction not found.")
    return txn


def _check_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> None:
    ok = db.scalar(
        select(Category.id).where(Category.id == category_id, Category.user_id == user_id, Category.deleted_at.is_(None))
    )
    if not ok:
        raise NotFound("Category not found.")


def apply_edits(db: Session, user_id: uuid.UUID, txn: Transaction, data: RowUpdate | dict) -> None:
    """Shared by review rows and imported transactions. Clears issues the edit resolves.
    Category changes go through the categorization service (scope, rules, history) and commit."""
    changes = data.model_dump(exclude_unset=True) if isinstance(data, RowUpdate) else dict(data)
    scope = changes.pop("category_scope", "this")
    resolved: set[str] = set()
    if "category_id" in changes and changes["category_id"]:
        _check_category(db, user_id, changes["category_id"])
    if changes.get("transaction_date"):
        txn.transaction_date = changes["transaction_date"]
        resolved |= {"missing_date", "year_inferred"}
    if "posting_date" in changes:
        txn.posting_date = changes["posting_date"]
    if changes.get("description"):
        txn.normalized_description = changes["description"].strip()[:255]
    if changes.get("amount") is not None:
        txn.amount = quantize(changes["amount"], txn.currency)
        resolved |= {"missing_amount", "zero_amount"} if txn.amount else {"missing_amount"}
    if changes.get("direction"):
        txn.direction = changes["direction"]
        if "transaction_type" not in changes:
            txn.transaction_type, _ = classify_type(txn.original_description, txn.direction)
    if changes.get("transaction_type"):
        txn.transaction_type = TransactionType(changes["transaction_type"])
        resolved.add("type_guess")
    if changes.get("is_excluded") is not None:
        txn.is_excluded = changes["is_excluded"]
    if changes.get("is_duplicate") is not None:
        txn.is_duplicate = changes["is_duplicate"]
        if not txn.is_duplicate:
            txn.duplicate_of_id = None
            resolved |= {"duplicate", "possible_duplicate"}
    if "notes" in changes:
        txn.notes = changes["notes"]
    if resolved:
        txn.issues = [i for i in txn.issues if i["code"] not in resolved]
    if "category_id" in changes:
        categorization_service.set_category(db, user_id, txn, changes["category_id"], scope)
    elif not txn.is_manually_categorized and ({"transaction_type", "direction", "amount"} & changes.keys()):
        # A corrected type or amount can change what the engine would suggest.
        db.flush()
        categorization_service.recategorize(db, user_id, [txn])


def update_row(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID, txn_id: uuid.UUID, data: RowUpdate) -> Transaction:
    st = get_statement(db, user_id, statement_id)
    if st.processing_status != ProcessingStatus.AWAITING_REVIEW:
        raise Conflict("Only statements awaiting review can be edited here. Edit imported rows from Transactions.")
    txn = _pending_row(db, user_id, statement_id, txn_id)
    apply_edits(db, user_id, txn, data)
    db.commit()
    return txn


def approve(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID, ids: list[uuid.UUID] | None) -> ApproveResult:
    st = get_statement(db, user_id, statement_id)
    if st.processing_status != ProcessingStatus.AWAITING_REVIEW:
        raise Conflict("This statement isn't awaiting review.")
    pending = [t for t in statement_rows(db, st) if t.review_status == ReviewStatus.PENDING]
    chosen = pending if ids is None else [t for t in pending if t.id in set(ids)]
    if ids is not None and len(chosen) != len(set(ids)):
        raise NotFound("Some transactions were not found on this statement.")

    blocked = [t for t in chosen if not t.is_excluded and any(i["code"] in BLOCKING for i in t.issues)]
    if blocked:
        raise AppError(
            f"{len(blocked)} row(s) have a missing date or amount. Fix or exclude them before importing.",
            details={"transaction_ids": [str(t.id) for t in blocked]},
        )
    for t in chosen:
        t.review_status = ReviewStatus.APPROVED
    remaining = len(pending) - len(chosen)
    if remaining == 0:
        st.processing_status = ProcessingStatus.COMPLETED
        st.imported_at = datetime.now(UTC)
        from app.models import User

        retention_service.after_import(db, st, db.get(User, user_id))
    imported = sum(1 for t in chosen if not t.is_excluded)
    audit.record(db, user_id, "statement.approve", "statement", st.id, imported=imported, excluded=len(chosen) - imported)
    db.commit()
    try:  # alerts and recurring detection must never block an import
        from app.models import User
        from app.services import notification_service

        notification_service.after_import(db, db.get(User, user_id), st)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("notifications.after_import_failed")
    return ApproveResult(
        imported=imported, excluded=len(chosen) - imported, remaining=remaining, statement=StatementOut.model_validate(st)
    )


def delete_statement(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID) -> None:
    """Deletes the statement, its original file and every transaction extracted from it."""
    st = get_statement(db, user_id, statement_id)
    for t in statement_rows(db, st):
        db.delete(t)
    storage.delete(st.storage_path)
    db.delete(st)
    audit.record(db, user_id, "statement.delete", "statement", statement_id)
    db.commit()


def discard_file(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID) -> Statement:
    """Deletes only the original document; extracted transactions are kept (spec §17.4)."""
    st = get_statement(db, user_id, statement_id)
    if st.processing_status in PROCESSING:
        raise Conflict("Wait for processing to finish first.")
    if st.processing_status == ProcessingStatus.PASSWORD_REQUIRED:
        raise Conflict("This statement hasn't been unlocked yet, so there's nothing to keep. Delete the statement instead.")
    storage.delete(st.storage_path)
    st.storage_path = None
    audit.record(db, user_id, "statement.discard_file", "statement", statement_id)
    db.commit()
    return st


def read_file(db: Session, user_id: uuid.UUID, statement_id: uuid.UUID) -> tuple[Statement, bytes]:
    st = get_statement(db, user_id, statement_id)
    if not st.storage_path:
        raise NotFound("The original file has been deleted.")
    return st, storage.read(st.storage_path)
