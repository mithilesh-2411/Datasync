"""Shared FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import current_request_id
from app.core.middleware import extract_client_ip
from app.db.session import get_session_factory


def get_app_settings(request: Request) -> Settings:
    """Return the active ``Settings`` instance attached to the app (or cached default)."""

    settings = getattr(request.app.state, "settings", None)
    if settings is not None:
        return settings
    return get_settings()


def get_db(request: Request) -> Iterator[Session]:
    """Yield a SQLAlchemy session per request, rolling back on unhandled errors."""

    session_factory = getattr(request.app.state, "session_factory", None) or get_session_factory()
    session: Session = session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_request_id(request: Request) -> str:
    """Return the resolved correlation request ID for the current request."""

    return current_request_id(request)


def get_client_ip(request: Request) -> str:
    """Return the caller IP respecting ``TRUSTED_PROXY_HOPS``."""

    settings = get_app_settings(request)
    return extract_client_ip(request, trusted_proxy_hops=settings.trusted_proxy_hops)
