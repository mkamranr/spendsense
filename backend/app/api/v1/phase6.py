import uuid
from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import CurrentUser, DbSession
from app.api.v1.analytics import F
from app.assistant import service as assistant
from app.core.exceptions import NotFound
from app.reports.builders import REPORT_TYPES
from app.reports.render import RENDERERS
from app.services import analytics_service, notification_service, recurring_service, report_service, storage

recurring = APIRouter(prefix="/recurring", tags=["recurring"])
notifications = APIRouter(prefix="/notifications", tags=["notifications"])
reports = APIRouter(prefix="/reports", tags=["reports"])
assistant_router = APIRouter(prefix="/assistant", tags=["assistant"])
merchant_analytics = APIRouter(prefix="/analytics", tags=["analytics"])


# ------------------------------------------------------------------ recurring

class RecurringOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    merchant_id: uuid.UUID
    merchant_name: str = ""
    category_id: uuid.UUID | None
    currency: str
    expected_amount: str
    amount_varies: bool
    frequency: str
    occurrences: int
    first_payment_date: date | None
    last_payment_date: date | None
    next_expected_date: date | None
    annual_cost: str
    confidence: str
    status: str
    is_active: bool


def _rec_out(db, user_id, rows) -> list[RecurringOut]:  # noqa: ANN001
    names = recurring_service.merchant_display(db, user_id, rows)
    out = []
    for r in rows:
        o = RecurringOut.model_validate({**{c: getattr(r, c) for c in RecurringOut.model_fields if hasattr(r, c)},
                                         "expected_amount": str(r.expected_amount), "annual_cost": str(r.annual_cost), "confidence": str(r.confidence)})
        o.merchant_name = names.get(r.merchant_id, "")
        out.append(o)
    return out


@recurring.get("", response_model=list[RecurringOut])
def list_recurring(user: CurrentUser, db: DbSession, include_dismissed: bool = False) -> list[RecurringOut]:
    return _rec_out(db, user.id, recurring_service.list_recurring(db, user.id, include_dismissed))


@recurring.post("/detect", response_model=list[RecurringOut])
def detect(user: CurrentUser, db: DbSession) -> list[RecurringOut]:
    recurring_service.run_detection(db, user.id)
    return _rec_out(db, user.id, recurring_service.list_recurring(db, user.id))


