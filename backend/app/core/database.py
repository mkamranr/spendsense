"""Database sessions, scoped for PostgreSQL row-level security (migration 0008).

Every transaction starts with `app.user_id` set from `session.info["rls_scope"]`:
the signed-in user's id, "system" for work that isn't on behalf of one user (login,
registration, background jobs, housekeeping), or empty, which hides every per-user row.
"""

from collections.abc import Iterator
from contextlib import contextmanager
import uuid

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

RLS_SCOPE = "rls_scope"
SYSTEM = "system"


@event.listens_for(Session, "after_begin")
def _apply_scope(session: Session, _transaction, connection) -> None:  # noqa: ANN001
    connection.exec_driver_sql("SELECT set_config('app.user_id', %s, true)", (session.info.get(RLS_SCOPE, ""),))


def _set_scope(db: Session, scope: str) -> None:
    db.info[RLS_SCOPE] = scope
    if db.in_transaction():  # already begun: apply to the current transaction too
        db.connection().exec_driver_sql("SELECT set_config('app.user_id', %s, true)", (scope,))


def scope_to_user(db: Session, user_id: uuid.UUID) -> None:
    _set_scope(db, str(user_id))


def scope_to_system(db: Session) -> None:
    _set_scope(db, SYSTEM)


@contextmanager
def system_session() -> Iterator[Session]:
    with SessionLocal() as db:
        scope_to_system(db)
        yield db


def get_db() -> Iterator[Session]:
    db = SessionLocal()  # unscoped until authentication (or an auth endpoint) scopes it
    try:
        yield db
    finally:
        db.close()
