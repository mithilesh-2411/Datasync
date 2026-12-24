"""Phase 9 unit and integration tests: dashboard analytics, exceptions workflow, notifications, and maintenance."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select, text
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.sql.elements import TextClause

import app.models  # noqa: F401
from app.core.auth import ORG_HEADER_NAME
from app.core.config import Settings
from app.core.deps import get_db
from app.core.enums import (
    ExceptionHistoryAction,
    ExceptionStatus,
    JobStatus,
    MemberRole,
    NotificationStatus,
)
from app.core.errors import ErrorCode
from app.core.rate_limit import (
    RateLimiter,
    RateLimitResult,
    align_window_start,
    compute_retry_after_seconds,
    hash_rate_limit_key,
)
from app.core.security import hash_password
from app.db.base import Base
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import RateLimitCounter, RevokedToken
from app.models.datasets import Dataset, DatasetColumn
from app.models.exceptions import ExceptionComment, ExceptionHistory, ExceptionRecord
from app.models.identity import Organization, OrganizationMember, User
from app.models.mappings import ColumnMapping, ColumnMappingField
from app.models.notifications import NotificationLog
from app.models.reconciliation import (
    ReconciliationDetail,
    ReconciliationJob,
    ReconciliationResult,
)
from app.services.dashboard_service import build_dashboard
from app.services.notification_service import notify_exception_assigned
from app.worker.maintenance import cleanup_expired_auth_rows
from app.worker.runner import run_once

STRONG_SECRET = "k9!mP2vL8qR5xZ1wN4bT7yC3hF6dJ0AbCdEf"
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


def _make_sqlite_schema(engine) -> None:
    tables = [
        User.__table__,
        Organization.__table__,
        OrganizationMember.__table__,
        RevokedToken.__table__,
        RateLimitCounter.__table__,
        AuditLog.__table__,
        Dataset.__table__,
        DatasetColumn.__table__,
        ColumnMapping.__table__,
        ColumnMappingField.__table__,
        ReconciliationJob.__table__,
        ReconciliationResult.__table__,
        ReconciliationDetail.__table__,
        ExceptionRecord.__table__,
        ExceptionComment.__table__,
        ExceptionHistory.__table__,
        NotificationLog.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE reconciliation_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    organization_id INTEGER NOT NULL,
                    job_id INTEGER NOT NULL,
                    attempt_number INTEGER NOT NULL,
                    worker_id VARCHAR(100) NOT NULL,
                    status VARCHAR(20) NOT NULL,
                    started_at DATETIME NOT NULL,
                    heartbeat_at DATETIME NOT NULL,
                    finished_at DATETIME NULL,
                    failure_reason_code VARCHAR(60) NULL,
                    failure_message VARCHAR(1000) NULL,
                    retry_delay_seconds INTEGER NULL,
                    next_attempt_at DATETIME NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    UNIQUE (job_id, attempt_number)
                )
                """
            )
        )


def _settings(tmp_path: Path, **overrides) -> Settings:
    data = {
        "secret_key": STRONG_SECRET,
        "cookie_secure": False,
        "database_url": "mysql+pymysql://u:p@127.0.0.1:3306/db",
        "data_dir": str(tmp_path / "data"),
        "app_env": "development",
        "app_public_url": "https://datasync.example.test",
        "smtp_enabled": False,
    }
    data.update(overrides)
    return Settings(**data)


