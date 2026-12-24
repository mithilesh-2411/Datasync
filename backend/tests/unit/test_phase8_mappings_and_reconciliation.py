"""Phase 8 unit and integration tests: mappings, reconciliation jobs, worker, D6 retries, and results."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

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
from app.core.enums import AttemptStatus, JobStatus, MemberRole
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
from app.models.datasets import Dataset, DatasetColumn
from app.models.exceptions import ExceptionHistory, ExceptionRecord
from app.models.identity import Organization, OrganizationMember, User
from app.models.mappings import ColumnMapping, ColumnMappingField
from app.models.reconciliation import (
    ReconciliationAttempt,
    ReconciliationDetail,
    ReconciliationJob,
    ReconciliationResult,
)
from app.worker.queue import (
    TransientJobError,
    backoff_delay_seconds,
    claim_next_due_job,
    classify_failure,
    finalize_job_failure,
    finalize_job_success,
    recover_stale_jobs,
)
from app.worker.runner import run_once

STRONG_SECRET = "k9!mP2vL8qR5xZ1wN4bT7yC3hF6dJ0AbCdEf"
STRONG_PW = "Correct-Horse-7-Battery!"

# §10 worked example CSVs from docs/phase-01/04-reconciliation-spec.md
SPEC_CSV_A = (
    "employee_id,employee_name,department,salary,hire_date\n"
    "E001,Alice Smith,Finance,50000.00,31/01/2026\n"
    "E002,Bob Jones,HR,42000.00,15/03/2025\n"
    "E003,Carol Lee,IT,55000.00,01/07/2024\n"
    "E004,Dan Patel,Sales,48000.00,10/10/2023\n"
    "E005,Eve Kim,Finance,61000.50,05/05/2022\n"
    "E006,Frank Ng,Ops,39000.00,12/12/2021\n"
    "E007,Grace Hall,HR,45000.00,03/03/2023\n"
    "E007,Grace Hall,HR,45000.00,03/03/2023\n"
    "E008,Henry Ford,IT,not-a-number,01/01/2020\n"
    ",No Key,Sales,30000.00,01/01/2021\n"
    "E009,Ivy Chen,Finance,52000.00,09/09/2024\n"
    "E010,Jack Ma,Sales,,02/02/2022\n"
).encode("utf-8")

SPEC_CSV_B = (
    "emp_id,name,department_name,monthly_salary,joining_date\n"
    "E001,  alice   smith ,Finance,50000.00,2026-01-31\n"
    "E002,Bob Jones,HR,42000.01,2025-03-15\n"
    "E003,Carol Lee,IT,55001.00,2024-07-01\n"
    "E004,Dan Patel,Sales,48000.00,2023-10-10\n"
    "E005,Eve Kim,Finance,61000.49,05/05/2022\n"
    "E006,Frank Ng,Ops,39000.00,12/12/2021\n"
    "E007,Grace Hall,HR,45000.00,03/03/2023\n"
    "E007,Grace Hall,HR,45000.00,03/03/2023\n"
    "E011,Kim Possible,IT,70000.00,01/06/2021\n"
    "E009,Ivy Chen,finance,52000.00,09/09/2024\n"
    "E010,Jack Ma,Sales,55000.00,02/02/2022\n"
    "E012,Leo Wong,IT,60000.00,not-a-date\n"
    "E013,Mia Park,Ops,41000.00,04/04/2020\n"
).encode("utf-8")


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
        ExceptionHistory.__table__,
    ]
    Base.metadata.create_all(engine, tables=tables)
    # Create reconciliation_attempts without MySQL-only CHAR_LENGTH() CHECK constraint.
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
        "worker_max_retries": 3,
        "worker_retry_backoff_base_seconds": 60,
        "worker_stale_after_seconds": 300,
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


def _register(client: TestClient, email: str, org_name: str) -> tuple[dict, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PW,
            "full_name": "Test User",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    csrf = resp.cookies["datasync_csrf"]
    return resp.json(), csrf


def _auth_headers(org_id: int, csrf: str) -> dict[str, str]:
    return {ORG_HEADER_NAME: str(org_id), "X-CSRF-Token": csrf}


def _upload_csv(client: TestClient, org_id: int, csrf: str, name: str, filename: str, content: bytes) -> dict:
    resp = client.post(
        "/api/v1/datasets/upload",
        headers=_auth_headers(org_id, csrf),
        data={"name": name},
        files={"file": (filename, content, "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _spec_mapping_payload(name: str = "HR vs Payroll Spec") -> dict:
    return {
        "name": name,
        "description": "Worked example §10 mapping",
        "scenario": "employee",
        "fields": [
            {
                "dataset_a_column": "employee_id",
                "dataset_b_column": "emp_id",
                "is_key": True,
                "comparison_type": "string",
                "normalize_whitespace": True,
                "normalize_case": False,
                "is_required": True,
            },
            {
                "dataset_a_column": "employee_name",
                "dataset_b_column": "name",
                "is_key": False,
                "comparison_type": "string",
                "normalize_whitespace": True,
                "normalize_case": True,
                "is_required": False,
            },
            {
                "dataset_a_column": "department",
                "dataset_b_column": "department_name",
                "is_key": False,
                "comparison_type": "string",
                "normalize_whitespace": True,
                "normalize_case": False,
                "is_required": False,
            },
            {
                "dataset_a_column": "salary",
                "dataset_b_column": "monthly_salary",
                "is_key": False,
                "comparison_type": "number",
                "is_required": True,
                "numeric_tolerance": "0.01",
            },
            {
                "dataset_a_column": "hire_date",
                "dataset_b_column": "joining_date",
                "is_key": False,
                "comparison_type": "date",
                "is_required": False,
                "date_formats": ["%d/%m/%Y"],
            },
        ],
    }


def _add_viewer(sf: sessionmaker[Session], org_id: int, email: str) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        from app.core.security import hash_password

        u = User(
            email=email,
            full_name="Readonly Viewer",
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
            OrganizationMember(
                organization_id=org_id,
                user_id=u.id,
                role=MemberRole.VIEWER.value,
                created_at=now,
            )
        )
        db.commit()


def test_mapping_crud_validation_rbac_and_tenant_isolation(env) -> None:
    client, sf, _settings_obj = env
    reg_a, csrf_a = _register(client, "admin_a@example.com", "Org A")
    org_a = reg_a["memberships"][0]["organization_id"]

    # Create valid mapping.
    create_resp = client.post(
        "/api/v1/mappings",
        headers=_auth_headers(org_a, csrf_a),
        json=_spec_mapping_payload(),
    )
    assert create_resp.status_code == 201, create_resp.text
    m = create_resp.json()
    assert m["field_count"] == 5
    assert m["key_fields"] == ["employee_id"]
    assert m["fields"][3]["numeric_tolerance"] == "0.010000"

    # Duplicate name rejected with 409.
    dup_name = client.post(
        "/api/v1/mappings",
        headers=_auth_headers(org_a, csrf_a),
        json=_spec_mapping_payload(),
    )
    assert dup_name.status_code == 409
    assert dup_name.json()["error"]["code"] == ErrorCode.MAPPING_NAME_EXISTS

    # Invalid mappings rejected with 422 mapping_invalid.
    bad_payloads = [
        # No key field
        {
            "name": "No Key",
            "fields": [{"dataset_a_column": "a", "dataset_b_column": "b", "comparison_type": "string"}],
        },
        # Non-string key field
        {
            "name": "Num Key",
            "fields": [{"dataset_a_column": "a", "dataset_b_column": "b", "is_key": True, "comparison_type": "number"}],
        },
        # Duplicate Dataset A column
        {
            "name": "Dup A",
            "fields": [
                {"dataset_a_column": "a", "dataset_b_column": "b1", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "a", "dataset_b_column": "b2", "comparison_type": "string"},
            ],
        },
        # Duplicate date_formats
        {
            "name": "Dup Date Fmt",
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {
                    "dataset_a_column": "dt",
                    "dataset_b_column": "dt",
                    "comparison_type": "date",
                    "date_formats": ["%d/%m/%Y", "%d/%m/%Y"],
                },
            ],
        },
        # Negative tolerance
        {
            "name": "Neg Tol",
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "amt", "dataset_b_column": "amt", "comparison_type": "number", "numeric_tolerance": "-0.5"},
            ],
        },
    ]
    for bad in bad_payloads:
        r = client.post("/api/v1/mappings", headers=_auth_headers(org_a, csrf_a), json=bad)
        assert r.status_code == 422, f"{bad['name']}: {r.status_code} {r.text}"
        assert r.json()["error"]["code"] == ErrorCode.MAPPING_INVALID

    # Duplicate mapping endpoint works.
    dup_resp = client.post(
        f"/api/v1/mappings/{m['id']}/duplicate",
        headers=_auth_headers(org_a, csrf_a),
        json={"name": "HR vs Payroll Copy"},
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["name"] == "HR vs Payroll Copy"

    # Replace mapping endpoint works.
    updated_payload = _spec_mapping_payload("HR vs Payroll Updated")
    put_resp = client.put(
        f"/api/v1/mappings/{m['id']}",
        headers=_auth_headers(org_a, csrf_a),
        json=updated_payload,
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["name"] == "HR vs Payroll Updated"

    # Cross-tenant isolation: Org B cannot read or delete Org A's mapping.
    reg_b, csrf_b = _register(client, "admin_b@example.com", "Org B")
    org_b = reg_b["memberships"][0]["organization_id"]
    assert client.get(f"/api/v1/mappings/{m['id']}", headers=_auth_headers(org_b, csrf_b)).status_code == 404
    assert client.delete(f"/api/v1/mappings/{m['id']}", headers=_auth_headers(org_b, csrf_b)).status_code == 404

    # Viewer RBAC: can read/list, cannot create/edit/duplicate/delete.
    _add_viewer(sf, org_a, "viewer_a@example.com")
    login_v = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer_a@example.com", "password": STRONG_PW},
    )
    assert login_v.status_code == 200
    csrf_v = login_v.cookies["datasync_csrf"]
    assert client.get("/api/v1/mappings", headers=_auth_headers(org_a, csrf_v)).status_code == 200
    assert client.get(f"/api/v1/mappings/{m['id']}", headers=_auth_headers(org_a, csrf_v)).status_code == 200
    assert (
        client.post(
            "/api/v1/mappings",
            headers=_auth_headers(org_a, csrf_v),
            json=_spec_mapping_payload("Viewer Attempt"),
        ).status_code
        == 403
    )


def test_end_to_end_spec_section_10_worked_example_and_results_api(env) -> None:
    client, sf, settings = env
    reg, csrf = _register(client, "ops@example.com", "Enterprise Ops")
    org_id = reg["memberships"][0]["organization_id"]
    headers = _auth_headers(org_id, csrf)

    ds_a = _upload_csv(client, org_id, csrf, "HR Export", "hr_export.csv", SPEC_CSV_A)
    ds_b = _upload_csv(client, org_id, csrf, "Payroll Export", "payroll_export.csv", SPEC_CSV_B)
    mapping = client.post("/api/v1/mappings", headers=headers, json=_spec_mapping_payload()).json()

    # Same dataset pair rejected.
    same = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={"name": "Bad Pair", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_a["id"], "mapping_id": mapping["id"]},
    )
    assert same.status_code == 422
    assert same.json()["error"]["code"] == ErrorCode.DATASET_PAIR_INVALID

    # Incompatible mapping rejected with missing column details.
    bad_map = client.post(
        "/api/v1/mappings",
        headers=headers,
        json={
            "name": "Wrong Cols",
            "fields": [{"dataset_a_column": "no_such_a", "dataset_b_column": "no_such_b", "is_key": True, "comparison_type": "string"}],
        },
    ).json()
    incompat = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={"name": "Incompat", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": bad_map["id"]},
    )
    assert incompat.status_code == 422
    assert incompat.json()["error"]["code"] == ErrorCode.MAPPING_INCOMPATIBLE
    assert len(incompat.json()["error"]["details"]) == 2

    # Create valid job -> 202 Accepted + Location header + no storage_key exposed.
    job_resp = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={
            "name": "March HR vs Payroll",
            "dataset_a_id": ds_a["id"],
            "dataset_b_id": ds_b["id"],
            "mapping_id": mapping["id"],
        },
    )
    assert job_resp.status_code == 202, job_resp.text
    job = job_resp.json()
    assert job_resp.headers["Location"] == f"/api/v1/reconciliation/{job['id']}"
    assert job["status"] == "queued"
    assert "storage_key" not in job["dataset_a_snapshot"]
    assert "storage_key" not in job["dataset_b_snapshot"]

    # Results not ready before worker runs -> 409 results_not_ready.
    not_ready = client.get(f"/api/v1/reconciliation/{job['id']}/results", headers=headers)
    assert not_ready.status_code == 409
    assert not_ready.json()["error"]["code"] == ErrorCode.RESULTS_NOT_READY

    # Deleting the mapping after queueing does NOT affect the job's snapshot.
    assert client.delete(f"/api/v1/mappings/{mapping['id']}", headers=headers).status_code == 204

    # Run worker once using current UTC time so the newly queued job is due.
    t0 = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1)
    outcome = run_once(sf, settings=settings, worker_id="test-w1", clock=lambda: t0)
    assert outcome == "completed"

    # Verify job stats match §10.5 exactly.
    detail = client.get(f"/api/v1/reconciliation/{job['id']}", headers=headers).json()
    assert detail["status"] == "completed"
    assert detail["rows_a"] == 12
    assert detail["rows_b"] == 13
    assert detail["result_count"] == 14
    assert detail["counts"] == {
        "matched": 5,
        "mismatched": 2,
        "missing_in_a": 3,
        "missing_in_b": 1,
        "duplicate": 1,
        "invalid": 2,
        "unprocessed": 0,
    }
    assert detail["success_rate"] == 35.71
    assert "storage_key" not in detail["dataset_a_snapshot"]

    # Verify results API pagination, classification filter, escaped LIKE search, unknown param rejection.
    all_res = client.get(f"/api/v1/reconciliation/{job['id']}/results?page_size=50", headers=headers).json()
    assert all_res["total"] == 14
    assert len(all_res["items"]) == 14

    mismatched = client.get(
        f"/api/v1/reconciliation/{job['id']}/results?classification=mismatched",
        headers=headers,
    ).json()
    assert mismatched["total"] == 2
    keys = [item["record_key"] for item in mismatched["items"]]
    assert keys == ["E003", "E009"]
    assert all(item["exception_id"] is not None and item["exception_status"] == "open" for item in mismatched["items"])

    # LIKE wildcard escaping: searching '%' must return 0 matches, not all 14.
    escaped = client.get(f"/api/v1/reconciliation/{job['id']}/results?q=%25", headers=headers).json()
    assert escaped["total"] == 0

    # Unknown query param rejected.
    assert client.get(f"/api/v1/reconciliation/{job['id']}/results?bogus=1", headers=headers).status_code == 422

    # Verify DB exceptions, history, attempts, and audit log events.
    with sf() as db:
        exc_count = len(db.execute(select(ExceptionRecord).where(ExceptionRecord.job_id == job["id"])).scalars().all())
        hist_count = len(db.execute(select(ExceptionHistory)).scalars().all())
        attempts = db.execute(
            select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job["id"])
        ).scalars().all()
        audits = {
            a.action
            for a in db.execute(
                select(AuditLog).where(AuditLog.entity_type == "reconciliation_job", AuditLog.entity_id == job["id"])
            ).scalars().all()
        }
    assert exc_count == 9
    assert hist_count == 9
    assert len(attempts) == 1
    assert attempts[0].status == AttemptStatus.COMPLETED.value
    assert {"reconciliation.created", "reconciliation.started", "reconciliation.completed"}.issubset(audits)


def test_d6_transient_retries_backoff_and_terminal_failure(env) -> None:
    client, sf, settings = env
    reg, csrf = _register(client, "retry@example.com", "Retry Org")
    org_id = reg["memberships"][0]["organization_id"]
    headers = _auth_headers(org_id, csrf)

    ds_a = _upload_csv(client, org_id, csrf, "Dataset A", "a.csv", b"id,val\n1,10\n")
    ds_b = _upload_csv(client, org_id, csrf, "Dataset B", "b.csv", b"id,val\n1,10\n")
    mapping = client.post(
        "/api/v1/mappings",
        headers=headers,
        json={
            "name": "Simple",
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "val", "dataset_b_column": "val", "comparison_type": "string"},
            ],
        },
    ).json()

    job_id = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={"name": "Retry Job", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    ).json()["id"]

    # Force next_attempt_at to fixed base time so backoff math is deterministic.
    base = datetime(2026, 4, 1, 0, 0, 0)
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        j.next_attempt_at = base
        db.commit()

    expected_delays = [60, 120, 240]
    now = base
    for i, delay in enumerate(expected_delays, start=1):
        claimed = claim_next_due_job(sf, worker_id=f"w-{i}", now=now)
        assert claimed is not None
        assert claimed.attempt_number == i

        res = finalize_job_failure(
            sf,
            claimed=claimed,
            exc=TransientJobError("io_temp", "Temporary storage timeout."),
            max_retries=3,
            backoff_base_seconds=60,
            now=now,
        )
        assert res == "retry_scheduled"

        # Before due time, job must NOT be claimed.
        assert claim_next_due_job(sf, worker_id="early", now=now + timedelta(seconds=delay - 1)) is None
        now = now + timedelta(seconds=delay)

    # 4th attempt exhausts retries -> terminal failed.
    claimed4 = claim_next_due_job(sf, worker_id="w-4", now=now)
    assert claimed4 is not None
    assert claimed4.attempt_number == 4
    res4 = finalize_job_failure(
        sf,
        claimed=claimed4,
        exc=TransientJobError("io_temp", "Temporary storage timeout."),
        max_retries=3,
        backoff_base_seconds=60,
        now=now,
    )
    assert res4 == "failed"

    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        assert j.status == JobStatus.FAILED.value
        assert j.attempt_count == 4
        assert j.retry_count == 3
        assert j.next_attempt_at is None
        attempts = db.execute(
            select(ReconciliationAttempt)
            .where(ReconciliationAttempt.job_id == job_id)
            .order_by(ReconciliationAttempt.attempt_number.asc())
        ).scalars().all()
        assert [a.retry_delay_seconds for a in attempts] == [60, 120, 240, None]
        assert all(a.status == AttemptStatus.FAILED_TRANSIENT.value for a in attempts)
        assert all(a.next_attempt_at is not None for a in attempts[:3])
        assert attempts[3].next_attempt_at is None

    assert backoff_delay_seconds(1, 60) == 60
    assert backoff_delay_seconds(2, 60) == 120
    assert backoff_delay_seconds(3, 60) == 240


def test_permanent_failure_stale_recovery_and_ownership_guard(env) -> None:
    client, sf, settings = env
    reg, csrf = _register(client, "guard@example.com", "Guard Org")
    org_id = reg["memberships"][0]["organization_id"]
    headers = _auth_headers(org_id, csrf)

    ds_a = _upload_csv(client, org_id, csrf, "Dataset A", "a.csv", b"id,val\n1,10\n")
    ds_b = _upload_csv(client, org_id, csrf, "Dataset B", "b.csv", b"id,val\n1,10\n")
    mapping = client.post(
        "/api/v1/mappings",
        headers=headers,
        json={
            "name": "GuardMap",
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "val", "dataset_b_column": "val", "comparison_type": "string"},
            ],
        },
    ).json()

    # Permanent failure (unknown error is never retried, safe message returned).
    cls_unknown = classify_failure(RuntimeError("internal secret path /etc/passwd"))
    assert not cls_unknown.is_transient
    assert "/etc/passwd" not in cls_unknown.safe_message

    job_perm = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={"name": "Perm Fail", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    ).json()["id"]
    # Corrupt config snapshot schema_version to trigger permanent EngineConfigError.
    with sf() as db:
        j = db.get(ReconciliationJob, job_perm)
        snap = dict(j.config_snapshot)
        snap["schema_version"] = 99
        j.config_snapshot = snap
        j.next_attempt_at = datetime(2026, 4, 2, 0, 0, 0)
        db.commit()
    assert run_once(sf, settings=settings, worker_id="w-perm", clock=lambda: datetime(2026, 4, 2, 0, 0, 0)) == "failed"
    with sf() as db:
        j = db.get(ReconciliationJob, job_perm)
        assert j.status == JobStatus.FAILED.value
        assert j.retry_count == 0
        assert j.attempt_count == 1
        att = db.execute(
            select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_perm)
        ).scalar_one()
        assert att.status == AttemptStatus.FAILED_PERMANENT.value

    # Stale worker recovery + ownership guard preventing double finalization.
    job_stale = client.post(
        "/api/v1/reconciliation",
        headers=headers,
        json={"name": "Stale Job", "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    ).json()["id"]
    t_claim = datetime(2026, 4, 3, 0, 0, 0)
    with sf() as db:
        j = db.get(ReconciliationJob, job_stale)
        j.next_attempt_at = t_claim
        db.commit()
    stale_claimed = claim_next_due_job(sf, worker_id="dead-worker", now=t_claim)
    assert stale_claimed is not None

    recovered = recover_stale_jobs(
        sf,
        stale_after_seconds=300,
        max_retries=3,
        backoff_base_seconds=60,
        now=t_claim + timedelta(seconds=301),
    )
    assert recovered == 1

    # Old worker tries to finalize -> rejected by ownership+attempt guard (zero results persisted).
    from app.engine import reconcile

    outcome = reconcile([{"id": "1", "val": "10"}], [{"id": "1", "val": "10"}], stale_claimed.config_snapshot)
    assert finalize_job_success(sf, claimed=stale_claimed, outcome=outcome, now=t_claim + timedelta(seconds=310)) is False
    with sf() as db:
        assert len(db.execute(select(ReconciliationResult).where(ReconciliationResult.job_id == job_stale)).scalars().all()) == 0
