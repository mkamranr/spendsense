import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import Conflict, TooManyRequests, Unauthorized
from app.core.database import scope_to_system
from app.core.rate_limit import SlidingWindowLimiter
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    needs_rehash,
    new_refresh_token,
    verify_password,
)
from app.models import RefreshToken, User
from app.schemas.auth import RegisterRequest
from app.services import audit
from app.services.category_service import seed_default_categories

_settings = get_settings()
login_limiter = SlidingWindowLimiter(_settings.login_max_attempts, _settings.login_window_seconds)

# Verified against when the email is unknown, so response time doesn't reveal accounts.
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


class IssuedTokens:
    def __init__(self, access_token: str, expires_in: int, refresh_token: str, refresh_expires: datetime):
        self.access_token = access_token
        self.expires_in = expires_in
        self.refresh_token = refresh_token
        self.refresh_expires = refresh_expires


def register(db: Session, data: RegisterRequest) -> User:
    scope_to_system(db)  # no signed-in user yet: finds the account by email or token
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("An account with this email already exists.")
    user = User(
        email=email,
        password_hash=hash_password(data.password),
        full_name=data.full_name.strip(),
        default_currency=data.default_currency,
        timezone=data.timezone,
    )
    db.add(user)
    db.flush()
    seed_default_categories(db, user.id)
    audit.record(db, user.id, "user.register", "user", user.id)
    db.commit()
    return user


def authenticate(db: Session, email: str, password: str, client_key: str) -> User:
    scope_to_system(db)  # no signed-in user yet: finds the account by email or token
    limiter_key = f"{client_key}:{email.lower()}"
    if login_limiter.is_blocked(limiter_key):
        raise TooManyRequests("Too many login attempts. Please wait a few minutes and try again.")

    user = db.scalar(select(User).where(User.email == email.lower()))
    valid = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    if not user or not valid or not user.is_active:
        login_limiter.record_failure(limiter_key)
        raise Unauthorized("Incorrect email or password.")

    login_limiter.reset(limiter_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    audit.record(db, user.id, "user.login", "user", user.id)
    return user


def issue_tokens(db: Session, user_id: uuid.UUID, family_id: uuid.UUID | None = None) -> IssuedTokens:
    access, expires_in = create_access_token(user_id)
    raw_refresh = new_refresh_token()
    expires_at = datetime.now(UTC) + timedelta(days=_settings.refresh_token_days)
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or uuid.uuid4(),
            token_hash=hash_token(raw_refresh),
            expires_at=expires_at,
        )
    )
    db.commit()
    return IssuedTokens(access, expires_in, raw_refresh, expires_at)


def rotate_refresh_token(db: Session, raw_token: str | None) -> IssuedTokens:
    scope_to_system(db)  # no signed-in user yet: finds the account by email or token
    if not raw_token:
        raise Unauthorized("Session expired. Please sign in again.")
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    now = datetime.now(UTC)
    if record is None:
        raise Unauthorized("Session expired. Please sign in again.")
    if record.revoked_at is not None:
        # Reuse of a rotated token: assume theft and kill the whole session family.
        _revoke_family(db, record.family_id, now)
        audit.record(db, record.user_id, "auth.refresh_reuse_detected", "session")
        db.commit()
        raise Unauthorized("Session expired. Please sign in again.")
    if record.expires_at <= now:
        raise Unauthorized("Session expired. Please sign in again.")

    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Session expired. Please sign in again.")

    record.revoked_at = now
    return issue_tokens(db, record.user_id, record.family_id)


def logout(db: Session, raw_token: str | None) -> None:
    scope_to_system(db)  # no signed-in user yet: finds the account by email or token
    if not raw_token:
        return
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if record:
        _revoke_family(db, record.family_id, datetime.now(UTC))
        db.commit()


def _revoke_family(db: Session, family_id: uuid.UUID, when: datetime) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=when)
    )
