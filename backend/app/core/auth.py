"""Authentication, CSRF, cookie transport, and RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from fastapi import Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.deps import get_app_settings, get_db
from app.core.enums import MemberRole, SystemRole
from app.core.errors import AuthenticationError, BadRequestError, ErrorCode, ForbiddenError, NotFoundError
from app.core.security import AccessTokenClaims, decode_access_token, verify_csrf_token
from app.models.auth import RevokedToken
from app.models.identity import Organization, OrganizationMember, User
from app.services.audit_service import set_log_context

ACCESS_COOKIE_NAME = "datasync_access_token"
CSRF_COOKIE_NAME = "datasync_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
ORG_HEADER_NAME = "X-Organization-Id"

UNSAFE_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

AuthTransport = Literal["bearer", "cookie"]
EffectiveRole = Literal["super_admin", "administrator", "analyst", "viewer"]


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Verified user identity resolved from a Bearer JWT or session cookie."""

    user: User
    claims: AccessTokenClaims
    transport: AuthTransport

    @property
    def is_super_admin(self) -> bool:
        return self.user.system_role == SystemRole.SUPER_ADMIN.value


@dataclass(frozen=True, slots=True)
class OrganizationContext:
    """Verified organization scope and effective caller role for a request."""

    organization_id: int
    organization: Organization
    role: EffectiveRole
    principal: AuthenticatedPrincipal


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Attach HttpOnly session JWT cookie and readable CSRF cookie."""

    max_age = settings.access_token_expire_minutes * 60
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=max_age,
        httponly=True,
        secure=bool(settings.cookie_secure),
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=bool(settings.cookie_secure),
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Expire both auth cookies using matching flags and path."""

    for cookie_name, is_httponly in ((ACCESS_COOKIE_NAME, True), (CSRF_COOKIE_NAME, False)):
        response.delete_cookie(
            key=cookie_name,
            path="/",
            httponly=is_httponly,
            secure=bool(settings.cookie_secure),
            samesite="lax",
        )


def extract_token_from_request(request: Request) -> tuple[str | None, AuthTransport | None]:
    """Extract JWT from ``Authorization: Bearer`` (precedence) or session cookie."""

    auth_header = request.headers.get("authorization")
    if auth_header is not None:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip(), "bearer"
        raise AuthenticationError(
            "Authentication token is invalid.",
            code=ErrorCode.TOKEN_INVALID,
        )

    cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token, "cookie"

    return None, None


def enforce_csrf_for_cookie_request(
    request: Request,
    *,
    claims: AccessTokenClaims,
    transport: AuthTransport,
    settings: Settings,
) -> None:
    """Require a valid ``jti``-bound double-submit CSRF token for unsafe cookie calls."""

    if transport != "cookie":
        return
    if request.method.upper() not in UNSAFE_HTTP_METHODS:
        return

    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
    header_csrf = request.headers.get(CSRF_HEADER_NAME)
    if not verify_csrf_token(
        cookie_token=cookie_csrf,
        header_token=header_csrf,
        jti=claims.jti,
        secret_key=settings.secret_key,
    ):
        raise ForbiddenError(
            "CSRF token verification failed.",
            code=ErrorCode.CSRF_FAILED,
        )


def require_auth(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthenticatedPrincipal:
    """Authenticate the caller via Bearer JWT or session cookie and validate revocation state."""

    token, transport = extract_token_from_request(request)
    if token is None or transport is None:
        raise AuthenticationError(
            "Authentication required.",
            code=ErrorCode.AUTHENTICATION_REQUIRED,
        )

    claims = decode_access_token(
        token,
        secret_key=settings.secret_key,
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )

    enforce_csrf_for_cookie_request(
        request,
        claims=claims,
        transport=transport,
        settings=settings,
    )

    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError(
            "Authentication token has been revoked.",
            code=ErrorCode.TOKEN_REVOKED,
        )

    if claims.token_version != user.token_version:
        raise AuthenticationError(
            "Authentication token has been revoked.",
            code=ErrorCode.TOKEN_REVOKED,
        )

    revoked = db.execute(
        select(RevokedToken.jti).where(RevokedToken.jti == claims.jti)
    ).scalar_one_or_none()
    if revoked is not None:
        raise AuthenticationError(
            "Authentication token has been revoked.",
            code=ErrorCode.TOKEN_REVOKED,
        )

    set_log_context(actor_user_id=user.id)
    return AuthenticatedPrincipal(user=user, claims=claims, transport=transport)


def require_super_admin(
    principal: AuthenticatedPrincipal = Depends(require_auth),
) -> AuthenticatedPrincipal:
    """Authorize platform-level Super Admin callers only."""

    if not principal.is_super_admin:
        raise ForbiddenError(
            "Super Admin access is required.",
            code=ErrorCode.FORBIDDEN,
        )
    return principal


def parse_organization_id_header(request: Request) -> int:
    """Parse and validate a positive integer ``X-Organization-Id`` header."""

    raw = request.headers.get(ORG_HEADER_NAME)
    if raw is None or not raw.strip():
        raise BadRequestError(
            "The X-Organization-Id header is required.",
            code=ErrorCode.ORGANIZATION_REQUIRED,
        )
    stripped = raw.strip()
    if not stripped.isdigit():
        raise BadRequestError(
            "The X-Organization-Id header must be a positive integer.",
            code=ErrorCode.ORGANIZATION_REQUIRED,
        )
    org_id = int(stripped)
    if org_id <= 0:
        raise BadRequestError(
            "The X-Organization-Id header must be a positive integer.",
            code=ErrorCode.ORGANIZATION_REQUIRED,
        )
    return org_id


def get_org_context(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> OrganizationContext:
    """Resolve and authorize the active organization context from ``X-Organization-Id``."""

    org_id = parse_organization_id_header(request)

    if principal.is_super_admin:
        org = db.get(Organization, org_id)
        if org is None:
            raise NotFoundError(
                "Organization not found.",
                code=ErrorCode.NOT_FOUND,
            )
        set_log_context(organization_id=org.id)
        return OrganizationContext(
            organization_id=org.id,
            organization=org,
            role="super_admin",
            principal=principal,
        )

    row = db.execute(
        select(OrganizationMember, Organization)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == principal.user.id,
        )
    ).one_or_none()
    if row is None:
        raise ForbiddenError(
            "You do not have access to this organization.",
            code=ErrorCode.ORGANIZATION_ACCESS_DENIED,
        )

    membership, org = row
    set_log_context(organization_id=org.id)
    role: EffectiveRole = membership.role  # type: ignore[assignment]
    return OrganizationContext(
        organization_id=org.id,
        organization=org,
        role=role,
        principal=principal,
    )


def require_org_role(*allowed_roles: MemberRole) -> Callable[..., OrganizationContext]:
    """Return a dependency requiring one of ``allowed_roles`` (or Super Admin)."""

    allowed_values = {role.value for role in allowed_roles}

    def _checker(context: OrganizationContext = Depends(get_org_context)) -> OrganizationContext:
        if context.role == "super_admin" or context.role in allowed_values:
            return context
        raise ForbiddenError(
            "You do not have permission to perform this action in this organization.",
            code=ErrorCode.FORBIDDEN,
        )

    return _checker
