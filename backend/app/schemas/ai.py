import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AISettingsOut(BaseModel):
    ai_enabled: bool
    privacy_level: Literal["never", "local", "cloud"]
    description_sharing: Literal["anonymized", "full"]
    allow_aggregates: bool
    feature_categorization: bool
    feature_insights: bool
    feature_merchant_names: bool
    feature_assistant: bool
    cloud_consent_at: datetime | None


class AISettingsUpdate(BaseModel):
    ai_enabled: bool | None = None
    privacy_level: Literal["never", "local", "cloud"] | None = None
    description_sharing: Literal["anonymized", "full"] | None = None
    allow_aggregates: bool | None = None
    feature_categorization: bool | None = None
    feature_insights: bool | None = None
    feature_merchant_names: bool | None = None
    feature_assistant: bool | None = None
    cloud_consent: bool | None = Field(default=None, description="Required (true) when switching to cloud")


class ProviderConfigIn(BaseModel):
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=64, le=8192)
    timeout: int | None = Field(default=None, ge=3, le=300)
    retries: int | None = Field(default=None, ge=0, le=3)
    verify_tls: bool | None = None


class ProviderIn(BaseModel):
    provider_name: str = Field(min_length=1, max_length=80)
    preset: str = "custom"
    provider_type: Literal["local", "cloud"]
    base_url: str = Field(min_length=8, max_length=300)
    model_name: str = Field(min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=500, description="Write-only. Empty string removes it.")
    configuration: ProviderConfigIn | None = None
    is_enabled: bool = True


class ProviderUpdate(BaseModel):
    provider_name: str | None = Field(default=None, min_length=1, max_length=80)
    provider_type: Literal["local", "cloud"] | None = None
    base_url: str | None = Field(default=None, min_length=8, max_length=300)
    model_name: str | None = Field(default=None, min_length=1, max_length=160)
    api_key: str | None = Field(default=None, max_length=500)
    configuration: ProviderConfigIn | None = None
    is_enabled: bool | None = None


class ProviderOut(BaseModel):
    id: uuid.UUID
    provider_name: str
    preset: str
    provider_type: str
    effective_type: str  # where it really is, from its URL
    base_url: str
    model_name: str
    has_api_key: bool
    api_key_hint: str | None
    configuration: dict
    is_enabled: bool
    last_test_ok: bool | None
    last_tested_at: datetime | None
