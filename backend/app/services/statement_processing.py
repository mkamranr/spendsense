"""The statement pipeline (spec §7.3): extract → normalize → categorize → validate
→ duplicate check → awaiting review. Runs in the worker (or inline in dev/tests)."""

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, scope_to_system, scope_to_user
from app.core.logging import log
from app.models import CreditCard, ProcessingStatus, ReviewStatus, Statement, Transaction, User
from app.parsers.base import ExtractionError, RawTxn, Summary
from app.parsers.card_info import detect_card
from app.parsers.extractors import extract
from app.parsers.tabular import rows_to_raw
from app.parsers.text_lines import detect_bank, detect_currency, extract_summary, parse_lines
from app.parsers.values import detect_decimal_comma, parse_any_date
from app.services import card_service, categorization_service, notification_service, storage
from app.services.normalization import Draft, build_drafts
from app.utils.currency import CURRENCIES, minor_units


def _set(db: Session, st: Statement, status: ProcessingStatus, progress: int) -> None:
    st.processing_status = status
    st.progress = progress
    db.commit()


def run(statement_id: uuid.UUID) -> None:
    """Entry point for the worker. Never raises: failures are recorded on the statement."""
    with SessionLocal() as db:
        scope_to_system(db)  # only to find whose statement this is
        st = db.get(Statement, statement_id)
        if st is None or st.processing_status in (ProcessingStatus.COMPLETED, ProcessingStatus.PASSWORD_REQUIRED):
            return
        scope_to_user(db, st.user_id)  # the rest runs under row-level security as that user
        try:
            _process(db, st)
        except ExtractionError as exc:
            db.rollback()
            _fail(db, statement_id, str(exc))
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("statement.processing_failed", statement_id=str(statement_id))
            _fail(db, statement_id, "Something went wrong while reading this statement. Try again, or upload a CSV/Excel export.")


def _fail(db: Session, statement_id: uuid.UUID, message: str) -> None:
    st = db.get(Statement, statement_id)
    if st:
        st.processing_status = ProcessingStatus.FAILED
        st.error_message = message[:500]
        st.progress = 100
        st.processed_at = datetime.now(UTC)
        db.commit()


def _resolve_card(db: Session, user: User, st: Statement, header: str, bank: str | None) -> list[str]:
    """Links the statement to the card printed on it, adding the card if it's new.
    A card chosen at upload always wins; a mismatch only produces a warning."""
    info = detect_card(header, bank)
    if st.credit_card_id:
        chosen = db.get(CreditCard, st.credit_card_id)
        if info and chosen and chosen.last_four_digits not in (info.last_four, *info.other_last_fours):
            return [f"This statement looks like it's for the card ending {info.last_four}, but it was uploaded to "
                    f"{chosen.nickname or chosen.card_name} ending {chosen.last_four_digits}. Change the card above if that's wrong."]
        return []
    if info is None:
        active = card_service.list_cards(db, user.id, include_inactive=False)
        if len(active) == 1:
            st.credit_card_id = active[0].id
            return [f"No card number was found on the statement, so it was assigned to your only card "
                    f"({active[0].nickname or active[0].card_name} ending {active[0].last_four_digits}). Change it above if that's wrong."]
        return []

    card, created = card_service.card_for_statement(db, user.id, info, bank, st.currency, st.original_filename)
    st.credit_card_id = card.id
    notes = []
    if created:
        notification_service.notify(
            db, user.id, "card_added", f"New card added: {card.card_name} •••• {card.last_four_digits}",
            f"Found on {st.original_filename}. Check its name and details under Credit Cards.",
            dedupe_key=f"card_added:{card.id}", link="/cards",
        )
        notes.append(f"Added {card.bank_name} {card.card_name} ending {card.last_four_digits} to your cards. "
                     "If it replaces a card you already had, edit or deactivate the old one under Credit Cards.")
    if info.other_last_fours:
        others = ", ".join(info.other_last_fours)
        notes.append(f"This statement also lists supplementary card(s) ending {others}. Their transactions are kept on "
                     f"the card ending {card.last_four_digits}.")
    db.commit()  # releases the per-user card lock
    return notes


