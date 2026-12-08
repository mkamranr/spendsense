from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field, SecretStr

from app.api.dependencies import CurrentUser, DbSession
from app.api.v1.auth import COOKIE_PATH, REFRESH_COOKIE
from app.schemas.auth import UserOut, UserUpdate
from app.services import retention_service

router = APIRouter(prefix="/users", tags=["users"])


class PasswordConfirm(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=256)


class RetentionIn(BaseModel):
    statement_retention_days: int | None = Field(description="Days after import to keep original files; 0 = delete right after import; null = keep")


class RetentionOut(BaseModel):
    statement_retention_days: int | None
    files_deleted: int


@router.patch("/me", response_model=UserOut)
def update_me(data: UserUpdate, user: CurrentUser, db: DbSession) -> UserOut:
    for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return UserOut.model_validate(user)


@router.put("/me/retention", response_model=RetentionOut)
def set_retention(body: RetentionIn, user: CurrentUser, db: DbSession) -> RetentionOut:
    """Automatic deletion of original statement files (spec §17.4). Applies to existing statements now."""
    n = retention_service.set_statement_retention(db, user, body.statement_retention_days)
    return RetentionOut(statement_retention_days=user.statement_retention_days, files_deleted=n)


@router.post("/me/delete-financial-data")
def delete_financial_data(body: PasswordConfirm, user: CurrentUser, db: DbSession) -> dict[str, int]:
    """Deletes statements, files, transactions, cards, subscriptions, alerts, reports and
    insights. Keeps the account, categories, rules and settings."""
    retention_service.confirm_password(user, body.password.get_secret_value())
    return retention_service.delete_financial_data(db, user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(body: PasswordConfirm, user: CurrentUser, db: DbSession, response: Response) -> None:
    """Permanently deletes the account, every owned row and every stored file (spec §17.4)."""
    retention_service.confirm_password(user, body.password.get_secret_value())
    retention_service.delete_account(db, user)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
