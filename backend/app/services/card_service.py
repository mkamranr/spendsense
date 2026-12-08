import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFound
from app.models import CreditCard
from app.schemas.card import CardCreate, CardUpdate
from app.services import audit


def list_cards(db: Session, user_id: uuid.UUID, include_inactive: bool = True) -> list[CreditCard]:
    stmt = select(CreditCard).where(CreditCard.user_id == user_id)
    if not include_inactive:
        stmt = stmt.where(CreditCard.is_active.is_(True))
    return list(db.scalars(stmt.order_by(CreditCard.created_at)))


def get_card(db: Session, user_id: uuid.UUID, card_id: uuid.UUID) -> CreditCard:
    card = db.scalar(select(CreditCard).where(CreditCard.id == card_id, CreditCard.user_id == user_id))
    if card is None:
        raise NotFound("Credit card not found.")
    return card


def create_card(db: Session, user_id: uuid.UUID, data: CardCreate) -> CreditCard:
    card = CreditCard(user_id=user_id, **data.model_dump())
    db.add(card)
    db.flush()
    audit.record(db, user_id, "card.create", "credit_card", card.id)
    db.commit()
    return card


def update_card(db: Session, user_id: uuid.UUID, card_id: uuid.UUID, data: CardUpdate) -> CreditCard:
    card = get_card(db, user_id, card_id)
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(card, field, value)
    audit.record(db, user_id, "card.update", "credit_card", card.id, fields=sorted(changes))
    db.commit()
    return card


def delete_card(db: Session, user_id: uuid.UUID, card_id: uuid.UUID) -> None:
    card = get_card(db, user_id, card_id)
    db.delete(card)
    audit.record(db, user_id, "card.delete", "credit_card", card_id)
    db.commit()


# ---------------------------------------------------------------- cards found on statements

SWATCHES = ("#5B4FE0", "#2A2A5C", "#E5484D", "#F59E3D", "#30A46C", "#3E63DD", "#0EA5A4", "#1F2937")


def card_for_statement(db: Session, user_id: uuid.UUID, info, bank: str | None, currency: str,  # noqa: ANN001 - CardInfo
                       filename: str) -> tuple[CreditCard, bool]:
    """The user's card with these last four digits, or a new one made from the statement.
    Returns (card, created). Serialized per user, so two statements for the same new card
    processed at the same moment don't create it twice."""
    from sqlalchemy import func, text

    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"cards:{user_id}"})
    same_digits = list(db.scalars(
        select(CreditCard).where(CreditCard.user_id == user_id, CreditCard.last_four_digits == info.last_four)
        .order_by(CreditCard.is_active.desc(), CreditCard.created_at)
    ))
    if bank:  # two banks' cards can share last four digits: another bank's card is a different card
        same_digits = [c for c in same_digits if c.bank_name.lower() == bank.lower()] or \
                      [c for c in same_digits if c.bank_name == UNKNOWN_BANK]
    if same_digits:
        return same_digits[0], False

    count = db.scalar(select(func.count()).select_from(CreditCard).where(CreditCard.user_id == user_id)) or 0
    card = CreditCard(
        user_id=user_id,
        bank_name=bank or UNKNOWN_BANK,
        card_name=info.product or (f"{info.network} Credit Card" if info.network else "Credit Card"),
        last_four_digits=info.last_four,
        card_network=info.network or "Other",
        currency=currency,
        color=SWATCHES[count % len(SWATCHES)],
        source="statement",
        notes=f"Added automatically from {filename[:150]}.",
    )
    db.add(card)
    db.flush()
    audit.record(db, user_id, "card.create_from_statement", "credit_card", card.id)
    return card, True


UNKNOWN_BANK = "Unknown bank"