def _process(db: Session, st: Statement) -> None:
    user = db.get(User, st.user_id)
    card = db.get(CreditCard, st.credit_card_id) if st.credit_card_id else None
    st.error_message = None
    st.warnings = []
    _set(db, st, ProcessingStatus.EXTRACTING, 10)
    if not st.storage_path:
        raise ExtractionError("The original file was deleted, so this statement can't be processed again.")

    extracted = extract(st.file_type, storage.read(st.storage_path))
    st.page_count = extracted.page_count
    st.used_ocr = extracted.used_ocr

    _set(db, st, ProcessingStatus.NORMALIZING, 40)
    summary = Summary()
    header_currency = None
    raws: list[RawTxn] = []
    card_text = ""  # the header area, where the card number is printed
    if extracted.tables:
        for table in extracted.tables:
            found, header_currency = rows_to_raw(table)
            if found:
                raws = found
                flat = "\n".join(" ".join(r) for r in table[:15])
                card_text = flat
                summary.bank = detect_bank(flat + " " + st.original_filename)
                row_codes = Counter(r.currency.strip().upper() for r in found if r.currency.strip().upper() in CURRENCIES)
                summary.currency = header_currency or (row_codes.most_common(1)[0][0] if row_codes else None) or detect_currency(flat)
                break
        if not raws:
            raise ExtractionError(
                "No transaction table was found. The file needs columns for date, description and amount (or debit/credit)."
            )
    else:
        decimal_comma = detect_decimal_comma(extracted.pages)
        summary = extract_summary(extracted.pages, decimal_comma)
        card_text = "\n".join(extracted.pages[:2])
        summary.bank = summary.bank or detect_bank(st.original_filename)
        pre_currency = st.currency or summary.currency or (card.currency if card else None) or user.default_currency
        raws = parse_lines(extracted.pages, zero_decimals=minor_units(pre_currency) == 0)
        if not raws:
            hint = " The scan may be too blurry." if extracted.used_ocr else ""
            raise ExtractionError(f"No transactions were found in this PDF.{hint} Try a CSV or Excel export from your bank.")

    # Statement facts: user-provided values win, then the document, then the card, then the user's default.
    st.detected_bank = summary.bank
    if st.period_source != "user":
        start = parse_any_date(summary.period_start) if summary.period_start else None
        end = parse_any_date(summary.period_end) if summary.period_end else None
        st.statement_start_date, st.statement_end_date = start, end
        st.period_source = "extracted" if end else None
    if st.currency_source != "user":
        st.currency = summary.currency or (card.currency if card else None) or user.default_currency
        st.currency_source = "document" if summary.currency else "card" if card else "default"
    for field in ("opening_balance", "closing_balance", "total_debits", "total_credits"):
        setattr(st, field, getattr(summary, field))

    reference = st.statement_end_date or st.created_at.date()
    base_conf = extracted.ocr_confidence if extracted.used_ocr and extracted.ocr_confidence else (0.9 if extracted.pages else 1.0)
    result = build_drafts(raws, statement_currency=st.currency, reference_date=reference, base_confidence=base_conf)
    warnings = list(result.warnings)
    warnings += _resolve_card(db, user, st, card_text, summary.bank)
    if extracted.used_ocr:
        warnings.append("This was a scanned statement read with OCR. Check amounts carefully before importing.")
        for d in result.drafts:
            d.add_issue("ocr", "Read with OCR.", "info")

    dates = [d.transaction_date for d in result.drafts if d.transaction_date]
    if not st.statement_end_date and dates:
        st.statement_start_date, st.statement_end_date = min(dates), max(dates)
        st.period_source = "inferred"

    _flag_duplicates(db, st, result.drafts)
    recon = _reconcile(st, result.drafts)
    if recon.get("status") == "mismatch":
        warnings.append("Extracted totals don't match the totals printed on the statement. Some rows may be missing or misread.")
    foreign = {d.currency for d in result.drafts} - {st.currency}
    if foreign:
        warnings.append(f"Some rows are in {', '.join(sorted(foreign))}; they are kept in their own currency and never mixed into {st.currency} totals.")

    db.execute(delete(Transaction).where(Transaction.statement_id == st.id, Transaction.review_status == ReviewStatus.PENDING))
    models = [_to_model(st, d) for d in result.drafts]
    db.add_all(models)
    db.flush()

    _set(db, st, ProcessingStatus.CATEGORIZING, 80)
    categorization_service.categorize_new(db, st.user_id, models)

    confidences = [d.confidence for d in result.drafts]
    conf = sum(confidences) / len(confidences)
    if recon.get("status") == "mismatch":
        conf *= Decimal("0.8")
    st.extraction_confidence = conf.quantize(Decimal("0.01"))
    st.transaction_count = len(result.drafts)
    st.reconciliation = recon
    st.warnings = warnings
    st.processed_at = datetime.now(UTC)
    _set(db, st, ProcessingStatus.AWAITING_REVIEW, 100)
    try:
        from app.services import notification_service

        notification_service.statement_ready(db, st)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("notifications.statement_ready_failed")


