"""Application configuration loaded from environment and optional ``.env``.

Implements the full configuration surface documented in
``docs/phase-01/02-system-architecture.md`` §8.3 and AMD-001 (D6 retry bounds).
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent

AppEnv = Literal["development", "test", "production"]

_WEAK_SECRET_FRAGMENTS = (
    "replace-with",
    "change-me",
    "changeme",
    "example",
    "placeholder",
    "your-secret",
    "secret-key",
    "development",
    "datasync-dev",
)

_VALID_LOG_LEVELS = {
    "DEBUG",
    "INFO",
    "WARNING",
    "ERROR",
    "CRITICAL",
}


class Settings(BaseSettings):
    """Runtime configuration with startup validation."""

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        enable_decoding=False,
    )

    # Environment & secrets
    app_env: AppEnv = Field(default="development")
    secret_key: str = Field(
        ...,
        description="Signing secret (min 32 bytes) for JWT, CSRF HMAC, and rate-limit HMAC.",
    )
    access_token_expire_minutes: int = Field(default=30, ge=5, le=120)
    jwt_issuer: str = Field(default="datasync-enterprise", min_length=1, max_length=120)
    jwt_audience: str = Field(default="datasync-api", min_length=1, max_length=120)

    # Database
    database_url: str = Field(
        ...,
        description="SQLAlchemy URL for the MySQL application schema.",
    )
    test_database_url: str | None = Field(
        default=None,
        description="SQLAlchemy URL for the disposable MySQL test schema.",
    )
    sql_echo: bool = Field(default=False)

    # File storage
    data_dir: Path = Field(default=Path("./var/data"))

    # Upload and reconciliation limits
    max_upload_size_mb: int = Field(default=25, ge=1, le=200)
    max_dataset_rows: int = Field(default=100_000, ge=1, le=5_000_000)
    max_dataset_columns: int = Field(default=100, ge=1, le=1_000)
    max_cell_length: int = Field(default=32_767, ge=1, le=1_000_000)
    max_mapping_fields: int = Field(default=50, ge=1, le=200)
    xlsx_max_uncompressed_mb: int = Field(default=200, ge=1, le=2_048)
    report_pdf_max_detail_rows: int = Field(default=500, ge=1, le=10_000)

    # Browser security & docs
    cookie_secure: bool | None = Field(default=None)
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:8080"])
    trusted_proxy_hops: int = Field(default=1, ge=0, le=10)
    docs_enabled: bool | None = Field(default=None)

    # Logging
    log_level: str = Field(default="INFO")

    # Worker & D6 retry policy (AMD-001)
    worker_poll_interval_seconds: float = Field(default=2.0, gt=0, le=60)
    worker_stale_after_seconds: int = Field(default=1800, ge=60, le=86_400)
    worker_max_retries: int = Field(default=3, ge=0, le=3)
    worker_retry_backoff_base_seconds: int = Field(default=60, ge=1, le=3600)

    # Rate limits (SEC-06)
    rate_limit_login_email_per_minute: int = Field(default=5, ge=1, le=1_000)
    rate_limit_login_ip_per_minute: int = Field(default=30, ge=1, le=10_000)
    rate_limit_register_per_hour: int = Field(default=5, ge=1, le=1_000)
    rate_limit_password_change_per_15_min: int = Field(default=5, ge=1, le=1_000)
    rate_limit_upload_per_hour: int = Field(default=30, ge=1, le=10_000)
    rate_limit_reconciliation_per_hour: int = Field(default=30, ge=1, le=10_000)
    rate_limit_report_per_hour: int = Field(default=60, ge=1, le=10_000)

    # Optional SMTP notifications (D8)
    smtp_enabled: bool = Field(default=False)
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from_email: str = Field(default="")
    smtp_starttls: bool = Field(default=True)
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=120)
    app_public_url: str = Field(default="http://localhost:8080")

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("DATABASE_URL must not be empty.")
        return stripped

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _VALID_LOG_LEVELS:
            allowed = ", ".join(sorted(_VALID_LOG_LEVELS))
            raise ValueError(f"LOG_LEVEL must be one of: {allowed}.")
        return normalized

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origin strings.")
                items = [str(item) for item in parsed]
            else:
                items = raw.split(",")
        elif isinstance(value, (list, tuple, set)):
            items = [str(item) for item in value]
        else:
            raise ValueError("CORS_ORIGINS must be a JSON array or comma-separated list.")

        cleaned: list[str] = []
        for item in items:
            origin = item.strip().rstrip("/")
            if not origin:
                continue
            if origin == "*":
                raise ValueError("CORS_ORIGINS must specify exact origins; wildcard '*' is not allowed.")
            if not (origin.startswith("http://") or origin.startswith("https://")):
                raise ValueError(f"CORS origin must start with http:// or https://: {origin}")
            cleaned.append(origin)
        return cleaned

    @field_validator("app_public_url")
    @classmethod
    def _validate_public_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError("APP_PUBLIC_URL must start with http:// or https://.")
        return cleaned

    @model_validator(mode="after")
    def _apply_defaults_and_validate(self) -> Settings:
        secret = self.secret_key.strip()
        if not secret:
            raise ValueError("SECRET_KEY is required and must not be empty.")
        secret_bytes = len(secret.encode("utf-8"))
        if secret_bytes < 32:
            raise ValueError("SECRET_KEY must be at least 32 bytes long.")

        if self.app_env == "production":
            lowered = secret.lower()
            if any(fragment in lowered for fragment in _WEAK_SECRET_FRAGMENTS):
                raise ValueError(
                    "SECRET_KEY appears to be a placeholder or weak value and is refused in production."
                )
            if len(set(secret)) < 10:
                raise ValueError(
                    "SECRET_KEY has insufficient character diversity for production use."
                )

        if self.cookie_secure is None:
            self.cookie_secure = self.app_env == "production"
        if self.docs_enabled is None:
            self.docs_enabled = self.app_env != "production"

        if self.smtp_enabled:
            if not self.smtp_host.strip():
                raise ValueError("SMTP_HOST is required when SMTP_ENABLED=true.")
            if not self.smtp_from_email.strip() or "@" not in self.smtp_from_email:
                raise ValueError("A valid SMTP_FROM_EMAIL is required when SMTP_ENABLED=true.")

        if self.max_upload_size_mb > self.xlsx_max_uncompressed_mb:
            raise ValueError("XLSX_MAX_UNCOMPRESSED_MB must be >= MAX_UPLOAD_SIZE_MB.")

        self.secret_key = secret
        return self

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def xlsx_max_uncompressed_bytes(self) -> int:
        return self.xlsx_max_uncompressed_mb * 1024 * 1024

    @property
    def python_log_level(self) -> int:
        return getattr(logging, self.log_level, logging.INFO)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings, reading the environment on first use."""

    return Settings()


def clear_settings_cache() -> None:
    """Clear the cached ``Settings`` instance (useful in tests)."""

    get_settings.cache_clear()
