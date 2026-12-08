import uuid

from fastapi import APIRouter, status

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.card import CardCreate, CardOut, CardUpdate
from app.services import card_service

router = APIRouter(prefix="/cards", tags=["cards"])


@router.get("", response_model=list[CardOut])
def list_cards(user: CurrentUser, db: DbSession) -> list[CardOut]:
    return [CardOut.model_validate(c) for c in card_service.list_cards(db, user.id)]


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
def create_card(data: CardCreate, user: CurrentUser, db: DbSession) -> CardOut:
    return CardOut.model_validate(card_service.create_card(db, user.id, data))


@router.get("/{card_id}", response_model=CardOut)
def get_card(card_id: uuid.UUID, user: CurrentUser, db: DbSession) -> CardOut:
    return CardOut.model_validate(card_service.get_card(db, user.id, card_id))


@router.put("/{card_id}", response_model=CardOut)
def update_card(card_id: uuid.UUID, data: CardUpdate, user: CurrentUser, db: DbSession) -> CardOut:
    return CardOut.model_validate(card_service.update_card(db, user.id, card_id, data))


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_card(card_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    card_service.delete_card(db, user.id, card_id)
