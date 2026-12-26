from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Runtime
    app_name: str = "QueueFlow"
    app_env: Literal["development", "testing", "staging", "production"] = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # Security
    secret_key: str = "dev-only-insecure-secret-key-replace-in-production-32chars"
    encryption_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database (PostgreSQL authoritative)
    database_url: str = "postgresql+psycopg://queueflow:queueflow@127.0.0.1:5432/queueflow"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # Redis & Celery
    redis_url: str = "redis://127.0.0.1:6379/0"
    celery_broker_url: str = "redis://127.0.0.1:6379/1"
    celery_result_backend: str = "redis://127.0.0.1:6379/2"

    # Localization defaults
    default_timezone: str = "Africa/Addis_Ababa"
    default_currency: str = "ETB"
    default_language: str = "en"

    # Notifications
    email_provider: str = "dev"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@queueflow.local"
    smtp_use_tls: bool = True

    sms_provider: str = "dev"
    sms_api_url: str = ""
    sms_api_key: str = ""
    sms_sender_id: str = "QueueFlow"

    telegram_provider: str = "dev"
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""

    dev_outbox_dir: str = "notifications_dev_outbox"

    # Billing
    payment_provider: str = "none"
    payment_webhook_secret: str = ""

    # Rate limits
    rate_limit_auth: str = "20/minute"
    rate_limit_public_booking: str = "30/minute"
    rate_limit_public_queue: str = "60/minute"
    rate_limit_default: str = "240/minute"

    # Public ticket token lifetime
    public_ticket_ttl_hours: int = 48

    @field_validator("cookie_domain", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: str | None) -> str | None:
        if value == "":
            return None
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    def validate_production_secrets(self) -> None:
        if not self.is_production:
            return
        if "dev-only" in self.secret_key or "CHANGE_ME" in self.secret_key or len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be a strong random string (>=32 chars) in production.")
        if not self.encryption_key or "CHANGE_ME" in self.encryption_key:
            raise ValueError("ENCRYPTION_KEY must be set to a valid Fernet key in production.")
        if not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
