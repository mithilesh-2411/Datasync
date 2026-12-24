"""Read-only append-only audit log query service (05-api-blueprint.md §12)."""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import OrganizationContext
from app.core.enums import MemberRole, SortOrder
from app.core.errors import AppError, ErrorCode, ForbiddenError
from app.core.pagination import Page, escape_like, normalize_search_query, resolve_sort_column
from app.models.audit import AuditLog
from app.models.identity import Organization, User
from app.schemas.audit import AuditActorRef, AuditLogItem, AuditOrgRef

AUDIT_SORT_ALLOWLIST = {
    "created_at": AuditLog.created_at,
    "action": AuditLog.action,
}


def list_audit_logs(
    db: Session,
    *,
    org_ctx: OrganizationContext,
    scope: str = "organization",
    organization_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_user_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    sort_by: str = "created_at",
    sort_order: SortOrder = SortOrder.DESC,
    page: int = 1,
    page_size: int = 20,
) -> Page[AuditLogItem]:
    """Query append-only audit logs with strict Super Admin / Administrator scope checks."""

    is_super_admin = org_ctx.principal.is_super_admin
    if not is_super_admin and org_ctx.role != MemberRole.ADMINISTRATOR:
        raise ForbiddenError("Only Administrators and Super Admins can view audit logs.")

    if scope not in {"organization", "all"}:
        raise AppError(
            "Invalid scope parameter.",
            code=ErrorCode.VALIDATION_ERROR,
            status_code=422,
            details=[{"field": "scope", "message": "scope must be 'organization' or 'all'."}],
        )

    if scope == "all" and not is_super_admin:
        raise ForbiddenError(
            "Only Super Admins can query platform-wide audit logs.",
            code=ErrorCode.FORBIDDEN_QUERY_PARAMETER,
        )

    if organization_id is not None:
        if not is_super_admin or scope != "all":
            raise ForbiddenError(
                "organization_id filter is allowed only for Super Admins with scope=all.",
                code=ErrorCode.FORBIDDEN_QUERY_PARAMETER,
            )

    order_clause = resolve_sort_column(
        sort_by,
        allowlist=AUDIT_SORT_ALLOWLIST,
        default_key="created_at",
        sort_order=sort_order,
    )

    stmt = (
        select(AuditLog, Organization.name.label("org_name"), User)
        .outerjoin(Organization, Organization.id == AuditLog.organization_id)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
    )

    if scope == "organization":
        stmt = stmt.where(AuditLog.organization_id == org_ctx.organization_id)
    elif organization_id is not None:
        stmt = stmt.where(AuditLog.organization_id == organization_id)

    if action:
        stmt = stmt.where(AuditLog.action == action.strip()[:80])
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type.strip()[:50])
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id.strip()[:64])
    if actor_user_id is not None:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    if date_from is not None:
        stmt = stmt.where(AuditLog.created_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        stmt = stmt.where(AuditLog.created_at <= datetime.combine(date_to, time.max))

    search = normalize_search_query(q)
    if search:
        pat = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                AuditLog.summary.like(pat, escape="!"),
                AuditLog.action.like(pat, escape="!"),
            )
        )

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, AuditLog.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    items = [
        AuditLogItem(
            id=log.id,
            organization=(
                AuditOrgRef(id=log.organization_id, name=org_name or f"Organization {log.organization_id}")
                if log.organization_id is not None
                else None
            ),
            actor=(
                AuditActorRef(id=actor.id, full_name=actor.full_name, email=actor.email)
                if actor is not None
                else None
            ),
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            summary=log.summary,
            metadata=log.metadata_,
            ip_address=log.ip_address,
            request_id=log.request_id,
            created_at=log.created_at,
        )
        for log, org_name, actor in rows
    ]
    return Page.create(items=items, page=page, page_size=page_size, total=total)