def _to_model(st: Statement, d: Draft) -> Transaction:
    return Transaction(
        user_id=st.user_id,
        credit_card_id=st.credit_card_id,
        statement_id=st.id,
        row_index=d.row_index,
        transaction_date=d.transaction_date,
        posting_date=d.posting_date,
        original_description=d.original_description,
        normalized_description=d.normalized_description,
        transaction_type=d.transaction_type,
        direction=d.direction,
        amount=d.amount,
        currency=d.currency,
        original_amount=d.original_amount,
        original_currency=d.original_currency,
        exchange_rate=d.exchange_rate,
        reference_number=d.reference_number,
        extraction_confidence=d.confidence.quantize(Decimal("0.01")),
        is_duplicate=d.is_duplicate,
        is_excluded=d.is_duplicate,
        duplicate_of_id=d.duplicate_of_id,
        issues=d.issues,
    )


def _flag_duplicates(db: Session, st: Statement, drafts: list[Draft]) -> None:
    """Compare against the user's other statements only; repeats inside one statement are legitimate."""
    dates = [d.transaction_date for d in drafts if d.transaction_date]
    if not dates:
        return
    lo, hi = min(dates) - timedelta(days=3), max(dates) + timedelta(days=3)
    card_filter = (
        Transaction.credit_card_id == st.credit_card_id if st.credit_card_id else Transaction.credit_card_id.is_(None)
    )
    existing = list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == st.user_id,
                or_(Transaction.statement_id != st.id, Transaction.statement_id.is_(None)),
                Transaction.transaction_date.between(lo, hi),
                card_filter,
            )
        )
    )
    for d in drafts:
        if d.transaction_date is None or d.amount is None:
            continue
        for e in existing:
            if e.amount != d.amount or e.currency != d.currency or e.direction != d.direction:
                continue
            same_post = not (d.posting_date and e.posting_date) or d.posting_date == e.posting_date
            if e.transaction_date == d.transaction_date and same_post and e.normalized_description == d.normalized_description:
                d.is_duplicate, d.duplicate_of_id = True, e.id
                d.add_issue("duplicate", "Already imported from another statement; excluded by default.")
                break
            close = abs((e.transaction_date - d.transaction_date).days) <= 2
            similar = SequenceMatcher(None, e.normalized_description, d.normalized_description).ratio() >= 0.75
            same_ref = bool(d.reference_number) and d.reference_number == e.reference_number
            if close and (similar or same_ref):
                d.add_issue("possible_duplicate", "Looks similar to a transaction from another statement.")
                break


def _reconcile(st: Statement, drafts: list[Draft]) -> dict:
    """Compare extracted totals with what the statement prints (spec §24.5)."""
    in_ccy = [d for d in drafts if d.currency == st.currency and d.amount is not None]
    debits = sum((d.amount for d in in_ccy if d.direction == "debit"), Decimal(0))
    credits = sum((d.amount for d in in_ccy if d.direction == "credit"), Decimal(0))
    tolerance = Decimal(1).scaleb(-minor_units(st.currency or "USD")) * 2
    checks: dict[str, dict] = {}

    def check(name: str, extracted: Decimal, printed: Decimal | None) -> None:
        if printed is not None:
            checks[name] = {"extracted": str(extracted), "statement": str(printed), "match": abs(extracted - printed) <= tolerance}

    check("debits", debits, st.total_debits)
    check("credits", credits, st.total_credits)
    if st.opening_balance is not None and st.closing_balance is not None:
        check("closing_balance", st.opening_balance + debits - credits, st.closing_balance)
    status = "unavailable" if not checks else "match" if all(c["match"] for c in checks.values()) else "mismatch"
    return {"status": status, "extracted_debits": str(debits), "extracted_credits": str(credits), "checks": checks}

