"""Phase 4 end-to-end auth, CSRF, revocation, RBAC, org-isolation, and CLI tests.

Runs against an isolated in-memory SQLite engine using the real Phase 2 ORM
models (with SQLite DDL type compilation adapters for MySQL-specific column
types) so full API workflows execute even when MySQL TEST_DATABASE_URL is not
configured. Live MySQL schema/constraint verification runs separately via
``TEST_DATABASE_URL=... pytest``.
"""

from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.elements import TextClause
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.cli import main as cli_main, run_bootstrap_command
from app.core.auth import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    ORG_HEADER_NAME,
    AuthenticatedPrincipal,
    OrganizationContext,
    get_org_context,
    require_org_role,
    require_super_admin,
)
from app.core.config import Settings
from app.core.deps import get_db
from app.core.enums import MemberRole
from app.core.errors import ErrorCode
from app.core.rate_limit import RateLimiter, RateLimitResult, align_window_start, compute_retry_after_seconds, hash_rate_limit_key
from app.core.security import JWT_ALGORITHM, create_csrf_token, decode_access_token
from app.db.base import Base
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import RateLimitCounter, RevokedToken
from app.models.identity import Organization, OrganizationMember, User

STRONG_SECRET = "k9!mP2vL8qR5xZ1wN4bT7yC3hF6dJ0AbCdEf"
ORIGIN = "http://localhost:8080"
STRONG_PW = "Correct-Horse-7-Battery!"
NEW_PW = "Fresh-Stable-9-Lantern!"


@compiles(mysql.DATETIME, "sqlite")
def _compile_mysql_datetime(type_, compiler, **kw):  # pragma: no cover
    return "DATETIME"


@compiles(mysql.CHAR, "sqlite")
def _compile_mysql_char(type_, compiler, **kw):  # pragma: no cover
    return f"CHAR({type_.length})"


@compiles(mysql.TINYINT, "sqlite")
def _compile_mysql_tinyint(type_, compiler, **kw):  # pragma: no cover
    return "INTEGER"


@compiles(mysql.MEDIUMTEXT, "sqlite")
def _compile_mysql_mediumtext(type_, compiler, **kw):  # pragma: no cover
    return "TEXT"


@compiles(BigInteger, "sqlite")
def _compile_sqlite_bigint(type_, compiler, **kw):  # pragma: no cover
    return "INTEGER"


@compiles(TextClause, "sqlite")
def _compile_sqlite_text_clause(element, compiler, **kw):  # pragma: no cover
    if element.text == "CURRENT_TIMESTAMP(6)":
        return "CURRENT_TIMESTAMP"
    return compiler.visit_textclause(element, **kw)