@pytest.fixture()
def env(tmp_path: Path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    _make_sqlite_schema(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    settings = _settings(tmp_path)
    app = create_app(settings=settings)
    app.state.session_factory = sf

    def _override_db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with patch.object(RateLimiter, "check_and_increment", _sqlite_check_and_increment):
        with TestClient(app) as client:
            yield client, sf, settings
    engine.dispose()


def _register(client: TestClient, email: str, org_name: str, full_name: str = "Admin One") -> tuple[int, int, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PW,
            "full_name": full_name,
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["user"]["id"], body["memberships"][0]["organization_id"], resp.cookies["datasync_csrf"]


def _headers(org_id: int, csrf: str) -> dict[str, str]:
    return {ORG_HEADER_NAME: str(org_id), "X-CSRF-Token": csrf}


def _add_member(
    sf: sessionmaker[Session],
    org_id: int,
    email: str,
    full_name: str,
    role: MemberRole,
    *,
    is_active: bool = True,
) -> int:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        u = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(STRONG_PW),
            system_role="user",
            is_active=is_active,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(u)
        db.flush()
        db.add(OrganizationMember(organization_id=org_id, user_id=u.id, role=role.value, created_at=now))
        db.commit()
        return u.id


def _create_completed_job_with_exceptions(
    client: TestClient,
    sf: sessionmaker[Session],
    settings: Settings,
    org_id: int,
    csrf: str,
    *,
    name: str = "Payroll Run",
    scenario: str = "employee",
) -> tuple[int, list[dict]]:
    h = _headers(org_id, csrf)
    csv_a = b"id,amt\nE1,100\nE2,200\nE3,300\nE4,400\nE4,400\nE5,bad\n"
    csv_b = b"id,amt\nE1,100\nE2,250\nE6,600\nE4,400\nE5,500\n"
    ds_a = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{name} A"},
        files={"file": ("a.csv", csv_a, "text/csv")},
    ).json()
    ds_b = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{name} B"},
        files={"file": ("b.csv", csv_b, "text/csv")},
    ).json()
    mapping = client.post(
        "/api/v1/mappings",
        headers=h,
        json={
            "name": f"{name} Map",
            "scenario": scenario,
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "amt", "dataset_b_column": "amt", "comparison_type": "number"},
            ],
        },
    ).json()
    job_resp = client.post(
        "/api/v1/reconciliation",
        headers=h,
        json={"name": name, "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    )
    assert job_resp.status_code == 202, job_resp.text
    job_id = job_resp.json()["id"]

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        j.next_attempt_at = now - timedelta(seconds=1)
        db.commit()
    assert run_once(sf, settings=settings, worker_id="w-p9", clock=lambda: now) == "completed"
    exc_page = client.get(f"/api/v1/exceptions?job_id={job_id}&page_size=50", headers=h).json()
    return job_id, exc_page["items"]


def test_exception_inbox_filters_detail_transitions_comments_and_notifications(env) -> None:
    client, sf, settings = env
    _admin_id, org_id, csrf = _register(client, "admin_p9@example.com", "Phase9 Org", "Ada Admin")
    h = _headers(org_id, csrf)

    analyst_id = _add_member(sf, org_id, "analyst_p9@example.com", "Grace Analyst", MemberRole.ANALYST)
    viewer_id = _add_member(sf, org_id, "viewer_p9@example.com", "Vee Viewer", MemberRole.VIEWER)
    inactive_id = _add_member(sf, org_id, "inactive_p9@example.com", "Off User", MemberRole.ANALYST, is_active=False)

    job_id, items = _create_completed_job_with_exceptions(client, sf, settings, org_id, csrf)
    categories = {it["category"] for it in items}
    assert {"field_mismatch", "missing_in_a", "missing_in_b", "duplicate_key", "invalid_data"}.issubset(categories)

    # Combined assignee_id + unassigned=true rejected with 422.
    assert client.get(f"/api/v1/exceptions?assignee_id={analyst_id}&unassigned=true", headers=h).status_code == 422
    # Unknown query param rejected with 422.
    assert client.get("/api/v1/exceptions?bogus=1", headers=h).status_code == 422
    # Numeric search matches exception ID (and any title/key containing that digit per §9.1); LIKE wildcard '%' returns 0.
    exc = items[0]
    exc_id = exc["id"]
    found_ids = {it["id"] for it in client.get(f"/api/v1/exceptions?q={exc_id}", headers=h).json()["items"]}
    assert exc_id in found_ids
    today = datetime.now(timezone.utc).date().isoformat()
    filtered_q = client.get(
        "/api/v1/exceptions",
        headers=h,
        params={
            "status": "open",
            "category": exc["category"],
            "date_from": today,
            "date_to": today,
        },
    ).json()
    assert exc_id in {it["id"] for it in filtered_q["items"]}
    assert client.get("/api/v1/exceptions?q=%25", headers=h).json()["total"] == 0
    assert client.get("/api/v1/exceptions?unassigned=true", headers=h).json()["total"] == len(items)

    # Invalid assignees -> 422 invalid_assignee.
    for bad_uid in (viewer_id, inactive_id, 999999):
        r = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"assignee_id": bad_uid})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == ErrorCode.INVALID_ASSIGNEE

    # Note alone -> 422 validation_error.
    assert client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"note": "just a note"}).status_code == 422

    # Combined assignee + status (open -> in_progress, optional note omitted).
    patched = client.patch(
        f"/api/v1/exceptions/{exc_id}",
        headers=h,
        json={"assignee_id": analyst_id, "status": "in_progress"},
    )
    assert patched.status_code == 200, patched.text
    detail = patched.json()
    assert detail["status"] == "in_progress"
    assert detail["assignee"]["id"] == analyst_id
    assert detail["available_transitions"] == ["resolved"]
    # Verify history order: created -> assigned -> status_changed, with resolved assignment labels.
    actions = [h_item["action"] for h_item in detail["history"]]
    assert actions == ["created", "assigned", "status_changed"]
    assert detail["history"][1]["from_label"] == "Unassigned"
    assert detail["history"][1]["to_label"] == "Grace Analyst"
    assert detail["history"][1]["note"] is None

    # No-op assignment adds ZERO history or audit rows.
    hist_len = len(detail["history"])
    noop = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"assignee_id": analyst_id})
    assert noop.status_code == 200
    assert len(noop.json()["history"]) == hist_len

    # Invalid transitions & same->same -> 409 invalid_status_transition.
    for bad_status in ("in_progress", "open", "closed", "reopened"):
        r = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"status": bad_status})
        assert r.status_code == 409, f"{bad_status}: {r.status_code}"
        assert r.json()["error"]["code"] == ErrorCode.INVALID_STATUS_TRANSITION

    # Missing required note for resolved -> 422 note_required; whitespace-only -> 422 validation_error.
    r_no_note = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"status": "resolved"})
    assert r_no_note.status_code == 422
    assert r_no_note.json()["error"]["code"] == ErrorCode.NOTE_REQUIRED
    assert client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"status": "resolved", "note": "   "}).status_code == 422

    # Valid transition lifecycle: in_progress -> resolved -> closed -> reopened -> resolved.
    r_res = client.patch(
        f"/api/v1/exceptions/{exc_id}",
        headers=h,
        json={"status": "resolved", "note": "  Fixed in payroll  "},
    )
    assert r_res.status_code == 200
    res_d = r_res.json()
    assert res_d["resolved_at"] is not None
    assert res_d["closed_at"] is None
    assert res_d["history"][-1]["note"] == "Fixed in payroll"
    resolved_ts = res_d["resolved_at"]

    r_cls = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"status": "closed", "note": "Verified closed"})
    assert r_cls.status_code == 200
    assert r_cls.json()["resolved_at"] == resolved_ts  # preserved on close
    assert r_cls.json()["closed_at"] is not None

    r_reopen = client.patch(
        f"/api/v1/exceptions/{exc_id}",
        headers=h,
        json={"status": "reopened", "note": "Discrepancy reappeared"},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["resolved_at"] is None  # cleared on reopen
    assert r_reopen.json()["closed_at"] is None

    # Unassign sets unassigned history action with from_label populated.
    r_un = client.patch(f"/api/v1/exceptions/{exc_id}", headers=h, json={"assignee_id": None})
    assert r_un.status_code == 200
    assert r_un.json()["assignee"] is None
    assert r_un.json()["history"][-1]["action"] == ExceptionHistoryAction.UNASSIGNED.value
    assert r_un.json()["history"][-1]["from_label"] == "Grace Analyst"
    assert r_un.json()["history"][-1]["to_label"] == "Unassigned"

    # Comments: POST 201, does not alter status or updated_at.
    before_updated = r_un.json()["updated_at"]
    c_resp = client.post(
        f"/api/v1/exceptions/{exc_id}/comments",
        headers=h,
        json={"body": "  Called HR lead  "},
    )
    assert c_resp.status_code == 201
    assert c_resp.json()["body"] == "Called HR lead"
    after_detail = client.get(f"/api/v1/exceptions/{exc_id}", headers=h).json()
    assert after_detail["updated_at"] == before_updated
    assert after_detail["status"] == "reopened"
    assert len(after_detail["comments"]) == 1

    # D8 notification log recorded as skipped when SMTP is disabled.
    with sf() as db:
        nlogs = db.execute(
            select(NotificationLog).where(NotificationLog.event_type == "exception_assigned")
        ).scalars().all()
        assert len(nlogs) == 1
        assert nlogs[0].status == NotificationStatus.SKIPPED.value

    # Viewer RBAC: can read/list, cannot PATCH or comment (403).
    lv = client.post("/api/v1/auth/login", json={"email": "viewer_p9@example.com", "password": STRONG_PW})
    hv = _headers(org_id, lv.cookies["datasync_csrf"])
    assert client.get("/api/v1/exceptions", headers=hv).status_code == 200
    assert client.get(f"/api/v1/exceptions/{exc_id}", headers=hv).status_code == 200
    assert client.patch(f"/api/v1/exceptions/{exc_id}", headers=hv, json={"status": "resolved", "note": "x"}).status_code == 403
    assert client.post(f"/api/v1/exceptions/{exc_id}/comments", headers=hv, json={"body": "nope"}).status_code == 403

    # Cross-tenant isolation: Org B gets 404 on Org A's exception.
    _b_uid, org_b, csrf_b = _register(client, "admin_b_p9@example.com", "Other Org")
    hb = _headers(org_b, csrf_b)
    assert client.get(f"/api/v1/exceptions/{exc_id}", headers=hb).status_code == 404
    assert client.patch(f"/api/v1/exceptions/{exc_id}", headers=hb, json={"status": "in_progress"}).status_code == 404
    assert client.post(f"/api/v1/exceptions/{exc_id}/comments", headers=hb, json={"body": "x"}).status_code == 404


def test_notification_smtp_sent_and_failed_do_not_break_caller(env, tmp_path: Path) -> None:
    _client, sf, _settings_obj = env
    smtp_settings = _settings(
        tmp_path,
        smtp_enabled=True,
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_from_email="noreply@example.test",
        smtp_starttls=True,
    )

    mock_smtp = MagicMock()
    mock_smtp.__enter__.return_value = mock_smtp
    with patch("app.services.notification_service.smtplib.SMTP", return_value=mock_smtp):
        st_sent = notify_exception_assigned(
            sf,
            settings=smtp_settings,
            organization_id=None,
            assignee_id=None,
            assignee_email="user@example.test",
            assignee_name="Grace",
            exception_id=42,
            exception_title="Mismatch E42",
        )
    assert st_sent == NotificationStatus.SENT.value
    mock_smtp.send_message.assert_called_once()

    with patch("app.services.notification_service.smtplib.SMTP", side_effect=OSError("smtp refused password=secret")):
        st_fail = notify_exception_assigned(
            sf,
            settings=smtp_settings,
            organization_id=None,
            assignee_id=None,
            assignee_email="user@example.test",
            assignee_name="Grace",
            exception_id=43,
            exception_title="Mismatch E43",
        )
    assert st_fail == NotificationStatus.FAILED.value

    with sf() as db:
        rows = db.execute(select(NotificationLog).order_by(NotificationLog.id.asc())).scalars().all()
        assert rows[0].status == NotificationStatus.SENT.value
        assert rows[0].provider_message_id is not None
        assert rows[0].sent_at is not None
        assert rows[1].status == NotificationStatus.FAILED.value
        assert "password=secret" not in (rows[1].error_message or "")


def test_dashboard_formulas_filters_zero_filled_trend_and_isolation(env) -> None:
    client, sf, settings = env
    _admin_a, org_a, csrf_a = _register(client, "dash_a@example.com", "Dash Org A")
    h_a = _headers(org_a, csrf_a)

    # Empty org dashboard returns zeros and null success_rate, with 30 zero-filled trend days.
    empty = client.get("/api/v1/dashboard", headers=h_a)
    assert empty.status_code == 200, empty.text
    eb = empty.json()
    assert eb["summary"]["total_jobs"] == 0
    assert eb["summary"]["success_rate"] is None
    assert len(eb["trend"]) == 30
    assert [d["category"] for d in eb["exception_distribution"]] == [
        "field_mismatch",
        "missing_in_a",
        "missing_in_b",
        "duplicate_key",
        "invalid_data",
        "unprocessed",
    ]

    # Validation: days bounds and unknown param rejected.
    assert client.get("/api/v1/dashboard?days=6", headers=h_a).status_code == 422
    assert client.get("/api/v1/dashboard?days=366", headers=h_a).status_code == 422
    assert client.get("/api/v1/dashboard?extra=1", headers=h_a).status_code == 422

    # Seed two jobs in different scenarios; resolve one exception.
    _j1, exc1 = _create_completed_job_with_exceptions(
        client, sf, settings, org_a, csrf_a, name="Emp Run", scenario="employee"
    )
    _j2, _exc2 = _create_completed_job_with_exceptions(
        client, sf, settings, org_a, csrf_a, name="Fin Run", scenario="financial"
    )
    client.patch(
        f"/api/v1/exceptions/{exc1[0]['id']}",
        headers=h_a,
        json={"status": "resolved", "note": "Resolved for dashboard check"},
    )

    # Full dashboard vs scenario-filtered dashboard:
    # summary MUST stay all-time & unaffected by scenario; trend/distribution/recent_jobs MUST filter!
    full = client.get("/api/v1/dashboard?days=7", headers=h_a).json()
    emp_only = client.get("/api/v1/dashboard?days=7&scenario=employee", headers=h_a).json()

    assert full["summary"]["completed_jobs"] == 2
    assert full["summary"]["total_jobs"] == 2
    assert full["summary"]["resolved_exceptions"] == 1
    assert full["summary"]["open_exceptions"] == 9  # 5 exceptions/job * 2 - 1 resolved
    assert emp_only["summary"] == full["summary"]

    assert len(full["trend"]) == 7
    assert sum(p["jobs_completed"] for p in full["trend"]) == 2
    assert sum(p["jobs_completed"] for p in emp_only["trend"]) == 1
    assert len(full["recent_jobs"]) == 2
    assert len(emp_only["recent_jobs"]) == 1
    assert len(full["recent_activity"]) <= 8
    # recent_activity is NOT filtered by scenario.
    assert len(emp_only["recent_activity"]) == len(full["recent_activity"])

    # Cross-org isolation: Org B sees zero data.
    _admin_b, org_b, csrf_b = _register(client, "dash_b@example.com", "Dash Org B")
    hb = _headers(org_b, csrf_b)
    b_dash = client.get("/api/v1/dashboard", headers=hb).json()
    assert b_dash["summary"]["total_jobs"] == 0
    assert b_dash["recent_jobs"] == []


def test_worker_maintenance_prunes_only_expired_auth_rows(env) -> None:
    _client, sf, _settings_obj = env
    now = datetime(2026, 12, 24, 12, 0, 0)
    with sf() as db:
        u = User(
            email="maint@example.com",
            full_name="Maint User",
            password_hash=hash_password(STRONG_PW),
            system_role="user",
            is_active=True,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(u)
        db.flush()
        db.add(
            RevokedToken(
                jti="expired-jti",
                user_id=u.id,
                expires_at=now - timedelta(minutes=1),
                revoked_at=now - timedelta(hours=1),
            )
        )
        db.add(
            RevokedToken(
                jti="active-jti",
                user_id=u.id,
                expires_at=now + timedelta(minutes=20),
                revoked_at=now,
            )
        )
        db.add(
            RateLimitCounter(
                key_hash="a" * 64,
                bucket="login_ip",
                window_start=now - timedelta(hours=25),
                attempt_count=3,
                created_at=now - timedelta(hours=25),
                updated_at=now - timedelta(hours=25),
            )
        )
        db.add(
            RateLimitCounter(
                key_hash="b" * 64,
                bucket="login_ip",
                window_start=now - timedelta(hours=2),
                attempt_count=1,
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
            )
        )
        db.commit()

    counts = cleanup_expired_auth_rows(sf, now=now, rate_limit_retention_hours=24)
    assert counts == {"revoked_tokens_deleted": 1, "rate_limits_deleted": 1}

    with sf() as db:
        assert [r.jti for r in db.execute(select(RevokedToken)).scalars().all()] == ["active-jti"]
        assert [r.key_hash for r in db.execute(select(RateLimitCounter)).scalars().all()] == ["b" * 64]
