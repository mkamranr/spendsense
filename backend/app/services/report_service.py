"""Report generation (spec §13) and full data export (§13, §1.3). Runs in the worker."""

import csv
import io
import json
import re
import uuid
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.filters import Filters, expand_category
from app.core.config import get_settings
from app.core.database import SessionLocal, scope_to_system, scope_to_user
from app.core.exceptions import AppError, NotFound
from app.core.logging import log
from app.models import (
    AIProvider, CategorizationRule, Category, CreditCard, Merchant, Notification, RecurringPayment, Report, Statement, Transaction,
    User, UserAISettings,
)
from app.reports.builders import REPORT_TYPES, build, period_for, transactions_section
from app.reports.render import RENDERERS
from app.services import audit, storage
from app.utils.currency import validate_currency

FORMATS = {"pdf", "csv", "xlsx"}


def create(db: Session, user: User, data: dict) -> Report:
    rtype, fmt = data["report_type"], data["format"]
    if rtype == "full_export":
        fmt = "zip"
    elif rtype not in REPORT_TYPES or fmt not in FORMATS:
        raise AppError("Unknown report type or format.")
    params = {k: (str(v) if v is not None else None) for k, v in data.items() if k not in ("report_type", "format")}
    try:
        params["currency"] = validate_currency(params.get("currency")) or user.default_currency
        period_for(params)  # validates dates
    except ValueError as exc:
        raise AppError(str(exc)) from exc
    if params.get("card_id") and not db.scalar(select(CreditCard.id).where(CreditCard.id == uuid.UUID(params["card_id"]), CreditCard.user_id == user.id)):
        raise NotFound("Credit card not found.")
    title = "Complete data export" if rtype == "full_export" else REPORT_TYPES[rtype]
    r = Report(user_id=user.id, report_type=rtype, format=fmt, params=params, title=title)
    db.add(r)
    audit.record(db, user.id, "report.create", "report", r.id, report_type=rtype, format=fmt)
    db.commit()
    return r


def enqueue(report_id: uuid.UUID, background: BackgroundTasks) -> None:
    if get_settings().process_inline:
        background.add_task(run, report_id)
        return
    from app.workers.report_tasks import generate_report

    generate_report.send(str(report_id))


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()


