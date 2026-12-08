from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db, scope_to_user
from app.core.exceptions import Unauthorized
from app.core.security import decode_access_token
from app.models import User

_bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """The only source of user identity. Never trust a user_id from the request body."""
    if credentials is None:
        raise Unauthorized("Authentication required.")
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise Unauthorized("Your session has expired.")
    scope_to_user(db, user_id)  # row-level security: this request sees only this user's rows
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Authentication required.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
