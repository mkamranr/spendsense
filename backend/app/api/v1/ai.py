import uuid

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentUser, DbSession
from app.api.v1.analytics import F
from app.llm.network import effective_type
from app.llm.presets import PRESETS
from app.models import AIProvider
from app.schemas.ai import AISettingsOut, AISettingsUpdate, ProviderIn, ProviderOut, ProviderUpdate
from app.services import ai_service as svc

router = APIRouter(prefix="/ai", tags=["ai"])


def _out(p: AIProvider) -> ProviderOut:
    return ProviderOut(
        id=p.id, provider_name=p.provider_name, preset=p.preset, provider_type=p.provider_type,
        effective_type=effective_type(p.provider_type, p.base_url), base_url=p.base_url, model_name=p.model_name,
        has_api_key=p.encrypted_api_key is not None, api_key_hint=p.api_key_hint, configuration=p.configuration_json,
        is_enabled=p.is_enabled, last_test_ok=p.last_test_ok, last_tested_at=p.last_tested_at,
    )


@router.get("/presets")
def presets() -> dict:
    return PRESETS


@router.get("/settings", response_model=AISettingsOut)
def get_settings(user: CurrentUser, db: DbSession) -> AISettingsOut:
    return AISettingsOut.model_validate(svc.get_settings(db, user.id), from_attributes=True)


@router.put("/settings", response_model=AISettingsOut)
def update_settings(data: AISettingsUpdate, user: CurrentUser, db: DbSession) -> AISettingsOut:
    s = svc.update_settings(db, user.id, data.model_dump(exclude_none=True))
    return AISettingsOut.model_validate(s, from_attributes=True)


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(user: CurrentUser, db: DbSession) -> list[ProviderOut]:
    return [_out(p) for p in svc.list_providers(db, user.id)]


@router.post("/providers", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
def create_provider(data: ProviderIn, user: CurrentUser, db: DbSession) -> ProviderOut:
    payload = data.model_dump()
    payload["configuration"] = data.configuration.model_dump(exclude_none=True) if data.configuration else None
    return _out(svc.save_provider(db, user.id, payload))


@router.put("/providers/{provider_id}", response_model=ProviderOut)
def update_provider(provider_id: uuid.UUID, data: ProviderUpdate, user: CurrentUser, db: DbSession) -> ProviderOut:
    payload = data.model_dump(exclude_unset=True)
    if data.configuration:
        payload["configuration"] = data.configuration.model_dump(exclude_none=True)
    return _out(svc.save_provider(db, user.id, payload, svc.get_provider(db, user.id, provider_id)))


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(provider_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    svc.delete_provider(db, user.id, provider_id)


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict:
    return svc.test_provider(db, user.id, provider_id)


@router.post("/categorize")
def categorize(user: CurrentUser, db: DbSession) -> dict:
    """AI suggestions for transactions the rules couldn't categorize (never overrides yours)."""
    return svc.categorize_uncategorized(db, user.id)


@router.post("/insights")
def insights(f: F, user: CurrentUser, db: DbSession, refresh: bool = Query(False)) -> dict:
    return svc.insights(db, user, f, refresh)


@router.get("/preview")
def preview(f: F, user: CurrentUser, db: DbSession) -> dict:
    return svc.preview(db, user, f)


@router.get("/activity")
def activity(user: CurrentUser, db: DbSession) -> list[dict]:
    return svc.activity(db, user.id)
