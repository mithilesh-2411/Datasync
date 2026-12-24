"""Organization and membership management service (05-api-blueprint.md §5.1–5.2)."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedPrincipal
from app.core.clock import Clock, utcnow
from app.core.enums import ExceptionStatus, MemberRole, SortOrder, SystemRole
from app.core.errors import (
    ConflictError,
    ErrorCode,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.pagination import (
    Page,
    escape_like,
    normalize_search_query,
    resolve_sort_column,
)
from app.models.exceptions import ExceptionRecord
from app.models.identity import Organization, OrganizationMember, User
from app.schemas.auth import normalize_email
from app.schemas.organizations import (
    MemberOut,
    OrganizationCreatorSummary,
    OrganizationDetail,
    OrganizationSummary,
)
from app.services.audit_service import record_audit_event
from app.services.auth_service import generate_unique_org_slug

ACTIVE_EXCEPTION_STATUSES = (
    ExceptionStatus.OPEN.value,
    ExceptionStatus.IN_PROGRESS.value,
    ExceptionStatus.REOPENED.value,
)

ORG_SORT_ALLOWLIST = {
    "name": Organization.name,
    "created_at": Organization.created_at,
}

MEMBER_SORT_ALLOWLIST = {
    "full_name": User.full_name,
    "email": User.email,
    "role": OrganizationMember.role,
    "created_at": OrganizationMember.created_at,
}


def _resolve_org_access(
    db: Session,
    principal: AuthenticatedPrincipal,
    org_id: int,
    *,
    require_admin: bool = False,
) -> tuple[Organization, str]:
    """Resolve an organization by path ID and enforce membership / admin rules.

    Non-members always receive ``404 not_found`` so foreign organization IDs are
    never disclosed. Members lacking ``administrator`` on a write receive
    ``403 forbidden``.
    """

    org = db.get(Organization, org_id)
    if org is None:
        raise NotFoundError("Organization not found.", code=ErrorCode.NOT_FOUND)

    if principal.is_super_admin:
        return org, SystemRole.SUPER_ADMIN.value

    membership = db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == principal.user.id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFoundError("Organization not found.", code=ErrorCode.NOT_FOUND)

    if require_admin and membership.role != MemberRole.ADMINISTRATOR.value:
        raise ForbiddenError(
            "Organization Administrator access is required.",
            code=ErrorCode.FORBIDDEN,
        )
    return org, membership.role


def _build_org_detail(db: Session, org: Organization, role: str) -> OrganizationDetail:
    creator = db.get(User, org.created_by_id)
    creator_name = creator.full_name if creator is not None else "Unknown"
    member_count = int(
        db.execute(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org.id
            )
        ).scalar_one()
    )
    return OrganizationDetail(
        id=org.id,
        name=org.name,
        slug=org.slug,
        description=org.description,
        role=role,
        created_at=org.created_at,
        updated_at=org.updated_at,
        created_by=OrganizationCreatorSummary(id=org.created_by_id, full_name=creator_name),
        member_count=member_count,
    )


def _member_to_out(membership: OrganizationMember, user: User) -> MemberOut:
    return MemberOut(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=MemberRole(membership.role),
        is_active=user.is_active,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
    )


def list_organizations(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "name",
    sort_order: SortOrder = SortOrder.ASC,
) -> Page[OrganizationSummary]:
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=ORG_SORT_ALLOWLIST,
        default_key="name",
        sort_order=sort_order,
    )

    if principal.is_super_admin:
        stmt = select(Organization)
        if search:
            pattern = f"%{escape_like(search)}%"
            stmt = stmt.where(
                or_(
                    Organization.name.like(pattern, escape="!"),
                    Organization.slug.like(pattern, escape="!"),
                    Organization.description.like(pattern, escape="!"),
                )
            )
        total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        rows = db.execute(
            stmt.order_by(order_clause, Organization.id.asc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        ).scalars().all()
        items = [
            OrganizationSummary(
                id=org.id,
                name=org.name,
                slug=org.slug,
                description=org.description,
                role=SystemRole.SUPER_ADMIN.value,
                created_at=org.created_at,
                updated_at=org.updated_at,
            )
            for org in rows
        ]
        return Page.create(items=items, page=page, page_size=page_size, total=total)

    stmt = (
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == principal.user.id)
    )
    if search:
        pattern = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                Organization.name.like(pattern, escape="!"),
                Organization.slug.like(pattern, escape="!"),
                Organization.description.like(pattern, escape="!"),
            )
        )
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, Organization.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [
        OrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            description=org.description,
            role=role,
            created_at=org.created_at,
            updated_at=org.updated_at,
        )
        for org, role in rows
    ]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def create_organization(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    name: str,
    description: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> OrganizationDetail:
    # Only Super Admin or an existing Administrator of at least one org can create a new org.
    if not principal.is_super_admin:
        has_admin = db.execute(
            select(OrganizationMember.id)
            .where(
                OrganizationMember.user_id == principal.user.id,
                OrganizationMember.role == MemberRole.ADMINISTRATOR.value,
            )
            .limit(1)
        ).scalar_one_or_none()
        if has_admin is None:
            raise ForbiddenError(
                "Only a Super Admin or an existing organization Administrator can create an organization.",
                code=ErrorCode.FORBIDDEN,
            )

    now = clock()
    slug = generate_unique_org_slug(db, name)
    org = Organization(
        name=name.strip(),
        slug=slug,
        description=description,
        created_by_id=principal.user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(org)
    db.flush()

    membership = OrganizationMember(
        organization_id=org.id,
        user_id=principal.user.id,
        role=MemberRole.ADMINISTRATOR.value,
        created_at=now,
        updated_at=now,
    )
    db.add(membership)
    db.flush()

    record_audit_event(
        db,
        action="organization.created",
        summary=f"Organization '{org.name}' created.",
        organization_id=org.id,
        actor_user_id=principal.user.id,
        entity_type="organization",
        entity_id=org.id,
        metadata={"name": org.name, "slug": org.slug},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()

    effective_role = (
        SystemRole.SUPER_ADMIN.value
        if principal.is_super_admin
        else MemberRole.ADMINISTRATOR.value
    )
    return _build_org_detail(db, org, effective_role)


def get_organization_detail(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
) -> OrganizationDetail:
    org, role = _resolve_org_access(db, principal, org_id, require_admin=False)
    return _build_org_detail(db, org, role)


def update_organization(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
    fields_set: set[str],
    name: str | None = None,
    description: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> OrganizationDetail:
    org, role = _resolve_org_access(db, principal, org_id, require_admin=True)
    changed_fields: list[str] = []

    if "name" in fields_set and name is not None and name != org.name:
        org.name = name
        changed_fields.append("name")
    if "description" in fields_set and description != org.description:
        org.description = description
        changed_fields.append("description")

    if changed_fields:
        org.updated_at = clock()

    record_audit_event(
        db,
        action="organization.updated",
        summary=f"Organization '{org.name}' updated.",
        organization_id=org.id,
        actor_user_id=principal.user.id,
        entity_type="organization",
        entity_id=org.id,
        metadata={"changed_fields": changed_fields},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _build_org_detail(db, org, role)


def list_members(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
    q: str | None = None,
    role_filter: MemberRole | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "full_name",
    sort_order: SortOrder = SortOrder.ASC,
) -> Page[MemberOut]:
    _resolve_org_access(db, principal, org_id, require_admin=False)
    search = normalize_search_query(q)
    order_clause = resolve_sort_column(
        sort_by,
        allowlist=MEMBER_SORT_ALLOWLIST,
        default_key="full_name",
        sort_order=sort_order,
    )

    stmt = (
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(OrganizationMember.organization_id == org_id)
    )
    if search:
        pattern = f"%{escape_like(search)}%"
        stmt = stmt.where(
            or_(
                User.full_name.like(pattern, escape="!"),
                User.email.like(pattern, escape="!"),
            )
        )
    if role_filter is not None:
        stmt = stmt.where(OrganizationMember.role == role_filter.value)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(order_clause, OrganizationMember.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [_member_to_out(membership, user) for membership, user in rows]
    return Page.create(items=items, page=page, page_size=page_size, total=total)


def add_member(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
    email: str,
    role: MemberRole,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> MemberOut:
    org, _ = _resolve_org_access(db, principal, org_id, require_admin=True)
    normalized_email = normalize_email(email)

    target_user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()
    if target_user is None:
        raise NotFoundError(
            "No registered account uses this email address.",
            code=ErrorCode.USER_NOT_FOUND,
            details=[{"field": "email", "message": "No registered account uses this email. Ask them to register first."}],
        )
    if not target_user.is_active:
        raise ValidationAppError(
            "Inactive accounts cannot be added to an organization.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[{"field": "email", "message": "This user account is inactive."}],
        )

    existing = db.execute(
        select(OrganizationMember.id).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == target_user.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "This user is already a member of the organization.",
            code=ErrorCode.MEMBER_ALREADY_EXISTS,
            details=[{"field": "email", "message": "User is already a member."}],
        )

    now = clock()
    membership = OrganizationMember(
        organization_id=org.id,
        user_id=target_user.id,
        role=role.value,
        created_at=now,
        updated_at=now,
    )
    db.add(membership)
    db.flush()

    record_audit_event(
        db,
        action="member.added",
        summary=f"Added {target_user.email} to '{org.name}' as {role.value}.",
        organization_id=org.id,
        actor_user_id=principal.user.id,
        entity_type="organization_member",
        entity_id=target_user.id,
        metadata={"user_id": target_user.id, "email": target_user.email, "role": role.value},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return _member_to_out(membership, target_user)


def _assert_not_last_admin(memberships: list[OrganizationMember], target: OrganizationMember) -> None:
    if target.role != MemberRole.ADMINISTRATOR.value:
        return
    admin_count = sum(1 for m in memberships if m.role == MemberRole.ADMINISTRATOR.value)
    if admin_count <= 1:
        raise ConflictError(
            "This is the organization's only Administrator. Promote another member first.",
            code=ErrorCode.LAST_ADMINISTRATOR,
        )


def _assert_no_active_exceptions(db: Session, *, org_id: int, user_id: int) -> None:
    active_id = db.execute(
        select(ExceptionRecord.id)
        .where(
            ExceptionRecord.organization_id == org_id,
            ExceptionRecord.assignee_id == user_id,
            ExceptionRecord.status.in_(ACTIVE_EXCEPTION_STATUSES),
        )
        .limit(1)
    ).scalar_one_or_none()
    if active_id is not None:
        raise ConflictError(
            "This member has active assigned exceptions. Reassign or resolve them first.",
            code=ErrorCode.ASSIGNEE_HAS_ACTIVE_EXCEPTIONS,
        )


def change_member_role(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
    target_user_id: int,
    new_role: MemberRole,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> MemberOut:
    org, _ = _resolve_org_access(db, principal, org_id, require_admin=True)

    # Row-lock all membership rows for this organization to prevent concurrent last-admin races.
    locked_memberships = list(
        db.execute(
            select(OrganizationMember)
            .where(OrganizationMember.organization_id == org.id)
            .with_for_update()
        ).scalars().all()
    )
    target = next((m for m in locked_memberships if m.user_id == target_user_id), None)
    if target is None:
        raise NotFoundError("Member not found.", code=ErrorCode.NOT_FOUND)

    target_user = db.get(User, target_user_id)
    if target_user is None:
        raise NotFoundError("Member not found.", code=ErrorCode.NOT_FOUND)

    from_role = target.role
    if new_role.value != from_role:
        if from_role == MemberRole.ADMINISTRATOR.value and new_role != MemberRole.ADMINISTRATOR:
            _assert_not_last_admin(locked_memberships, target)
        if new_role == MemberRole.VIEWER:
            _assert_no_active_exceptions(db, org_id=org.id, user_id=target_user_id)

        target.role = new_role.value
        target.updated_at = clock()

        record_audit_event(
            db,
            action="member.role_changed",
            summary=f"Changed {target_user.email} role in '{org.name}' from {from_role} to {new_role.value}.",
            organization_id=org.id,
            actor_user_id=principal.user.id,
            entity_type="organization_member",
            entity_id=target_user.id,
            metadata={"user_id": target_user.id, "from_role": from_role, "to_role": new_role.value},
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()

    return _member_to_out(target, target_user)


def remove_member(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    org_id: int,
    target_user_id: int,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
) -> None:
    org, _ = _resolve_org_access(db, principal, org_id, require_admin=True)

    locked_memberships = list(
        db.execute(
            select(OrganizationMember)
            .where(OrganizationMember.organization_id == org.id)
            .with_for_update()
        ).scalars().all()
    )
    target = next((m for m in locked_memberships if m.user_id == target_user_id), None)
    if target is None:
        raise NotFoundError("Member not found.", code=ErrorCode.NOT_FOUND)

    _assert_not_last_admin(locked_memberships, target)
    _assert_no_active_exceptions(db, org_id=org.id, user_id=target_user_id)

    target_user = db.get(User, target_user_id)
    email = target_user.email if target_user is not None else str(target_user_id)
    removed_role = target.role

    db.delete(target)
    record_audit_event(
        db,
        action="member.removed",
        summary=f"Removed {email} from '{org.name}'.",
        organization_id=org.id,
        actor_user_id=principal.user.id,
        entity_type="organization_member",
        entity_id=target_user_id,
        metadata={"user_id": target_user_id, "email": email, "role": removed_role},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
