"""Pydantic schemas for append-only audit log explorer (05-api-blueprint.md §12)."""

from __future__ import annotations

from typing import Any

from app.schemas.common import StrictBaseModel, UTCDatetime


class AuditOrgRef(StrictBaseModel):
    id: int
    name: str


class AuditActorRef(StrictBaseModel):
    id: int
    full_name: str
    email: str


class AuditLogItem(StrictBaseModel):
    id: int
    organization: AuditOrgRef | None = None
    actor: AuditActorRef | None = None
    action: str
    entity_type: str | None = None
    entity_id: str | None = None
    summary: str
    metadata: dict[str, Any] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    created_at: UTCDatetime
