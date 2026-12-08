from fastapi import APIRouter
from pydantic import BaseModel

from app.utils.currency import COMMON_CURRENCIES, CURRENCIES

router = APIRouter(prefix="/currencies", tags=["currencies"])


class CurrencyOut(BaseModel):
    code: str
    name: str
    minor_units: int
    common: bool


_PAYLOAD = [
    CurrencyOut(code=c.code, name=c.name, minor_units=c.minor_units, common=c.code in COMMON_CURRENCIES)
    for c in CURRENCIES.values()
]


@router.get("", response_model=list[CurrencyOut])
def list_currencies() -> list[CurrencyOut]:
    """Public: the registration form needs it before the user has an account."""
    return _PAYLOAD
