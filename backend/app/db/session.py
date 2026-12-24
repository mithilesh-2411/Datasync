"""Engine and session factory configuration.

The engine is created lazily so importing models (for example during Alembic
autogenerate, documentation checks, or pure tests) never requires
``DATABASE_URL`` to be set.
"""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def create_db_engine(
    url: str | None = None,
    *,
    echo: bool | None = None,
    pool_pre_ping: bool = True,
) -> Engine:
    """Create a MySQL engine with UTC session time zone and utf8mb4.

    ``init_command`` forces the connection time zone to UTC so server-side
    ``CURRENT_TIMESTAMP(6)`` defaults agree with application-supplied UTC
    values regardless of the MySQL server default time zone.
    """

    settings = get_settings()
    engine_url = url or settings.database_url
    connect_args: dict[str, object] = {
        "charset": "utf8mb4",
        "init_command": "SET time_zone = '+00:00'",
    }
    return create_engine(
        engine_url,
        echo=settings.sql_echo if echo is None else echo,
        pool_pre_ping=pool_pre_ping,
        pool_recycle=1800,
        connect_args=connect_args,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return the process-wide engine for the configured application database."""

    return create_db_engine()


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return the process-wide session factory bound to ``get_engine()``."""

    return sessionmaker(
        bind=get_engine(),
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
    )


def session_scope() -> Session:
    """Create a new session for callers that manage their own transaction."""

    return get_session_factory()()
