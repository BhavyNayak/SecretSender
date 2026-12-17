"""Application settings, loaded from environment / .env file."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = Field(default="")

    telegram_bot_token: str = Field(default="")
    telegram_webhook_secret: str = Field(default="")

    google_client_id: str = Field(default="")
    google_client_secret: str = Field(default="")
    google_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/google/callback"
    )
    # Cloud Pub/Sub topic that Gmail users.watch publishes change notifications
    # to, e.g. "projects/my-project/topics/gmail-push".
    gmail_pubsub_topic: str = Field(default="")
    # Shared secret appended as ?token=... to the Pub/Sub push subscription URL;
    # a lightweight verification the /email/pubsub handler checks before trusting
    # the push. See the OIDC hardening TODO in api/email.py.
    pubsub_verification_token: str = Field(default="")

    encryption_key: str = Field(default="")

    # Comma-separated list of browser origins allowed to call the API (CORS).
    # Defaults to the Vite dev server.
    cors_origins: str = Field(default="http://localhost:5173")

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
