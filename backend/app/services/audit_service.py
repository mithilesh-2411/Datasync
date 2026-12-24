"""Append-only audit logging service (AUD-02, §13 audit action catalog)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import utcnow
from app.core.logging import actor_user_id_var, organization_id_var, redact_value, request_id_var
from app.models.audit import AuditLog

logger = logging.getLogger(__name__)


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    if metadata is None:
        return None
    sanitized = redact_value(metadata)
    return sanitized if isinstance(sanitized, dict) else {"value": sanitized}


def _truncate(value: str | None, max_length: int) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return stripped[:max_length]


def record_audit_event(
    db: Session,
    *,
    action: str,
    summary: str,
    organization_id: int | None = None,
    actor_user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    """Insert an append-only ``audit_logs`` row in the caller's transaction."""

    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action[:80],
        entity_type=_truncate(entity_type, 50),
        entity_id=_truncate(str(entity_id) if entity_id is not None else None, 64),
        summary=summary[:255],
        metadata_=_sanitize_metadata(metadata),
        ip_address=_truncate(ip_address, 45),
        user_agent=_truncate(user_agent, 255),
        request_id=_truncate(request_id if request_id is not None else request_id_var.get(), 36),
        created_at=utcnow(),
    )
    db.add(entry)
    return entry


def record_standalone_audit_event(
    session_factory: sessionmaker[Session] | None,
    *,
    action: str,
    summary: str,
    organization_id: int | None = None,
    actor_user_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> None:
    """Write an audit row in its own committed transaction.

    Used for failed logins and rate-limit rejections so the audit record
    persists even when the request fails and the primary session rolls back.
    """

    if session_factory is None:
        return
    session = session_factory()
    try:
        record_audit_event(
            session,
            action=action,
            summary=summary,
            organization_id=organization_id,
            actor_user_id=actor_user_id if actor_user_id is not None else actor_user_id_var.get(),
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=metadata,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Failed to write standalone audit log", extra={"action": action})
    finally:
        session.close()


def set_log_context(*, actor_user_id: int | None = None, organization_id: int | None = None) -> None:
    """Populate structured logging contextvars for the current request."""

    if actor_user_id is not None:
        actor_user_id_var.set(actor_user_id)
    if organization_id is not None:
        organization_id_var.set(organization_id)
