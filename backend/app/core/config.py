from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SPENDSENSE_", extra="ignore")

    app_name: str = "SpendSense"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # The API and worker connect as the least-privilege application role (row-level
    # security applies to it); migrations connect as the owner. Without a separate
    # migration URL both use database_url.
    database_url: str = "postgresql+psycopg://spendsense:spendsense@localhost:5432/spendsense"
    migration_database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = _INSECURE_DEFAULT
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False

    # Fernet key (urlsafe base64, 32 bytes) used to encrypt LLM API keys at rest.
    encryption_key: str | None = None

    login_max_attempts: int = 5
    login_window_seconds: int = 300

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    storage_dir: str = "data/statements"
    # Housekeeping (statement retention, expired locked uploads, old reports and tokens).
    # Runs inside the API every N minutes; 0 turns it off (then run `python -m app.maintenance` from cron).
    maintenance_interval_minutes: int = 60
    # Run statement processing in the API process instead of the Dramatiq worker.
    process_inline: bool = False

    @model_validator(mode="after")
    def _refuse_insecure_production(self) -> "Settings":
        if self.environment == "production":
            if self.jwt_secret == _INSECURE_DEFAULT or len(self.jwt_secret) < 32:
                raise ValueError("SPENDSENSE_JWT_SECRET must be set to a random string of at least 32 characters in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
