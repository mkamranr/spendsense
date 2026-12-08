import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPk, utcnow


class AIProvider(UUIDPk, Timestamps, Base):
    """An OpenAI-compatible endpoint (spec §15.9). The API key is Fernet-encrypted and
    never returned by the API. At most one provider per user is enabled."""

    __tablename__ = "ai_providers"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider_name: Mapped[str] = mapped_column(String(80), nullable=False)
    preset: Mapped[str] = mapped_column(String(20), nullable=False, default="custom")
    provider_type: Mapped[str] = mapped_column(String(10), nullable=False)  # what the user declared: local | cloud
    base_url: Mapped[str] = mapped_column(String(300), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    encrypted_api_key: Mapped[str | None] = mapped_column(Text)
    api_key_hint: Mapped[str | None] = mapped_column(String(8))  # last 4 characters, for display
    configuration_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserAISettings(UUIDPk, Timestamps, Base):
    """Privacy controls (spec §9.6). Defaults are as conservative as possible: AI off,
    nothing may leave the server."""

    __tablename__ = "user_ai_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_user_ai_settings_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"))
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # never: no transaction data to any AI · local: only to providers on this machine/network · cloud: also hosted APIs
    privacy_level: Mapped[str] = mapped_column(String(10), default="never", nullable=False)
    # anonymized: cleaned merchant text only · full: the original description (numbers still masked)
    description_sharing: Mapped[str] = mapped_column(String(12), default="anonymized", nullable=False)
    allow_aggregates: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    feature_categorization: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    feature_insights: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    feature_merchant_names: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    feature_assistant: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="true")
    cloud_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIInsight(UUIDPk, Base):
    """Cached AI-written insights for one filtered analytics view."""

    __tablename__ = "ai_insights"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # hash of period + filters + currency
    provider_name: Mapped[str] = mapped_column(String(80), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