def run(report_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        scope_to_system(db)  # only to find whose report this is
        r = db.get(Report, report_id)
        if r is None or r.status == "ready":
            return
        scope_to_user(db, r.user_id)
        r.status = "running"
        db.commit()
        try:
            user = db.get(User, r.user_id)
            if r.report_type == "full_export":
                content, name = full_export(db, user, include_files=r.params.get("include_files") == "True"), f"spendsense-export-{date.today()}.zip"
            else:
                p = r.params
                f = Filters(user_id=user.id, currency=p["currency"], period=period_for(p),
                            card_id=uuid.UUID(p["card_id"]) if p.get("card_id") else None,
                            category_ids=expand_category(db, user.id, uuid.UUID(p["category_id"])) if p.get("category_id") else ())
                data = build(db, user, r.report_type, f)
                render, _ = RENDERERS[r.format]
                content = render(data)
                r.title = f"{data.title} — {data.subtitle}"[:200]
                name = f"spendsense-{_slug(data.title)}-{_slug(data.subtitle.split(' · ')[0])}.{r.format}"
            r.storage_path = storage.save_blob(r.user_id, "reports", f"{r.id}.{r.format}", content)
            r.filename, r.size, r.status, r.completed_at = name, len(content), "ready", datetime.now(UTC)
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("report.failed", report_id=str(report_id))
            r = db.get(Report, report_id)
            r.status, r.error_message = "failed", "The report couldn't be generated. Try again or choose a smaller period."
            db.commit()


def list_reports(db: Session, user_id: uuid.UUID) -> list[Report]:
    return list(db.scalars(select(Report).where(Report.user_id == user_id).order_by(Report.created_at.desc()).limit(50)))


def get(db: Session, user_id: uuid.UUID, rid: uuid.UUID) -> Report:
    r = db.scalar(select(Report).where(Report.id == rid, Report.user_id == user_id))
    if r is None:
        raise NotFound("Report not found.")
    return r


def delete(db: Session, user_id: uuid.UUID, rid: uuid.UUID) -> None:
    r = get(db, user_id, rid)
    storage.delete(r.storage_path)
    db.delete(r)
    db.commit()


# ------------------------------------------------------------------ full export

def _rows(objs, fields: list[str]) -> list[dict]:  # noqa: ANN001
    return [{f: getattr(o, f) for f in fields} for o in objs]


def _json(value: object) -> str:
    def default(o: object) -> object:
        if isinstance(o, (Decimal, uuid.UUID, date, datetime)):
            return str(o)
        if hasattr(o, "value"):
            return o.value
        raise TypeError(type(o))
    return json.dumps(value, default=default, ensure_ascii=False, indent=2)


def full_export(db: Session, user: User, include_files: bool = False) -> bytes:
    """Everything SpendSense holds about the user, in open formats. Secrets (password hash,
    API keys, refresh tokens) are never included."""
    uid = user.id
    q = lambda model: list(db.scalars(select(model).where(model.user_id == uid)))  # noqa: E731
    txns = q(Transaction)
    statements = q(Statement)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", (
            "SpendSense data export\n"
            f"Account: {user.email}\nCreated: {datetime.now(UTC):%Y-%m-%d %H:%M UTC}\n\n"
            "transactions.csv / .json   every imported and pending transaction (amounts positive; see 'direction')\n"
            "statements.json            uploaded statement metadata" + (" (original files in statements/)" if include_files else "") + "\n"
            "cards, categories, rules, merchants, recurring, notifications, ai_settings: your settings\n"
            "API keys, password hashes and session tokens are deliberately not exported.\n"))
        z.writestr("profile.json", _json(_rows([user], ["email", "full_name", "default_currency", "timezone", "created_at"])[0]))
        z.writestr("cards.json", _json(_rows(q(CreditCard), ["id", "bank_name", "card_name", "nickname", "last_four_digits", "card_network",
                                                            "currency", "color", "statement_closing_day", "payment_due_day", "is_active", "notes"])))
        z.writestr("categories.json", _json(_rows([c for c in q(Category) if c.deleted_at is None],
                                                  ["id", "parent_id", "system_key", "name", "color", "icon", "is_system", "is_active"])))
        z.writestr("rules.json", _json(_rows(q(CategorizationRule), ["id", "rule_name", "match_type", "match_value", "merchant_id", "min_amount",
                                                                    "max_amount", "category_id", "priority", "is_active", "source"])))
        z.writestr("merchants.json", _json(_rows(q(Merchant), ["id", "normalized_name", "merged_into_id", "created_at"])))
        z.writestr("recurring.json", _json(_rows(q(RecurringPayment), ["id", "merchant_id", "currency", "expected_amount", "frequency",
                                                                      "last_payment_date", "next_expected_date", "annual_cost", "status", "is_active"])))
        z.writestr("notifications.json", _json(_rows(q(Notification), ["kind", "title", "body", "created_at", "read_at"])))
        ai = q(UserAISettings)
        z.writestr("ai_settings.json", _json({
            "settings": _rows(ai, ["ai_enabled", "privacy_level", "description_sharing", "allow_aggregates", "cloud_consent_at"]),
            "providers": _rows(q(AIProvider), ["provider_name", "preset", "provider_type", "base_url", "model_name", "is_enabled"]),
        }))
        z.writestr("statements.json", _json(_rows(statements, ["id", "original_filename", "file_type", "credit_card_id", "statement_start_date",
                                                               "statement_end_date", "currency", "processing_status", "transaction_count",
                                                               "created_at", "imported_at"])))
        tfields = ["id", "statement_id", "credit_card_id", "transaction_date", "posting_date", "original_description", "normalized_description",
                   "merchant_id", "category_id", "transaction_type", "direction", "amount", "currency", "original_amount", "original_currency",
                   "exchange_rate", "reference_number", "categorization_source", "is_manually_categorized", "review_status", "is_excluded",
                   "is_duplicate", "notes"]
        rows = _rows(sorted(txns, key=lambda t: (t.transaction_date or date.min, t.row_index)), tfields)
        z.writestr("transactions.json", _json(rows))
        out = io.StringIO()
        w = csv.DictWriter(out, fieldnames=tfields)
        w.writeheader()
        for row in rows:
            w.writerow({k: (v.value if hasattr(v, "value") else ("" if v is None else v)) for k, v in row.items()})
        z.writestr("transactions.csv", "﻿" + out.getvalue())
        if include_files:
            for st in statements:
                if st.storage_path:
                    z.writestr(f"statements/{st.id}-{st.original_filename}", storage.read(st.storage_path))
    return buf.getvalue()


def monthly_json(db: Session, user: User, month: str | None, currency: str | None) -> dict:
    """GET /reports/monthly (spec §16): the monthly report as JSON, for previews."""
    params = {"month": month, "currency": currency or user.default_currency}
    f = Filters(user_id=user.id, currency=params["currency"], period=period_for(params))
    data = build(db, user, "monthly", f)
    data.sections = [s for s in data.sections if s.title != "Transactions"] + [transactions_section(db, f, limit=200)]
    return json.loads(_json({"title": data.title, "subtitle": data.subtitle, "currency": data.currency, "summary": data.summary,
                             "sections": [s.__dict__ for s in data.sections]}))
