"""Application settings.

Phase 2 only requires database URLs plus a SQL echo toggle. The complete
environment surface is added in Phase 3. Values come from environment
variables or an optional ``backend/.env`` file (never committed).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime configuration loaded from environment and ``backend/.env``."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(
        ...,
        description=(
            "SQLAlchemy URL for the application schema, for example "
            "mysql+pymysql://datasync:secret@127.0.0.1:3306/datasync?charset=utf8mb4"
        ),
    )
    test_database_url: str | None = Field(
        default=None,
        description=(
            "SQLAlchemy URL for the dedicated test schema used by pytest. "
            "Tests wipe this schema before migrating it."
        ),
    )
    sql_echo: bool = Field(default=False, description="Echo SQL statements for local debugging.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings, reading the environment on first use."""

    return Settings()
