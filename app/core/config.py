from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    local_test_mode: bool = False
    allowed_origins: list[str] = ["https://localhost"]
    organization_timezone: str = "Asia/Yekaterinburg"
    audit_retention_days: int = 365
    inventory_photo_storage: Path = Path("data/inventory-photos")
    inventory_photo_max_bytes: int = 2 * 1024 * 1024

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value: str) -> str:
        if not value.startswith("postgresql+psycopg://"):
            raise ValueError("PostgreSQL with psycopg is required")
        return value

    @field_validator("organization_timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

    @model_validator(mode="after")
    def secure_origins(self) -> "Settings":
        for origin in self.allowed_origins:
            if "*" in origin or origin.endswith("/"):
                raise ValueError("Specify exact origins without trailing slash")
            if not origin.startswith("https://") and not (
                self.local_test_mode and origin.startswith("http://")
            ):
                raise ValueError("HTTPS required outside local test mode")
        if (
            not self.allowed_origins
            or self.audit_retention_days < 365
            or self.inventory_photo_max_bytes < 1024
        ):
            raise ValueError("Origins and at least 365 days of audit are required")
        return self
