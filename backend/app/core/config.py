from functools import lru_cache

from pydantic import AliasChoices, BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ScanConnection(BaseModel):
    dsn: SecretStr
    schema_name: str = "public"
    table_name: str | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DATAGHOR_", env_ignore_empty=True)

    main_db: str = "postgresql+psycopg://dataghor@localhost:5432/dataghor"
    dhaka_db: str = "postgresql+psycopg://dataghor@localhost:5433/dataghor"
    redis_url: str = "redis://localhost:6379/0"
    demo_mode: bool = False
    session_secret: SecretStr | None = None
    session_namespace: str = Field("dataghor", pattern=r"^[a-z][a-z0-9_]{0,31}$")
    backup_key: SecretStr | None = None
    receipt_key: SecretStr | None = None
    vault_key: SecretStr | None = None
    secure_cookies: bool = True
    scan_connections: dict[str, ScanConnection] = Field(default_factory=dict)
    public_origin: str = "http://localhost:3000"
    stripe_secret_key: SecretStr | None = Field(None, validation_alias=AliasChoices("STRIPE_SECRET_KEY"))
    stripe_webhook_secret: SecretStr | None = Field(None, validation_alias=AliasChoices("STRIPE_WEBHOOK_SECRET"))
    stripe_price_startup: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_STARTUP"))
    stripe_price_growth: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_GROWTH"))
    stripe_price_enterprise: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_ENTERPRISE"))
    openrouter_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices("OPENROUTER_API_KEY"))
    openrouter_model: str = "openai/gpt-4o-mini"
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_from: str | None = None
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None

    @model_validator(mode="after")
    def require_demo_secret(self):
        if self.demo_mode and (
            self.session_secret is None or len(self.session_secret.get_secret_value()) < 32
        ):
            raise ValueError("The demo requires a locally generated session secret.")
        if not self.demo_mode and not self.secure_cookies:
            raise ValueError("Secure cookies can only be disabled for the local demo.")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()
