"""Super Admin platform user management service (05-api-blueprint.md §5.3)."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedPrincipal
from app.core.clock import Clock, utcnow
from app.core.enums import SortOrder, SystemRole
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.core.pagination import (
    Page,
    escape_like,
    normalize_search_query,
    resolve_sort_column,
)
from app.models.identity import User
from app.schemas.users import UserAdminOut
from app.services.audit_service import record_audit_event

USER_SORT_ALLOWLIST = {
    "full_name": User.full_name,
    "email": User.email,
    "created_at": User.created_at,
    "last_login_at": User.last_login_at,
}


def _to_admin_out(user: User) -> UserAdminOut:
    return UserAdminOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        system_role=SystemRole(user.system_role),
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def list_users(
    db: Session,
    *,
    q: str | None = None,
    system_role: SystemRole | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "full_name",
    sort_order: SortOrder = SortOrder.ASC,
) -> Page[UserAdminOut]:
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=USER_SORT_ALLOWLIST,
        default_key="full_name",
        sort_order=sort_order,
    )

    stmt = select(User)
    if search:
        pattern = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                User.full_name.like(pattern, escape="!"),
                User.email.like(pattern, escape="!"),
            )
        )
    if system_role is not None:
        stmt = stmt.where(User.system_role == system_role.value)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, User.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).scalars().all()
    return Page.create(
        items=[_to_admin_out(u) for u in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def update_user(
    db: Session,
    *,
    actor: AuthenticatedPrincipal,
    target_user_id: int,
    fields_set: set[str],
    full_name: str | None = None,
    system_role: SystemRole | None = None,
    is_active: bool | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> UserAdminOut:
    target = db.get(User, target_user_id)
    if target is None:
        raise NotFoundError("User not found.", code=ErrorCode.NOT_FOUND)

    # Guard self-deactivation explicitly.
    if "is_active" in fields_set and is_active is False and target.id == actor.user.id:
        raise ConflictError(
            "You cannot deactivate your own account.",
            code=ErrorCode.CANNOT_DEACTIVATE_SELF,
        )

    demoting_sa = (
        "system_role" in fields_set
        and system_role is not None
        and target.system_role == SystemRole.SUPER_ADMIN.value
        and system_role != SystemRole.SUPER_ADMIN
    )
    deactivating_sa = (
        "is_active" in fields_set
        and is_active is False
        and target.system_role == SystemRole.SUPER_ADMIN.value
        and target.is_active is True
    )
    if demoting_sa or deactivating_sa:
        # Lock active Super Admin rows inside the transaction to prevent concurrent demotion.
        active_sas = list(
            db.execute(
                select(User.id)
                .where(
                    User.system_role == SystemRole.SUPER_ADMIN.value,
                    User.is_active.is_(True),
                )
                .with_for_update()
            ).scalars().all()
        )
        if len(active_sas) <= 1 and target.id in active_sas:
            raise ConflictError(
                "At least one active Super Admin must remain.",
                code=ErrorCode.LAST_SUPER_ADMIN,
            )

    now = clock()
    changed_any = False

    if "full_name" in fields_set and full_name is not None and full_name != target.full_name:
        target.full_name = full_name
        changed_any = True
        record_audit_event(
            db,
            action="user.profile_updated",
            summary=f"Updated profile for {target.email}.",
            organization_id=None,
            actor_user_id=actor.user.id,
            entity_type="user",
            entity_id=target.id,
            metadata={"changed_fields": ["full_name"]},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    if "system_role" in fields_set and system_role is not None and system_role.value != target.system_role:
        from_role = target.system_role
        target.system_role = system_role.value
        changed_any = True
        record_audit_event(
            db,
            action="user.system_role_changed",
            summary=f"Changed system role for {target.email} from {from_role} to {system_role.value}.",
            organization_id=None,
            actor_user_id=actor.user.id,
            entity_type="user",
            entity_id=target.id,
            metadata={"email": target.email, "from_role": from_role, "to_role": system_role.value},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    if "is_active" in fields_set and is_active is not None and is_active != target.is_active:
        target.is_active = is_active
        changed_any = True
        if not is_active:
            # Invalidate all existing access tokens (Bearer and cookie) immediately.
            target.token_version = target.token_version + 1
            audit_action = "user.deactivated"
            summary = f"Deactivated user {target.email}; all active sessions invalidated."
        else:
            audit_action = "user.activated"
            summary = f"Reactivated user {target.email}."
        record_audit_event(
            db,
            action=audit_action,
            summary=summary,
            organization_id=None,
            actor_user_id=actor.user.id,
            entity_type="user",
            entity_id=target.id,
            metadata={"email": target.email},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )

    if changed_any:
        target.updated_at = now
        db.commit()

    return _to_admin_out(target)
