"""Authentication and self-service account endpoints (05-api-blueprint.md §4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import (
    ACCESS_COOKIE_NAME,
    AuthenticatedPrincipal,
    AuthTransport,
    clear_auth_cookies,
    enforce_csrf_for_cookie_request,
    require_auth,
    set_auth_cookies,
)
from app.core.config import Settings
from app.core.deps import get_app_settings, get_client_ip, get_db, get_request_id
from app.core.errors import AuthenticationError, RateLimitedError
from app.core.middleware import validate_request_origin
from app.core.rate_limit import RateLimiter, RateLimitRule, build_default_rules
from app.core.security import decode_access_token
from app.db.session import get_session_factory
from app.schemas.auth import (
    AuthContextResponse,
    ChangePasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services.audit_service import record_standalone_audit_event
from app.services.auth_service import (
    authenticate_user,
    build_auth_context,
    change_user_password,
    register_user_and_organization,
    revoke_token_idempotent,
    update_user_profile,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


def _session_factory_for_request(request: Request):
    return getattr(request.app.state, "session_factory", None) or get_session_factory()


def _enforce_rate_limit(
    request: Request,
    db: Session,
    *,
    settings: Settings,
    rule: RateLimitRule,
    identifier: str,
    actor_user_id: int | None = None,
    message: str = "Too many requests. Please try again later.",
) -> None:
    """Increment a rate-limit bucket, commit it, and audit rejections independently."""

    limiter = RateLimiter(secret_key=settings.secret_key)
    result = limiter.check_and_increment(db, rule=rule, identifier=identifier)
    db.commit()
    if not result.allowed:
        record_standalone_audit_event(
            _session_factory_for_request(request),
            action="auth.rate_limited",
            summary=f"Rate limit exceeded for bucket '{rule.bucket}'.",
            organization_id=None,
            actor_user_id=actor_user_id,
            entity_type=None,
            entity_id=None,
            metadata={"bucket": rule.bucket},
            ip_address=get_client_ip(request),
            user_agent=_user_agent(request),
            request_id=get_request_id(request),
        )
        raise RateLimitedError(message, retry_after_seconds=result.retry_after_seconds)


def _record_login_failure(
    request: Request,
    *,
    email: str,
    ip_address: str,
    request_id: str,
) -> None:
    record_standalone_audit_event(
        _session_factory_for_request(request),
        action="auth.login_failed",
        summary=f"Failed authentication attempt for '{email}'.",
        organization_id=None,
        actor_user_id=None,
        entity_type=None,
        entity_id=None,
        metadata={"email": email},
        ip_address=ip_address,
        user_agent=_user_agent(request),
        request_id=request_id,
    )


@router.post(
    "/register",
    response_model=AuthContextResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user and organization",
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthContextResponse:
    validate_request_origin(request, settings.cors_origins)
    client_ip = get_client_ip(request)
    rules = build_default_rules(settings)
    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["register_ip"],
        identifier=client_ip,
        message="Too many registration attempts. Please try again later.",
    )

    issued = register_user_and_organization(
        db,
        full_name=payload.full_name,
        email=payload.email,
        password=payload.password,
        organization_name=payload.organization_name,
        settings=settings,
        ip_address=client_ip,
        user_agent=_user_agent(request),
        request_id=get_request_id(request),
    )
    set_auth_cookies(
        response,
        access_token=issued.access_token,
        csrf_token=issued.csrf_token,
        settings=settings,
    )
    return issued.context


@router.post(
    "/login",
    response_model=AuthContextResponse,
    status_code=status.HTTP_200_OK,
    summary="Sign in with browser cookies and CSRF token",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> AuthContextResponse:
    validate_request_origin(request, settings.cors_origins)
    client_ip = get_client_ip(request)
    req_id = get_request_id(request)
    rules = build_default_rules(settings)

    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["login_ip"],
        identifier=client_ip,
        message="Too many sign-in attempts. Please try again later.",
    )
    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["login_email"],
        identifier=f"{client_ip}:{payload.email}",
        message="Too many sign-in attempts. Please try again later.",
    )

    try:
        issued = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
            settings=settings,
            audit_action="auth.login",
            ip_address=client_ip,
            user_agent=_user_agent(request),
            request_id=req_id,
        )
    except AuthenticationError:
        _record_login_failure(
            request,
            email=payload.email,
            ip_address=client_ip,
            request_id=req_id,
        )
        raise

    set_auth_cookies(
        response,
        access_token=issued.access_token,
        csrf_token=issued.csrf_token,
        settings=settings,
    )
    return issued.context


@router.post(
    "/token",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Obtain a Bearer JWT access token for API clients",
)
def issue_token(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    validate_request_origin(request, settings.cors_origins)
    client_ip = get_client_ip(request)
    req_id = get_request_id(request)
    rules = build_default_rules(settings)

    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["login_ip"],
        identifier=client_ip,
        message="Too many sign-in attempts. Please try again later.",
    )
    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["login_email"],
        identifier=f"{client_ip}:{payload.email}",
        message="Too many sign-in attempts. Please try again later.",
    )

    try:
        issued = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
            settings=settings,
            audit_action="auth.token_issued",
            ip_address=client_ip,
            user_agent=_user_agent(request),
            request_id=req_id,
        )
    except AuthenticationError:
        _record_login_failure(
            request,
            email=payload.email,
            ip_address=client_ip,
            request_id=req_id,
        )
        raise

    return TokenResponse(
        access_token=issued.access_token,
        token_type="bearer",
        expires_in=issued.expires_in,
    )


def _extract_logout_token(request: Request) -> tuple[str | None, AuthTransport | None]:
    """Lenient token extraction for logout (Authorization still takes precedence)."""

    auth_header = request.headers.get("authorization")
    if auth_header is not None:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip(), "bearer"
        return None, None

    cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token, "cookie"
    return None, None


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke current token (if valid) and clear auth cookies",
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    token, transport = _extract_logout_token(request)
    if token is not None and transport is not None:
        try:
            claims = decode_access_token(
                token,
                secret_key=settings.secret_key,
                issuer=settings.jwt_issuer,
                audience=settings.jwt_audience,
            )
        except AuthenticationError:
            claims = None

        if claims is not None:
            # Valid cookie-authenticated logout still requires a matching CSRF token.
            enforce_csrf_for_cookie_request(
                request,
                claims=claims,
                transport=transport,
                settings=settings,
            )
            revoke_token_idempotent(
                db,
                claims=claims,
                ip_address=get_client_ip(request),
                user_agent=_user_agent(request),
                request_id=get_request_id(request),
            )

    clear_auth_cookies(response, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get(
    "/me",
    response_model=AuthContextResponse,
    status_code=status.HTTP_200_OK,
    summary="Return the authenticated user's profile and memberships",
)
def get_me(
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AuthContextResponse:
    return build_auth_context(db, principal.user)


@router.patch(
    "/me",
    response_model=AuthContextResponse,
    status_code=status.HTTP_200_OK,
    summary="Update the authenticated user's display name",
)
def update_me(
    payload: ProfileUpdateRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AuthContextResponse:
    return update_user_profile(
        db,
        user=principal.user,
        full_name=payload.full_name,
        ip_address=get_client_ip(request),
        user_agent=_user_agent(request),
        request_id=get_request_id(request),
    )


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change password and invalidate all active tokens",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    rules = build_default_rules(settings)
    _enforce_rate_limit(
        request,
        db,
        settings=settings,
        rule=rules["password_change"],
        identifier=str(principal.user.id),
        actor_user_id=principal.user.id,
        message="Too many password change attempts. Please try again later.",
    )

    change_user_password(
        db,
        user=principal.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
        user_agent=_user_agent(request),
        request_id=get_request_id(request),
    )
    clear_auth_cookies(response, settings=settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
