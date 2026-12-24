"""Phase 5 integration tests: organizations, memberships, RBAC, and platform users.

Exercises all 10 Phase 5 endpoints end-to-end against isolated in-memory
SQLite tables (reusing the real Phase 2 ORM models). Live MySQL schema and
``FOR UPDATE`` locking tests run separately via ``TEST_DATABASE_URL=... pytest``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.deps import get_db
from app.core.errors import ErrorCode
from app.core.rate_limit import (
    RateLimiter,
    RateLimitResult,
    align_window_start,
    compute_retry_after_seconds,
    hash_rate_limit_key,
)
from app.db.base import Base
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import RateLimitCounter, RevokedToken
from app.models.exceptions import ExceptionRecord
from app.models.identity import Organization, OrganizationMember, User
from app.services.auth_service import bootstrap_super_admin

STRONG_SECRET = "k9!mP2vL8qR5xZ1wN4bT7yC3hF6dJ0AbCdEf"
ORIGIN = "http://localhost:8080"
STRONG_PW = "Correct-Horse-7-Battery!"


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
    retry_after = 0 if allowed else compute_retry_after_seconds(now, window_start, rule.window_seconds)
    return RateLimitResult(
        allowed=allowed,
        bucket=rule.bucket,
        limit=rule.limit,
        current_count=row.attempt_count,
        remaining=max(0, rule.limit - row.attempt_count),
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
            ExceptionRecord.__table__,
        ],
    )
    sf = sessionmaker(bind=engine, class_=Session, autoflush=False, expire_on_commit=False)
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key=STRONG_SECRET,
        database_url="sqlite://",
        cors_origins=[ORIGIN],
        rate_limit_register_per_hour=50,
        rate_limit_login_email_per_minute=50,
        rate_limit_login_ip_per_minute=100,
    )
    app: FastAPI = create_app(settings, configure_app_logging=False)
    app.state.session_factory = sf

    def override_get_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db

    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        yield app, sf

    engine.dispose()


def _register_and_bearer(client: TestClient, email: str, org_name: str, full_name: str = "Test User") -> tuple[int, int, dict[str, str]]:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": STRONG_PW,
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201, res.text
    user_id = res.json()["user"]["id"]
    org_id = res.json()["memberships"][0]["organization_id"]
    tok = client.post("/api/v1/auth/token", json={"email": email, "password": STRONG_PW}).json()["access_token"]
    client.cookies.clear()
    return user_id, org_id, {"Authorization": f"Bearer {tok}"}


def test_organization_crud_slug_collision_and_isolation(env) -> None:
    app, sf = env
    client = TestClient(app)

    alice_id, org_a_id, alice_h = _register_and_bearer(client, "alice@a.test", "Acme Corp", "Alice Admin")
    bob_id, org_b_id, bob_h = _register_and_bearer(client, "bob@b.test", "Acme Corp", "Bob Admin")

    # Distinct slugs generated automatically
    detail_a = client.get(f"/api/v1/organizations/{org_a_id}", headers=alice_h)
    detail_b = client.get(f"/api/v1/organizations/{org_b_id}", headers=bob_h)
    assert detail_a.status_code == 200 and detail_b.status_code == 200
    assert detail_a.json()["slug"] == "acme-corp"
    assert detail_b.json()["slug"] == "acme-corp-2"
    assert detail_a.json()["member_count"] == 1
    assert detail_a.json()["created_by"] == {"id": alice_id, "full_name": "Alice Admin"}

    # Non-member receives 404 (never reveals existence)
    assert client.get(f"/api/v1/organizations/{org_b_id}", headers=alice_h).status_code == 404
    assert client.patch(f"/api/v1/organizations/{org_b_id}", json={"name": "Hijack"}, headers=alice_h).status_code == 404
    assert client.get(f"/api/v1/organizations/{org_b_id}/members", headers=alice_h).status_code == 404

    # Alice (Administrator in org A) can create a second org
    r_create = client.post(
        "/api/v1/organizations",
        json={"name": "Acme Labs", "description": "  R&D workspace  "},
        headers=alice_h,
    )
    assert r_create.status_code == 201
    org_c_id = r_create.json()["id"]
    assert r_create.json()["description"] == "R&D workspace"
    assert r_create.json()["role"] == "administrator"

    # List returns only Alice's orgs, supports search & rejects unknown params
    r_list = client.get("/api/v1/organizations", params={"q": "Labs"}, headers=alice_h)
    assert r_list.status_code == 200
    assert [i["id"] for i in r_list.json()["items"]] == [org_c_id]
    assert client.get("/api/v1/organizations", params={"bogus": "1"}, headers=alice_h).status_code == 422

    # List members supports search, role, and active filters + rejects unknown params
    r_members = client.get(
        f"/api/v1/organizations/{org_a_id}/members",
        params={"q": "Alice", "role": "administrator", "is_active": "true"},
        headers=alice_h,
    )
    assert r_members.status_code == 200 and r_members.json()["total"] == 1
    assert client.get(
        f"/api/v1/organizations/{org_a_id}/members",
        params={"unknown": "x"},
        headers=alice_h,
    ).status_code == 422

    # Update profile
    assert client.patch(f"/api/v1/organizations/{org_a_id}", json={}, headers=alice_h).status_code == 422
    r_upd = client.patch(
        f"/api/v1/organizations/{org_a_id}",
        json={"name": "Acme Global", "description": "HQ"},
        headers=alice_h,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["name"] == "Acme Global"
    assert r_upd.json()["description"] == "HQ"

    with sf() as db:
        actions = db.scalars(select(AuditLog.action)).all()
        assert "organization.created" in actions
        assert "organization.updated" in actions


def test_membership_lifecycle_last_admin_and_active_exception_guards(env) -> None:
    app, sf = env
    client = TestClient(app)

    alice_id, org_a_id, alice_h = _register_and_bearer(client, "alice@a.test", "Org Alpha", "Alice Admin")
    carol_id, _org_c_id, carol_h = _register_and_bearer(client, "carol@c.test", "Org Carol", "Carol Member")
    dave_id, _org_d_id, _dave_h = _register_and_bearer(client, "dave@d.test", "Org Dave", "Dave Inactive")

    # Deactivate Dave
    with sf() as db:
        d = db.get(User, dave_id)
        d.is_active = False
        db.commit()

    # Unknown email -> 404 user_not_found
    r_unknown = client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": "nobody@a.test", "role": "analyst"},
        headers=alice_h,
    )
    assert r_unknown.status_code == 404
    assert r_unknown.json()["error"]["code"] == ErrorCode.USER_NOT_FOUND

    # Inactive user -> 422 validation_error
    r_inactive = client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": "dave@d.test", "role": "analyst"},
        headers=alice_h,
    )
    assert r_inactive.status_code == 422

    # Add Carol as Analyst
    r_add = client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": "CAROL@c.test", "role": "analyst"},
        headers=alice_h,
    )
    assert r_add.status_code == 201
    assert r_add.json()["role"] == "analyst"

    # Duplicate member -> 409 member_already_exists
    r_dup = client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": "carol@c.test", "role": "viewer"},
        headers=alice_h,
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == ErrorCode.MEMBER_ALREADY_EXISTS

    # Non-admin member (Carol, Analyst) cannot mutate org or members -> 403
    assert client.patch(f"/api/v1/organizations/{org_a_id}", json={"name": "Nope"}, headers=carol_h).status_code == 403
    assert client.post(
        f"/api/v1/organizations/{org_a_id}/members",
        json={"email": "nobody@a.test", "role": "viewer"},
        headers=carol_h,
    ).status_code == 403
    assert client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{alice_id}",
        json={"role": "viewer"},
        headers=carol_h,
    ).status_code == 403

    # Last Administrator cannot be demoted or removed -> 409 last_administrator
    r_demote_last = client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{alice_id}",
        json={"role": "analyst"},
        headers=alice_h,
    )
    assert r_demote_last.status_code == 409
    assert r_demote_last.json()["error"]["code"] == ErrorCode.LAST_ADMINISTRATOR

    r_remove_last = client.delete(f"/api/v1/organizations/{org_a_id}/members/{alice_id}", headers=alice_h)
    assert r_remove_last.status_code == 409
    assert r_remove_last.json()["error"]["code"] == ErrorCode.LAST_ADMINISTRATOR

    # Active assigned exception blocks demoting Carol to Viewer AND removing Carol
    with sf() as db:
        exc = ExceptionRecord(
            organization_id=org_a_id,
            job_id=1,
            result_id=1,
            category="field_mismatch",
            status="open",
            title="Salary mismatch",
            assignee_id=carol_id,
        )
        db.add(exc)
        db.commit()

    r_demote_exc = client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{carol_id}",
        json={"role": "viewer"},
        headers=alice_h,
    )
    assert r_demote_exc.status_code == 409
    assert r_demote_exc.json()["error"]["code"] == ErrorCode.ASSIGNEE_HAS_ACTIVE_EXCEPTIONS

    r_remove_exc = client.delete(f"/api/v1/organizations/{org_a_id}/members/{carol_id}", headers=alice_h)
    assert r_remove_exc.status_code == 409
    assert r_remove_exc.json()["error"]["code"] == ErrorCode.ASSIGNEE_HAS_ACTIVE_EXCEPTIONS

    # Resolve the exception -> demotion and removal succeed; Carol immediately loses access (404)
    with sf() as db:
        row = db.execute(select(ExceptionRecord).where(ExceptionRecord.assignee_id == carol_id)).scalar_one()
        row.status = "resolved"
        db.commit()

    r_to_viewer = client.patch(
        f"/api/v1/organizations/{org_a_id}/members/{carol_id}",
        json={"role": "viewer"},
        headers=alice_h,
    )
    assert r_to_viewer.status_code == 200 and r_to_viewer.json()["role"] == "viewer"

    r_del = client.delete(f"/api/v1/organizations/{org_a_id}/members/{carol_id}", headers=alice_h)
    assert r_del.status_code == 204
    assert client.get(f"/api/v1/organizations/{org_a_id}", headers=carol_h).status_code == 404

    # Regular user with NO administrator membership cannot create an organization -> 403
    with sf() as db:
        m = db.execute(select(OrganizationMember).where(OrganizationMember.user_id == carol_id)).scalar_one()
        m.role = "viewer"
        db.commit()
    assert client.post("/api/v1/organizations", json={"name": "Blocked Org"}, headers=carol_h).status_code == 403

    # Verify audit trail captured all membership mutations
    with sf() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert {"member.added", "member.role_changed", "member.removed"}.issubset(actions)


def test_platform_users_super_admin_guards_and_deactivation(env) -> None:
    app, sf = env
    client = TestClient(app)

    alice_id, org_a_id, alice_h = _register_and_bearer(client, "alice@a.test", "Org Alpha", "Alice Admin")
    with sf() as db:
        sa = bootstrap_super_admin(db, email="root@platform.test", full_name="Root SA", password=STRONG_PW)
        sa_id = sa.user_id

    sa_tok = client.post("/api/v1/auth/token", json={"email": "root@platform.test", "password": STRONG_PW}).json()["access_token"]
    sa_h = {"Authorization": f"Bearer {sa_tok}"}

    # Non-SA denied on /users
    assert client.get("/api/v1/users", headers=alice_h).status_code == 403
    assert client.patch(f"/api/v1/users/{alice_id}", json={"full_name": "Nope"}, headers=alice_h).status_code == 403

    # SA sees all orgs and all users; filters work
    all_orgs = client.get("/api/v1/organizations", headers=sa_h)
    assert all_orgs.status_code == 200 and all_orgs.json()["items"][0]["role"] == "super_admin"
    users_page = client.get("/api/v1/users", params={"system_role": "super_admin"}, headers=sa_h)
    assert users_page.status_code == 200 and users_page.json()["total"] == 1

    # Self-deactivation blocked -> 409 cannot_deactivate_self
    r_self_deact = client.patch(f"/api/v1/users/{sa_id}", json={"is_active": False}, headers=sa_h)
    assert r_self_deact.status_code == 409
    assert r_self_deact.json()["error"]["code"] == ErrorCode.CANNOT_DEACTIVATE_SELF

    # Demoting only active Super Admin blocked -> 409 last_super_admin
    r_demote_sa = client.patch(f"/api/v1/users/{sa_id}", json={"system_role": "user"}, headers=sa_h)
    assert r_demote_sa.status_code == 409
    assert r_demote_sa.json()["error"]["code"] == ErrorCode.LAST_SUPER_ADMIN

    # Promote Alice, then demoting Alice succeeds; deactivate Alice invalidates her Bearer token immediately
    assert client.patch(f"/api/v1/users/{alice_id}", json={"system_role": "super_admin"}, headers=sa_h).status_code == 200
    assert client.patch(f"/api/v1/users/{alice_id}", json={"full_name": "Alice Updated"}, headers=sa_h).status_code == 200
    assert client.patch(f"/api/v1/users/{alice_id}", json={"system_role": "user"}, headers=sa_h).status_code == 200

    r_deact = client.patch(f"/api/v1/users/{alice_id}", json={"is_active": False}, headers=sa_h)
    assert r_deact.status_code == 200 and r_deact.json()["is_active"] is False

    # Alice's existing Bearer token is immediately rejected (token_version incremented)
    assert client.get("/api/v1/auth/me", headers=alice_h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "alice@a.test", "password": STRONG_PW}).status_code == 401

    # Reactivate Alice -> login works again
    r_react = client.patch(f"/api/v1/users/{alice_id}", json={"is_active": True}, headers=sa_h)
    assert r_react.status_code == 200 and r_react.json()["is_active"] is True
    assert client.post("/api/v1/auth/login", json={"email": "alice@a.test", "password": STRONG_PW}).status_code == 200

    # Verify all 4 user audit actions exist
    with sf() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert {
            "user.profile_updated",
            "user.system_role_changed",
            "user.deactivated",
            "user.activated",
        }.issubset(actions)
