"""Authentication, registration, account security, and Super Admin bootstrap service."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock, utcnow
from app.core.config import Settings
from app.core.enums import MemberRole, SystemRole
from app.core.errors import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ErrorCode,
    ValidationAppError,
)
from app.core.security import (
    AccessTokenClaims,
    create_access_token,
    create_csrf_token,
    hash_password,
    password_needs_rehash,
    validate_password_policy,
    verify_dummy_password,
    verify_password,
)
from app.models.auth import RevokedToken
from app.models.identity import Organization, OrganizationMember, User
from app.schemas.auth import AuthContextResponse, MembershipSummary, UserResponse, normalize_email
from app.services.audit_service import record_audit_event

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True, slots=True)
class IssuedSession:
    """Result returned after registration, login, or token issuance."""

    user: User
    context: AuthContextResponse
    access_token: str
    claims: AccessTokenClaims
    csrf_token: str
    expires_in: int


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    """Result of the Super Admin CLI bootstrap command."""

    user_id: int
    email: str
    created: bool
    promoted: bool


def slugify_organization_name(name: str) -> str:
    """Convert an organization name to a URL-safe slug (≤ 100 chars base)."""

    base = _NON_ALNUM_RE.sub("-", name.strip().lower()).strip("-")
    if not base:
        base = "workspace"
    return base[:100].rstrip("-") or "workspace"


def generate_unique_org_slug(db: Session, name: str) -> str:
    """Return a unique slug derived from ``name``, appending a suffix on collisions."""

    base = slugify_organization_name(name)
    existing = db.execute(select(Organization.id).where(Organization.slug == base)).scalar_one_or_none()
    if existing is None:
        return base

    for counter in range(2, 100):
        candidate = f"{base[:110]}-{counter}"
        found = db.execute(
            select(Organization.id).where(Organization.slug == candidate)
        ).scalar_one_or_none()
        if found is None:
            return candidate

    return f"{base[:100]}-{secrets.token_hex(4)}"


def build_auth_context(db: Session, user: User) -> AuthContextResponse:
    """Build ``AuthContextResponse`` with the user profile and organization memberships."""

    rows = db.execute(
        select(OrganizationMember, Organization)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(OrganizationMember.user_id == user.id)
        .order_by(Organization.name.asc(), Organization.id.asc())
    ).all()

    memberships = [
        MembershipSummary(
            organization_id=org.id,
            organization_name=org.name,
            organization_slug=org.slug,
            role=MemberRole(membership.role),
        )
        for membership, org in rows
    ]

    user_resp = UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        system_role=SystemRole(user.system_role),
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )
    return AuthContextResponse(user=user_resp, memberships=memberships)


def _issue_session(
    db: Session,
    user: User,
    settings: Settings,
    *,
    clock: Clock = utcnow,
) -> IssuedSession:
    token, claims = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        secret_key=settings.secret_key,
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        expires_minutes=settings.access_token_expire_minutes,
        clock=clock,
    )
    csrf_token = create_csrf_token(jti=claims.jti, secret_key=settings.secret_key)
    context = build_auth_context(db, user)
    return IssuedSession(
        user=user,
        context=context,
        access_token=token,
        claims=claims,
        csrf_token=csrf_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


def _assert_password_policy(password: str, *, field: str) -> None:
    policy_errors = validate_password_policy(password)
    if policy_errors:
        raise ValidationAppError(
            "Request validation failed.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[{"field": field, "message": msg} for msg in policy_errors],
        )


def register_user_and_organization(
    db: Session,
    *,
    full_name: str,
    email: str,
    password: str,
    organization_name: str,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> IssuedSession:
    """Atomically register a regular user, create their organization, and assign Administrator."""

    _assert_password_policy(password, field="password")
    normalized_email = normalize_email(email)

    existing = db.execute(
        select(User.id).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "An account with this email address already exists.",
            code=ErrorCode.EMAIL_ALREADY_REGISTERED,
            details=[{"field": "email", "message": "Email is already registered."}],
        )

    now = clock()
    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        system_role=SystemRole.USER.value,
        is_active=True,
        token_version=0,
        last_login_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "An account with this email address already exists.",
            code=ErrorCode.EMAIL_ALREADY_REGISTERED,
            details=[{"field": "email", "message": "Email is already registered."}],
        ) from exc

    org_slug = generate_unique_org_slug(db, organization_name)
    organization = Organization(
        name=organization_name.strip(),
        slug=org_slug,
        created_by_id=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(organization)
    db.flush()

    membership = OrganizationMember(
        organization_id=organization.id,
        user_id=user.id,
        role=MemberRole.ADMINISTRATOR.value,
        created_at=now,
        updated_at=now,
    )
    db.add(membership)
    db.flush()

    record_audit_event(
        db,
        action="auth.register",
        summary=f"User {user.email} registered and created organization '{organization.name}'.",
        organization_id=organization.id,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={"organization_id": organization.id},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    record_audit_event(
        db,
        action="organization.created",
        summary=f"Organization '{organization.name}' created.",
        organization_id=organization.id,
        actor_user_id=user.id,
        entity_type="organization",
        entity_id=organization.id,
        metadata={"name": organization.name, "slug": organization.slug},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()

    return _issue_session(db, user, settings, clock=clock)


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    settings: Settings,
    audit_action: str = "auth.login",
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> IssuedSession:
    """Verify credentials securely (dummy Argon2id check for unknown emails) and issue session."""

    normalized_email = email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()

    if user is None:
        verify_dummy_password(password)
        raise AuthenticationError(
            "Email or password is incorrect.",
            code=ErrorCode.INVALID_CREDENTIALS,
        )

    if not verify_password(password, user.password_hash) or not user.is_active:
        raise AuthenticationError(
            "Email or password is incorrect.",
            code=ErrorCode.INVALID_CREDENTIALS,
        )

    now = clock()
    user.last_login_at = now
    user.updated_at = now
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    summary = (
        f"Bearer access token issued for {user.email}."
        if audit_action == "auth.token_issued"
        else f"User {user.email} signed in."
    )
    record_audit_event(
        db,
        action=audit_action,
        summary=summary,
        organization_id=None,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()

    return _issue_session(db, user, settings, clock=clock)


def revoke_token_idempotent(
    db: Session,
    *,
    claims: AccessTokenClaims,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> None:
    """Insert ``claims.jti`` into ``revoked_tokens`` idempotently and audit logout."""

    now = clock()
    if claims.expires_at <= now:
        return

    user = db.get(User, claims.user_id)
    if user is None:
        return

    existing = db.execute(
        select(RevokedToken.jti).where(RevokedToken.jti == claims.jti)
    ).scalar_one_or_none()

    if existing is None:
        db.add(
            RevokedToken(
                jti=claims.jti,
                user_id=user.id,
                expires_at=claims.expires_at,
                revoked_at=now,
            )
        )
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return

    record_audit_event(
        db,
        action="auth.logout",
        summary=f"User {user.email} signed out.",
        organization_id=None,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()


def update_user_profile(
    db: Session,
    *,
    user: User,
    full_name: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> AuthContextResponse:
    """Update the authenticated user's ``full_name`` and audit the change."""

    cleaned = full_name.strip()
    changed_fields: list[str] = []
    if cleaned != user.full_name:
        user.full_name = cleaned
        user.updated_at = clock()
        changed_fields.append("full_name")

    record_audit_event(
        db,
        action="auth.profile_updated",
        summary=f"User {user.email} updated profile.",
        organization_id=None,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={"changed_fields": changed_fields},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()
    return build_auth_context(db, user)


def change_user_password(
    db: Session,
    *,
    user: User,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    clock: Clock = utcnow,
) -> None:
    """Verify current password, enforce policy, rotate hash, and invalidate all tokens."""

    if not verify_password(current_password, user.password_hash):
        raise BadRequestError(
            "Current password is incorrect.",
            code=ErrorCode.CURRENT_PASSWORD_INVALID,
            details=[{"field": "current_password", "message": "Current password is incorrect."}],
        )

    if new_password == current_password:
        raise ValidationAppError(
            "Request validation failed.",
            code=ErrorCode.VALIDATION_ERROR,
            details=[
                {
                    "field": "new_password",
                    "message": "New password must be different from the current password.",
                }
            ],
        )

    _assert_password_policy(new_password, field="new_password")

    user.password_hash = hash_password(new_password)
    user.token_version = user.token_version + 1
    user.updated_at = clock()

    record_audit_event(
        db,
        action="auth.password_changed",
        summary=f"User {user.email} changed password; all active sessions invalidated.",
        organization_id=None,
        actor_user_id=user.id,
        entity_type="user",
        entity_id=user.id,
        metadata={},
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    db.commit()


def bootstrap_super_admin(
    db: Session,
    *,
    email: str,
    password: str | None = None,
    full_name: str = "Platform Administrator",
    clock: Clock = utcnow,
) -> BootstrapResult:
    """Create or promote a global Super Admin account via CLI (D2, OPS-04)."""

    normalized_email = normalize_email(email)
    user = db.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()
    now = clock()

    if user is None:
        if password is None:
            raise ValidationAppError(
                "Password is required when creating a new Super Admin account.",
                code=ErrorCode.VALIDATION_ERROR,
                details=[{"field": "password", "message": "Password is required."}],
            )
        _assert_password_policy(password, field="password")
        cleaned_name = full_name.strip()
        if len(cleaned_name) < 2 or len(cleaned_name) > 150:
            raise ValidationAppError(
                "Full name must be between 2 and 150 characters.",
                code=ErrorCode.VALIDATION_ERROR,
                details=[{"field": "full_name", "message": "Full name must be 2–150 characters."}],
            )
        user = User(
            email=normalized_email,
            password_hash=hash_password(password),
            full_name=cleaned_name,
            system_role=SystemRole.SUPER_ADMIN.value,
            is_active=True,
            token_version=0,
            created_at=now,
            updated_at=now,
        )
        db.add(user)
        db.flush()
        record_audit_event(
            db,
            action="user.system_role_changed",
            summary=f"Super Admin account {user.email} bootstrapped via CLI.",
            organization_id=None,
            actor_user_id=None,
            entity_type="user",
            entity_id=user.id,
            metadata={"email": user.email, "from_role": None, "to_role": SystemRole.SUPER_ADMIN.value},
        )
        db.commit()
        return BootstrapResult(user_id=user.id, email=user.email, created=True, promoted=False)

    previous_role = user.system_role
    changed = False
    if user.system_role != SystemRole.SUPER_ADMIN.value:
        user.system_role = SystemRole.SUPER_ADMIN.value
        changed = True
    if not user.is_active:
        user.is_active = True
        changed = True
    if password is not None:
        _assert_password_policy(password, field="password")
        user.password_hash = hash_password(password)
        user.token_version = user.token_version + 1
        changed = True

    if changed:
        user.updated_at = now
        record_audit_event(
            db,
            action="user.system_role_changed",
            summary=f"User {user.email} promoted to Super Admin via CLI.",
            organization_id=None,
            actor_user_id=None,
            entity_type="user",
            entity_id=user.id,
            metadata={
                "email": user.email,
                "from_role": previous_role,
                "to_role": SystemRole.SUPER_ADMIN.value,
            },
        )
        db.commit()

    return BootstrapResult(
        user_id=user.id,
        email=user.email,
        created=False,
        promoted=(previous_role != SystemRole.SUPER_ADMIN.value),
    )
