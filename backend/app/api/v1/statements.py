import uuid
from datetime import date
from typing import Annotated
from urllib.parse import quote

from pydantic import BaseModel, Field, SecretStr
from fastapi import APIRouter, BackgroundTasks, File, Form, Response, UploadFile, status

from app.api.dependencies import CurrentUser, DbSession
from app.core.exceptions import AppError
from app.models import ProcessingStatus
from app.parsers.detect import MAX_UPLOAD_BYTES
from app.schemas.statement import (
    ApproveRequest,
    ApproveResult,
    RowUpdate,
    StatementOut,
    StatementPreview,
    StatementUpdate,
    TransactionOut,
)
from app.services import dispatch, statement_service
from app.services.serializers import transaction_out, transactions_out

router = APIRouter(prefix="/statements", tags=["statements"])

_MEDIA = {
    "pdf": "application/pdf",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
}


@router.post("/upload", response_model=StatementOut, status_code=status.HTTP_201_CREATED)
async def upload(
    user: CurrentUser,
    db: DbSession,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
    credit_card_id: Annotated[uuid.UUID | None, Form()] = None,
    period_start: Annotated[date | None, Form()] = None,
    period_end: Annotated[date | None, Form()] = None,
    currency: Annotated[str | None, Form()] = None,
) -> StatementOut:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError("The file is larger than the 10 MB limit.")
    st = statement_service.upload(
        db, user.id, file.filename or "statement", data, credit_card_id, period_start, period_end, currency or None
    )
    if st.processing_status != ProcessingStatus.PASSWORD_REQUIRED:
        dispatch.enqueue(st.id, background)
    return StatementOut.model_validate(st)


class UnlockRequest(BaseModel):
    # SecretStr keeps the password out of reprs, logs and tracebacks.
    password: SecretStr = Field(min_length=1, max_length=128)


@router.post("/{statement_id}/unlock", response_model=StatementOut)
def unlock(statement_id: uuid.UUID, body: UnlockRequest, user: CurrentUser, db: DbSession,
           background: BackgroundTasks) -> StatementOut:
    """Opens a password-protected statement. The password is used once and never stored."""
    st = statement_service.unlock(db, user.id, statement_id, body.password.get_secret_value())
    dispatch.enqueue(st.id, background)
    return StatementOut.model_validate(st)


@router.get("", response_model=list[StatementOut])
def list_statements(user: CurrentUser, db: DbSession) -> list[StatementOut]:
    return [StatementOut.model_validate(s) for s in statement_service.list_statements(db, user.id)]


@router.get("/{statement_id}", response_model=StatementOut)
def get_statement(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> StatementOut:
    return StatementOut.model_validate(statement_service.get_statement(db, user.id, statement_id))


@router.get("/{statement_id}/status")
def get_status(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    st = statement_service.get_statement(db, user.id, statement_id)
    return {"status": st.processing_status, "progress": st.progress, "error_message": st.error_message}


@router.patch("/{statement_id}", response_model=StatementOut)
def update_statement(statement_id: uuid.UUID, data: StatementUpdate, user: CurrentUser, db: DbSession) -> StatementOut:
    return StatementOut.model_validate(statement_service.update_statement(db, user.id, statement_id, data))


@router.get("/{statement_id}/preview", response_model=StatementPreview)
def preview(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> StatementPreview:
    st = statement_service.get_statement(db, user.id, statement_id)
    rows = statement_service.statement_rows(db, st)
    return StatementPreview(
        statement=StatementOut.model_validate(st), transactions=transactions_out(db, user.id, rows)
    )


@router.patch("/{statement_id}/transactions/{txn_id}", response_model=TransactionOut)
def update_row(statement_id: uuid.UUID, txn_id: uuid.UUID, data: RowUpdate, user: CurrentUser, db: DbSession) -> TransactionOut:
    return transaction_out(db, user.id, statement_service.update_row(db, user.id, statement_id, txn_id, data))


@router.post("/{statement_id}/approve", response_model=ApproveResult)
def approve(statement_id: uuid.UUID, data: ApproveRequest, user: CurrentUser, db: DbSession) -> ApproveResult:
    return statement_service.approve(db, user.id, statement_id, data.transaction_ids)


@router.post("/{statement_id}/reprocess", response_model=StatementOut)
def reprocess(statement_id: uuid.UUID, user: CurrentUser, db: DbSession, background: BackgroundTasks) -> StatementOut:
    st = statement_service.get_statement(db, user.id, statement_id)
    statement_service.require_reprocessable(db, st)
    dispatch.enqueue(st.id, background)
    return StatementOut.model_validate(st)


@router.get("/{statement_id}/file")
def download(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    st, data = statement_service.read_file(db, user.id, statement_id)
    return Response(
        content=data,
        media_type=_MEDIA.get(st.file_type, "application/octet-stream"),
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(st.original_filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            # Viewed inline (PDF viewer), but nothing in it may run scripts or reach the app.
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
        },
    )


@router.post("/{statement_id}/discard-file", response_model=StatementOut)
def discard_file(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> StatementOut:
    return StatementOut.model_validate(statement_service.discard_file(db, user.id, statement_id))


@router.delete("/{statement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_statement(statement_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    statement_service.delete_statement(db, user.id, statement_id)