def _sqlite_check_and_increment(self, db: Session, *, rule, identifier: str) -> RateLimitResult:
    """SQLite-compatible stand-in for MySQL ON DUPLICATE KEY UPDATE."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    window_start = align_window_start(now, rule.window_seconds)
    key_hash = hash_rate_limit_key(identifier, bucket=rule.bucket, secret_key=self._secret_key)
    row = db.execute(
        select(RateLimitCounter).where(
            RateLimitCounter.key_hash == key_hash,
            RateLimitCounter.bucket == rule.bucket,
            RateLimitCounter.window_start == window_start,
        )
    ).scalar_one_or_none()
    if row is None:
        row = RateLimitCounter(
            key_hash=key_hash,
            bucket=rule.bucket,
            window_start=window_start,
            attempt_count=1,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()
    else:
        row.attempt_count += 1
        row.updated_at = now
        db.flush()
    allowed = row.attempt_count <= rule.limit
    remaining = max(0, rule.limit - row.attempt_count)
    retry_after = 0 if allowed else compute_retry_after_seconds(now, window_start, rule.window_seconds)
    return RateLimitResult(
        allowed=allowed,
        bucket=rule.bucket,
        limit=rule.limit,
        current_count=row.attempt_count,
        remaining=remaining,
        window_start=window_start,
        retry_after_seconds=retry_after,
    )


@pytest.fixture()
def env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__,
            Organization.__table__,
            OrganizationMember.__table__,
            RevokedToken.__table__,
            RateLimitCounter.__table__,
            AuditLog.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine, class_=Session, autoflush=False, expire_on_commit=False)

    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key=STRONG_SECRET,
        database_url="sqlite://",
        cors_origins=[ORIGIN],
        rate_limit_register_per_hour=20,
        rate_limit_login_email_per_minute=5,
        rate_limit_login_ip_per_minute=30,
        rate_limit_password_change_per_15_min=5,
    )
    app: FastAPI = create_app(settings, configure_app_logging=False)
    app.state.session_factory = session_factory

    def override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db

    # Test-only routes for RBAC and organization-isolation verification.
    @app.get("/_test/admin-only")
    def _admin_only(principal: AuthenticatedPrincipal = Depends(require_super_admin)):
        return {"user_id": principal.user.id}

    @app.get("/_test/org-read")
    def _org_read(ctx: OrganizationContext = Depends(get_org_context)):
        return {"organization_id": ctx.organization_id, "role": ctx.role}

    @app.post("/_test/org-write")
    def _org_write(ctx: OrganizationContext = Depends(require_org_role(MemberRole.ADMINISTRATOR, MemberRole.ANALYST))):
        return {"organization_id": ctx.organization_id, "role": ctx.role}

    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        yield app, session_factory, settings

    engine.dispose()


def _register(client: TestClient, email: str, org_name: str, full_name: str = "Ada Lovelace", password: str = STRONG_PW):
    return client.post(
        "/api/v1/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "organization_name": org_name,
        },
        headers={"Origin": ORIGIN},
    )


def test_register_creates_user_org_admin_membership_and_audits_atomically(env) -> None:
    app, sf, _ = env
    client = TestClient(app)

    res = _register(client, "  ADA@Acme.Example ", "Acme Analytics")
    assert res.status_code == 201
    body = res.json()
    assert body["user"]["email"] == "ada@acme.example"
    assert body["user"]["system_role"] == "user"
    assert "password_hash" not in body["user"]
    assert "token_version" not in body["user"]
    assert len(body["memberships"]) == 1
    assert body["memberships"][0]["role"] == "administrator"
    assert body["memberships"][0]["organization_slug"] == "acme-analytics"

    # Auth cookies set with secure flags
    assert ACCESS_COOKIE_NAME in res.cookies
    assert CSRF_COOKIE_NAME in res.cookies
    set_cookies = [v.lower() for k, v in res.headers.multi_items() if k.lower() == "set-cookie"]
    access_header = next(h for h in set_cookies if ACCESS_COOKIE_NAME in h)
    assert "httponly" in access_header
    assert "samesite=lax" in access_header

    with sf() as db:
        actions = sorted(db.scalars(select(AuditLog.action)).all())
        assert "auth.register" in actions
        assert "organization.created" in actions
        # Client cannot register duplicate email (case-insensitive)
    dup = _register(client, "ada@acme.example", "Second Org")
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == ErrorCode.EMAIL_ALREADY_REGISTERED
    with sf() as db:
        assert len(db.scalars(select(Organization)).all()) == 1

    # Client-supplied role/system_role is rejected with 422
    bad_role = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Evil User",
            "email": "evil@acme.example",
            "password": STRONG_PW,
            "organization_name": "Evil Org",
            "system_role": "super_admin",
        },
        headers={"Origin": ORIGIN},
    )
    assert bad_role.status_code == 422


def test_login_invalid_credentials_dummy_verify_and_inactive_user(env) -> None:
    app, sf, _ = env
    client = TestClient(app)
    _register(client, "ada@acme.example", "Acme Analytics")
    client.cookies.clear()

    # Unknown email invokes dummy Argon2id verification and logs auth.login_failed without password
    with patch("app.services.auth_service.verify_dummy_password") as mock_dummy:
        r_unknown = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@acme.example", "password": "WrongPassword!99"},
            headers={"Origin": ORIGIN},
        )
        assert r_unknown.status_code == 401
        assert r_unknown.json()["error"]["code"] == ErrorCode.INVALID_CREDENTIALS
        mock_dummy.assert_called_once()

    # Wrong password returns the exact same generic error
    r_wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "ada@acme.example", "password": "WrongPassword!99"},
        headers={"Origin": ORIGIN},
    )
    assert r_wrong.status_code == 401
    assert r_wrong.json()["error"]["code"] == ErrorCode.INVALID_CREDENTIALS

    # Valid login works and sets cookies
    r_ok = client.post(
        "/api/v1/auth/login",
        json={"email": "ADA@acme.example", "password": STRONG_PW},
        headers={"Origin": ORIGIN},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["last_login_at"] is not None

    # Deactivated user is rejected with generic invalid_credentials on login and token_revoked on reuse
    token_res = client.post(
        "/api/v1/auth/token",
        json={"email": "ada@acme.example", "password": STRONG_PW},
    )
    bearer = token_res.json()["access_token"]
    with sf() as db:
        u = db.execute(select(User).where(User.email == "ada@acme.example")).scalar_one()
        u.is_active = False
        db.commit()

    r_inactive_login = client.post(
        "/api/v1/auth/login",
        json={"email": "ada@acme.example", "password": STRONG_PW},
    )
    assert r_inactive_login.status_code == 401
    assert r_inactive_login.json()["error"]["code"] == ErrorCode.INVALID_CREDENTIALS

    r_inactive_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bearer}"})
    assert r_inactive_me.status_code == 401
    assert r_inactive_me.json()["error"]["code"] == ErrorCode.TOKEN_REVOKED

    with sf() as db:
        failed_logs = db.scalars(select(AuditLog).where(AuditLog.action == "auth.login_failed")).all()
        assert len(failed_logs) == 3
        for log in failed_logs:
            assert log.actor_user_id is None
            assert "password" not in (log.metadata_ or {})
            assert "WrongPassword" not in log.summary


def test_bearer_token_precedence_expiration_csrf_and_logout_revocation(env) -> None:
    app, sf, settings = env
    client = TestClient(app)
    _register(client, "ada@acme.example", "Acme Analytics")

    # Cookie auth unsafe call without CSRF fails
    r_no_csrf = client.patch("/api/v1/auth/me", json={"full_name": "Ada Byron"})
    assert r_no_csrf.status_code == 403
    assert r_no_csrf.json()["error"]["code"] == ErrorCode.CSRF_FAILED

    # Mismatched CSRF fails
    r_bad_csrf = client.patch(
        "/api/v1/auth/me",
        json={"full_name": "Ada Byron"},
        headers={CSRF_HEADER_NAME: "wrong.token"},
    )
    assert r_bad_csrf.status_code == 403
    assert r_bad_csrf.json()["error"]["code"] == ErrorCode.CSRF_FAILED

    # Wrong-jti CSRF fails
    forged_csrf = create_csrf_token(jti="99999999-9999-4999-8999-999999999999", secret_key=settings.secret_key)
    client.cookies.set(CSRF_COOKIE_NAME, forged_csrf)
    r_wrong_jti = client.patch(
        "/api/v1/auth/me",
        json={"full_name": "Ada Byron"},
        headers={CSRF_HEADER_NAME: forged_csrf},
    )
    assert r_wrong_jti.status_code == 403
    assert r_wrong_jti.json()["error"]["code"] == ErrorCode.CSRF_FAILED

    # Valid Bearer token from /auth/token sets NO cookies and works WITHOUT CSRF
    tok_client = TestClient(app)
    tok_res = tok_client.post(
        "/api/v1/auth/token",
        json={"email": "ada@acme.example", "password": STRONG_PW},
    )
    assert tok_res.status_code == 200
    assert ACCESS_COOKIE_NAME not in tok_res.cookies
    bearer = tok_res.json()["access_token"]
    assert tok_res.json()["token_type"] == "bearer"
    assert tok_res.json()["expires_in"] == 1800

    # Authorization header takes precedence even when a bad cookie is present
    r_patch = client.patch(
        "/api/v1/auth/me",
        json={"full_name": "Ada Byron Lovelace"},
        headers={"Authorization": f"Bearer {bearer}"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["user"]["full_name"] == "Ada Byron Lovelace"

    # Expired token -> 401 token_expired
    claims = decode_access_token(bearer, secret_key=settings.secret_key, issuer=settings.jwt_issuer, audience=settings.jwt_audience)
    past = int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp())
    expired_jwt = jwt.encode(
        {"sub": str(claims.user_id), "jti": claims.jti, "tv": 0, "iat": past - 60, "exp": past, "iss": settings.jwt_issuer, "aud": settings.jwt_audience},
        settings.secret_key,
        algorithm=JWT_ALGORITHM,
    )
    r_exp = tok_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_jwt}"})
    assert r_exp.status_code == 401
    assert r_exp.json()["error"]["code"] == ErrorCode.TOKEN_EXPIRED

    # Valid cookie logout requires CSRF
    fresh_client = TestClient(app)
    fresh_client.post("/api/v1/auth/login", json={"email": "ada@acme.example", "password": STRONG_PW})
    r_logout_no_csrf = fresh_client.post("/api/v1/auth/logout")
    assert r_logout_no_csrf.status_code == 403
    assert r_logout_no_csrf.json()["error"]["code"] == ErrorCode.CSRF_FAILED

    # Logout with Bearer revokes token and is idempotent
    r_out1 = tok_client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {bearer}"})
    assert r_out1.status_code == 204
    r_out2 = tok_client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {bearer}"})
    assert r_out2.status_code == 204

    r_reuse = tok_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bearer}"})
    assert r_reuse.status_code == 401
    assert r_reuse.json()["error"]["code"] == ErrorCode.TOKEN_REVOKED

    with sf() as db:
        assert len(db.scalars(select(RevokedToken)).all()) == 1

    # Logout with absent or garbage token still returns 204
    assert TestClient(app).post("/api/v1/auth/logout").status_code == 204


def test_password_change_invalidates_all_existing_tokens(env) -> None:
    app, sf, _ = env
    c1 = TestClient(app)
    _register(c1, "ada@acme.example", "Acme Analytics")
    csrf1 = c1.cookies.get(CSRF_COOKIE_NAME)

    c2 = TestClient(app)
    bearer = c2.post("/api/v1/auth/token", json={"email": "ada@acme.example", "password": STRONG_PW}).json()["access_token"]

    # Wrong current password -> 400 current_password_invalid
    r_bad = c1.post(
        "/api/v1/auth/change-password",
        json={"current_password": "WrongPassword!99", "new_password": NEW_PW},
        headers={CSRF_HEADER_NAME: csrf1},
    )
    assert r_bad.status_code == 400
    assert r_bad.json()["error"]["code"] == ErrorCode.CURRENT_PASSWORD_INVALID

    # Same password -> 422
    r_same = c1.post(
        "/api/v1/auth/change-password",
        json={"current_password": STRONG_PW, "new_password": STRONG_PW},
        headers={CSRF_HEADER_NAME: csrf1},
    )
    assert r_same.status_code == 422

    # Valid change -> 204 and invalidates both cookie and bearer sessions
    r_ok = c1.post(
        "/api/v1/auth/change-password",
        json={"current_password": STRONG_PW, "new_password": NEW_PW},
        headers={CSRF_HEADER_NAME: csrf1},
    )
    assert r_ok.status_code == 204

    assert c2.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bearer}"}).status_code == 401
    with sf() as db:
        u = db.execute(select(User).where(User.email == "ada@acme.example")).scalar_one()
        assert u.token_version == 1

    # Can sign in with new password, not old
    assert c2.post("/api/v1/auth/login", json={"email": "ada@acme.example", "password": STRONG_PW}).status_code == 401
    assert c2.post("/api/v1/auth/login", json={"email": "ada@acme.example", "password": NEW_PW}).status_code == 200


def test_origin_rejection_and_rate_limit_429_with_audit(env) -> None:
    app, sf, _ = env
    client = TestClient(app)

    r_origin = client.post(
        "/api/v1/auth/login",
        json={"email": "ada@acme.example", "password": STRONG_PW},
        headers={"Origin": "https://attacker.example"},
    )
    assert r_origin.status_code == 403
    assert r_origin.json()["error"]["code"] == ErrorCode.ORIGIN_NOT_ALLOWED

    # Exhaust login_email bucket (limit 5/min)
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": "rl@acme.example", "password": "BadPassword!1"})
        assert r.status_code == 401

    r_limited = client.post("/api/v1/auth/login", json={"email": "rl@acme.example", "password": "BadPassword!1"})
    assert r_limited.status_code == 429
    assert r_limited.json()["error"]["code"] == ErrorCode.RATE_LIMITED
    assert int(r_limited.headers["Retry-After"]) >= 1

    with sf() as db:
        rl_audit = db.scalars(select(AuditLog).where(AuditLog.action == "auth.rate_limited")).all()
        assert len(rl_audit) == 1
        assert rl_audit[0].metadata_["bucket"] == "login_email"
        counters = db.scalars(select(RateLimitCounter)).all()
        # Raw email never stored in rate_limit_counters
        assert all("rl@acme.example" not in c.key_hash for c in counters)


def test_rbac_organization_isolation_and_super_admin_bootstrap_cli(env) -> None:
    app, sf, _ = env
    client_a = TestClient(app)
    res_a = _register(client_a, "alice@orga.example", "Org Alpha")
    org_a_id = res_a.json()["memberships"][0]["organization_id"]

    client_b = TestClient(app)
    res_b = _register(client_b, "bob@orgb.example", "Org Beta")
    org_b_id = res_b.json()["memberships"][0]["organization_id"]

    # Regular user cannot access Super Admin route
    r_denied_sa = client_a.get("/_test/admin-only")
    assert r_denied_sa.status_code == 403
    assert r_denied_sa.json()["error"]["code"] == ErrorCode.FORBIDDEN

    # Missing X-Organization-Id -> 400 organization_required
    r_no_org = client_a.get("/_test/org-read")
    assert r_no_org.status_code == 400
    assert r_no_org.json()["error"]["code"] == ErrorCode.ORGANIZATION_REQUIRED

    # Cross-tenant access blocked -> 403 organization_access_denied
    r_cross = client_a.get("/_test/org-read", headers={ORG_HEADER_NAME: str(org_b_id)})
    assert r_cross.status_code == 403
    assert r_cross.json()["error"]["code"] == ErrorCode.ORGANIZATION_ACCESS_DENIED

    # Own org allowed
    r_own = client_a.get("/_test/org-read", headers={ORG_HEADER_NAME: str(org_a_id)})
    assert r_own.status_code == 200
    assert r_own.json() == {"organization_id": org_a_id, "role": "administrator"}

    # Viewer role cannot hit org-write
    with sf() as db:
        m = db.execute(
            select(OrganizationMember).where(OrganizationMember.organization_id == org_a_id)
        ).scalar_one()
        m.role = MemberRole.VIEWER.value
        db.commit()
    csrf_a = client_a.cookies.get(CSRF_COOKIE_NAME)
    r_viewer_write = client_a.post(
        "/_test/org-write",
        headers={ORG_HEADER_NAME: str(org_a_id), CSRF_HEADER_NAME: csrf_a},
    )
    assert r_viewer_write.status_code == 403
    assert r_viewer_write.json()["error"]["code"] == ErrorCode.FORBIDDEN

    # Bootstrap CLI creates a Super Admin without leaking password
    with sf() as db:
        created = run_bootstrap_command(db, email="root@platform.example", full_name="Root Admin", password=STRONG_PW)
        assert created.created is True and created.promoted is False
        promoted = run_bootstrap_command(db, email="bob@orgb.example")
        assert promoted.created is False and promoted.promoted is True

    # CLI stdout/stderr check
    out, err = io.StringIO(), io.StringIO()
    with patch("app.cli.get_session_factory", return_value=sf), patch("sys.stdin", io.StringIO(STRONG_PW + "\n")):
        with redirect_stdout(out), redirect_stderr(err):
            rc = cli_main(["bootstrap-super-admin", "--email", "cli@platform.example", "--password-stdin"])
    assert rc == 0
    assert STRONG_PW not in out.getvalue()
    assert STRONG_PW not in err.getvalue()

    # Super Admin can access admin route and any existing org, 404 on missing org
    sa_client = TestClient(app)
    sa_tok = sa_client.post("/api/v1/auth/token", json={"email": "root@platform.example", "password": STRONG_PW}).json()["access_token"]
    sa_headers = {"Authorization": f"Bearer {sa_tok}"}
    assert sa_client.get("/_test/admin-only", headers=sa_headers).status_code == 200
    r_sa_org = sa_client.get("/_test/org-read", headers={**sa_headers, ORG_HEADER_NAME: str(org_b_id)})
    assert r_sa_org.status_code == 200 and r_sa_org.json()["role"] == "super_admin"
    assert sa_client.get("/_test/org-read", headers={**sa_headers, ORG_HEADER_NAME: "99999"}).status_code == 404
