"""Append-only audit log explorer endpoint (05-api-blueprint.md §12)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext, get_org_context
from app.core.deps import get_db
from app.core.enums import SortOrder
from app.core.pagination import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Page,
    reject_unknown_query_params,
)
from app.schemas.audit import AuditLogItem
from app.services.audit_query_service import list_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["audit"])

_LIST_PARAMS = frozenset(
    {
        "scope",
        "organization_id",
        "action",
        "entity_type",
        "entity_id",
        "actor_user_id",
        "date_from",
        "date_to",
        "q",
        "sort_by",
        "sort_order",
        "page",
        "page_size",
    }
)


@router.get("", response_model=Page[AuditLogItem], summary="List append-only audit logs")
def get_audit_logs(
    request: Request,
    scope: str = Query(default="organization"),
    organization_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None, max_length=80),
    entity_type: str | None = Query(default=None, max_length=50),
    entity_id: str | None = Query(default=None, max_length=64),
    actor_user_id: int | None = Query(default=None, ge=1),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    sort_by: str = Query(default="created_at"),
    sort_order: SortOrder = Query(default=SortOrder.DESC),
    page: int = Query(default=DEFAULT_PAGE, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    org_ctx: OrganizationContext = Depends(get_org_context),
    db: Session = Depends(get_db),
) -> Page[AuditLogItem]:
    reject_unknown_query_params(list(request.query_params.keys()), allowed=_LIST_PARAMS)
    return list_audit_logs(
        db,
        org_ctx=org_ctx,
        scope=scope,
        organization_id=organization_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_user_id=actor_user_id,
        date_from=date_from,
        date_to=date_to,
        q=q,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