@recurring.post("/{rid}/confirm", response_model=RecurringOut)
def confirm(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> RecurringOut:
    return _rec_out(db, user.id, [recurring_service.set_status(db, user.id, rid, "confirmed")])[0]


@recurring.post("/{rid}/dismiss", response_model=RecurringOut)
def dismiss(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> RecurringOut:
    return _rec_out(db, user.id, [recurring_service.set_status(db, user.id, rid, "dismissed")])[0]


@recurring.post("/{rid}/restore", response_model=RecurringOut)
def restore(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> RecurringOut:
    return _rec_out(db, user.id, [recurring_service.set_status(db, user.id, rid, "detected")])[0]


class MarkIn(BaseModel):
    transaction_id: uuid.UUID
    frequency: Literal["weekly", "monthly", "quarterly", "yearly"] = "monthly"


@recurring.post("", response_model=RecurringOut, status_code=status.HTTP_201_CREATED)
def mark(data: MarkIn, user: CurrentUser, db: DbSession) -> RecurringOut:
    return _rec_out(db, user.id, [recurring_service.mark_transaction(db, user.id, data.transaction_id, data.frequency)])[0]


@recurring.get("/{rid}/history")
def history(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> list[dict]:
    r = recurring_service.get(db, user.id, rid)
    return [{"id": t.id, "date": t.transaction_date, "amount": str(t.amount), "description": t.normalized_description}
            for t in recurring_service.history(db, user.id, r)]


# ------------------------------------------------------------------ notifications

class NotificationSettingsIn(BaseModel):
    enabled: bool | None = None
    kinds: dict[str, bool] | None = None
    monthly_increase_pct: int | None = Field(default=None, ge=1, le=500)
    category_increase_pct: int | None = Field(default=None, ge=1, le=1000)
    category_min_share_pct: int | None = Field(default=None, ge=0, le=100)
    large_transaction_multiple: int | None = Field(default=None, ge=2, le=50)


def _ns_out(s) -> dict:  # noqa: ANN001
    return {"enabled": s.enabled, "kinds": {k: (s.kinds or {}).get(k, True) for k in notification_service.KINDS},
            "kind_labels": notification_service.KINDS, "monthly_increase_pct": s.monthly_increase_pct,
            "category_increase_pct": s.category_increase_pct, "category_min_share_pct": s.category_min_share_pct,
            "large_transaction_multiple": s.large_transaction_multiple}


@notifications.get("")
def list_notifications(user: CurrentUser, db: DbSession) -> dict:
    items, unread = notification_service.list_notifications(db, user.id)
    return {"unread": unread, "items": [{"id": n.id, "kind": n.kind, "severity": n.severity, "title": n.title, "body": n.body,
                                         "link": n.link, "read": n.read_at is not None, "created_at": n.created_at} for n in items]}


@notifications.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def read_all(user: CurrentUser, db: DbSession) -> None:
    notification_service.mark_read(db, user.id)


@notifications.get("/settings")
def get_ns(user: CurrentUser, db: DbSession) -> dict:
    return _ns_out(notification_service.get_settings(db, user.id))


@notifications.put("/settings")
def put_ns(data: NotificationSettingsIn, user: CurrentUser, db: DbSession) -> dict:
    return _ns_out(notification_service.update_settings(db, user.id, data.model_dump(exclude_none=True)))


@notifications.post("/{nid}/read", status_code=status.HTTP_204_NO_CONTENT)
def read_one(nid: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    notification_service.mark_read(db, user.id, nid)


@notifications.delete("/{nid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(nid: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    notification_service.delete(db, user.id, nid)


# ------------------------------------------------------------------ reports

class ReportIn(BaseModel):
    report_type: Literal["monthly", "annual", "category", "merchant", "card", "recurring", "transactions", "full_export"]
    format: Literal["pdf", "csv", "xlsx", "zip"] = "pdf"
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    year: int | None = Field(default=None, ge=2000, le=2100)
    date_from: date | None = None
    date_to: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    card_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    include_files: bool = False


def _report_out(r) -> dict:  # noqa: ANN001
    return {"id": r.id, "report_type": r.report_type, "format": r.format, "status": r.status, "title": r.title, "filename": r.filename,
            "size": r.size, "error_message": r.error_message, "params": r.params, "created_at": r.created_at, "completed_at": r.completed_at}


@reports.get("/types")
def report_types() -> dict:
    return {**REPORT_TYPES, "full_export": "Complete data export"}


@reports.get("")
def list_reports(user: CurrentUser, db: DbSession) -> list[dict]:
    return [_report_out(r) for r in report_service.list_reports(db, user.id)]


@reports.post("/generate", status_code=status.HTTP_202_ACCEPTED)
def generate(data: ReportIn, user: CurrentUser, db: DbSession, background: BackgroundTasks) -> dict:
    r = report_service.create(db, user, data.model_dump())
    report_service.enqueue(r.id, background)
    return _report_out(r)


@reports.get("/monthly")
def monthly(user: CurrentUser, db: DbSession, month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
            currency: str | None = Query(None, min_length=3, max_length=3)) -> dict:
    return report_service.monthly_json(db, user, month, currency.upper() if currency else None)


@reports.get("/{rid}")
def get_report(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    return _report_out(report_service.get(db, user.id, rid))


@reports.get("/{rid}/download")
def download(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    r = report_service.get(db, user.id, rid)
    if r.status != "ready" or not r.storage_path:
        raise NotFound("This report isn't ready yet.")
    media = "application/zip" if r.format == "zip" else RENDERERS[r.format][1]
    return Response(storage.read(r.storage_path), media_type=media, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.filename or 'report')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@reports.delete("/{rid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_report(rid: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    report_service.delete(db, user.id, rid)


# ------------------------------------------------------------------ assistant & merchant analytics

class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300)


@assistant_router.post("/ask")
def ask(data: Question, user: CurrentUser, db: DbSession) -> dict:
    return assistant.ask(db, user, data.question)


@assistant_router.get("/examples")
def examples() -> list[str]:
    return assistant.EXAMPLES


@merchant_analytics.get("/merchant/{merchant_id}")
def merchant_detail(merchant_id: uuid.UUID, f: F, user: CurrentUser, db: DbSession) -> dict:
    out = analytics_service.merchant_detail(db, user, f, merchant_id)
    if not out:
        raise NotFound("Merchant not found.")
    return out
