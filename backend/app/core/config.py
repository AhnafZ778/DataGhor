import re
from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ScanConnection(BaseModel):
    dsn: SecretStr
    schema_name: str = "public"
    table_name: str | None = None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DATAGHOR_", env_ignore_empty=True, hide_input_in_errors=True)

    main_db: str = "postgresql+psycopg://dataghor@localhost:5432/dataghor"
    dhaka_db: str = "postgresql+psycopg://dataghor@localhost:5433/dataghor"
    redis_url: str = "redis://localhost:6379/0"
    demo_mode: bool = False
    admin_password: SecretStr | None = Field(None, min_length=10, max_length=128)
    reviewer_password: SecretStr | None = Field(None, min_length=10, max_length=128)
    session_secret: SecretStr | None = None
    session_namespace: str = Field("dataghor", pattern=r"^[a-z][a-z0-9_]{0,31}$")
    backup_key: SecretStr | None = None
    receipt_key: SecretStr | None = None
    vault_key: SecretStr | None = None
    secure_cookies: bool = True
    pairing_secret: SecretStr | None = None
    scan_connections: dict[str, ScanConnection] = Field(default_factory=dict)
    public_origin: str = "http://localhost:3000"
    stripe_secret_key: SecretStr | None = Field(None, validation_alias=AliasChoices("STRIPE_SECRET_KEY"))
    stripe_webhook_secret: SecretStr | None = Field(None, validation_alias=AliasChoices("STRIPE_WEBHOOK_SECRET"))
    stripe_price_startup: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_STARTUP"))
    stripe_price_growth: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_GROWTH"))
    stripe_price_enterprise: str = Field("", validation_alias=AliasChoices("STRIPE_PRICE_ENTERPRISE"))
    openrouter_api_key: SecretStr | None = Field(None, validation_alias=AliasChoices("OPENROUTER_API_KEY"))
    openrouter_model: str = "openai/gpt-4o-mini"
    resend_api_key: SecretStr | None = Field(None, validation_alias="RESEND_API_KEY")
    resend_from: str | None = None
    resend_demo_recipient: str | None = None
    alert_channel: Literal["disabled", "local", "resend"] = "disabled"
    demo_inbox_port: int | None = Field(None, ge=1, le=65535)
    alert_resend_key: SecretStr | None = None
    alert_from: str | None = None
    alert_to: str | None = None
    prisma_service_token: SecretStr | None = Field(None, validation_alias=AliasChoices("PRISMA_SERVICE_TOKEN"))
    prisma_project_id: str | None = None
    prisma_destinations: bool = False
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_from: str | None = None
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None

    @model_validator(mode="after")
    def check_providers(self):
        for address in (self.alert_from, self.alert_to):
            if address and not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address):
                raise ValueError("Use a single plain email address for staff alerts.")
        if self.resend_api_key or self.resend_from or self.resend_demo_recipient:
            if not self.resend_api_key or not self.resend_from:
                raise ValueError("Resend requires both a key and a sender.")
            for address in (self.resend_from, self.resend_demo_recipient):
                if address and not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address):
                    raise ValueError("Use a single plain email address for Resend.")
            if self.resend_demo_recipient and self.resend_demo_recipient.lower().endswith(".test"):
                raise ValueError("Helper test accounts must use local verification.")
        if self.prisma_destinations:
            if not re.fullmatch(r"proj_[a-z0-9]{8,64}", self.prisma_project_id or ""):
                raise ValueError("Use the Prisma project ID, starting with proj_.")
            if not self.prisma_service_token:
                raise ValueError("The destination list needs a Prisma service token.")
        return self

    @model_validator(mode="after")
    def require_demo_secret(self):
        if bool(self.admin_password) != bool(self.reviewer_password):
            raise ValueError("Configure both demo staff passwords together.")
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
