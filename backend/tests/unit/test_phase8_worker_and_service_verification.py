"""Focused Phase 8 verification tests: WorkerRunner, worker __main__, and reconciliation_service branches."""

from __future__ import annotations

import runpy
import signal
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, select, text
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import OperationalError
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
from app.core.security import hash_password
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
from app.processing.storage import LocalFileStorage, StoragePathError
from app.services.reconciliation_service import _strip_storage_key
from app.worker import __main__ as worker_main
from app.worker.queue import (
    claim_next_due_job,
    classify_failure,
    heartbeat_job,
)
from app.worker.runner import WorkerRunner, process_claimed_job, run_once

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
        ExceptionHistory.__table__,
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
        "worker_max_retries": 3,
        "worker_retry_backoff_base_seconds": 60,
        "worker_stale_after_seconds": 300,
        "worker_poll_interval_seconds": 1,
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


def _register(client: TestClient, email: str, org_name: str) -> tuple[int, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PW,
            "full_name": "Worker Verifier",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["memberships"][0]["organization_id"], resp.cookies["datasync_csrf"]


def _headers(org_id: int, csrf: str) -> dict[str, str]:
    return {ORG_HEADER_NAME: str(org_id), "X-CSRF-Token": csrf}


def _seed_pair_and_mapping(
    client: TestClient,
    org_id: int,
    csrf: str,
    *,
    scenario: str = "custom",
    map_name: str = "Simple Pair",
) -> tuple[dict, dict, dict]:
    h = _headers(org_id, csrf)
    ds_a = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{map_name} A"},
        files={"file": ("a.csv", b"id,val\n1,alpha\n", "text/csv")},
    ).json()
    ds_b = client.post(
        "/api/v1/datasets/upload",
        headers=h,
        data={"name": f"{map_name} B"},
        files={"file": ("b.csv", b"id,val\n1,alpha\n", "text/csv")},
    ).json()
    mapping = client.post(
        "/api/v1/mappings",
        headers=h,
        json={
            "name": map_name,
            "scenario": scenario,
            "fields": [
                {"dataset_a_column": "id", "dataset_b_column": "id", "is_key": True, "comparison_type": "string"},
                {"dataset_a_column": "val", "dataset_b_column": "val", "comparison_type": "string"},
            ],
        },
    ).json()
    return ds_a, ds_b, mapping


def _create_job(client: TestClient, org_id: int, csrf: str, name: str, ds_a: dict, ds_b: dict, mapping: dict) -> dict:
    resp = client.post(
        "/api/v1/reconciliation",
        headers=_headers(org_id, csrf),
        json={"name": name, "dataset_a_id": ds_a["id"], "dataset_b_id": ds_b["id"], "mapping_id": mapping["id"]},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. WorkerRunner & process_claimed_job tests
# ---------------------------------------------------------------------------


def test_worker_runner_polling_startup_and_graceful_shutdown(env) -> None:
    _client, sf, settings = env
    runner = WorkerRunner(sf, settings)
    assert runner.worker_id
    assert not runner._stop_event.is_set()

    # Empty queue: run_once returns None cleanly.
    assert run_once(sf, settings=settings, worker_id=runner.worker_id) is None

    # run_forever processes immediately when work exists, waits when idle, and exits on stop().
    outcomes = iter(["completed", None])
    wait_calls: list[float] = []

    def _fake_run_once(_sf, *, settings, worker_id):
        assert worker_id == runner.worker_id
        return next(outcomes)

    def _fake_wait(timeout):
        wait_calls.append(timeout)
        runner.stop()
        return True

    with patch("app.worker.runner.run_once", side_effect=_fake_run_once):
        with patch.object(runner._stop_event, "wait", side_effect=_fake_wait):
            runner.run_forever()

    assert wait_calls == [settings.worker_poll_interval_seconds]
    assert runner._stop_event.is_set()


def test_worker_runner_sigint_sigterm_and_non_main_thread(env) -> None:
    _client, sf, settings = env
    runner = WorkerRunner(sf, settings)
    registered: dict[int, object] = {}

    def _fake_signal(sig, handler):
        registered[sig] = handler

    with patch("app.worker.runner.signal.signal", side_effect=_fake_signal):
        runner.install_signal_handlers()

    assert signal.SIGINT in registered
    assert signal.SIGTERM in registered

    # Trigger SIGINT handler -> sets stop event.
    registered[signal.SIGINT](signal.SIGINT, None)
    assert runner._stop_event.is_set()

    # Trigger SIGTERM handler on a fresh runner -> sets stop event.
    runner2 = WorkerRunner(sf, settings)
    registered.clear()
    with patch("app.worker.runner.signal.signal", side_effect=_fake_signal):
        runner2.install_signal_handlers()
    registered[signal.SIGTERM](signal.SIGTERM, None)
    assert runner2._stop_event.is_set()

    # Non-main thread ValueError from signal.signal is swallowed cleanly.
    runner3 = WorkerRunner(sf, settings)
    errors: list[Exception] = []

    def _thread_target():
        try:
            runner3.install_signal_handlers()
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    t = threading.Thread(target=_thread_target)
    t.start()
    t.join(timeout=5)
    assert not t.is_alive()
    assert errors == []


def test_runner_invalid_snapshot_missing_file_storage_error_and_unexpected_error(env) -> None:
    client, sf, settings = env
    org_id, csrf = _register(client, "runner_err@example.com", "Runner Errors Org")
    ds_a, ds_b, mapping = _seed_pair_and_mapping(client, org_id, csrf)
    t0 = datetime(2026, 5, 1, 12, 0, 0)

    def _queue_job_at(name: str, mutate=None) -> int:
        job_id = _create_job(client, org_id, csrf, name, ds_a, ds_b, mapping)["id"]
        with sf() as db:
            j = db.get(ReconciliationJob, job_id)
            j.next_attempt_at = t0
            if mutate:
                mutate(j)
            db.commit()
        return job_id

    # A. Incomplete dataset snapshot (missing storage_key / bad format) -> failed_permanent.
    def _corrupt_snap(j: ReconciliationJob) -> None:
        snap = dict(j.dataset_a_snapshot)
        snap["storage_key"] = ""
        snap["file_format"] = "parquet"
        j.dataset_a_snapshot = snap

    job_bad_snap = _queue_job_at("Bad Snapshot", _corrupt_snap)
    assert run_once(sf, settings=settings, worker_id="w-snap", clock=lambda: t0) == "failed"
    with sf() as db:
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_bad_snap)).scalar_one()
        assert att.status == AttemptStatus.FAILED_PERMANENT.value
        assert att.failure_reason_code == "invalid_dataset_snapshot"

    # B. Missing dataset file on disk -> FileNotFoundError -> failed_permanent.
    def _missing_file(j: ReconciliationJob) -> None:
        snap = dict(j.dataset_a_snapshot)
        snap["storage_key"] = "org-999/does-not-exist.csv"
        j.dataset_a_snapshot = snap

    job_missing = _queue_job_at("Missing File", _missing_file)
    assert run_once(sf, settings=settings, worker_id="w-miss", clock=lambda: t0) == "failed"
    with sf() as db:
        j = db.get(ReconciliationJob, job_missing)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_missing)).scalar_one()
        assert j.status == JobStatus.FAILED.value
        assert att.failure_reason_code == "dataset_file_missing"
        assert "does-not-exist.csv" not in (j.error_message or "")

    # C. StoragePathError (traversal attempt in snapshot key) -> failed_permanent.
    def _traversal_key(j: ReconciliationJob) -> None:
        snap = dict(j.dataset_a_snapshot)
        snap["storage_key"] = "../../secret.csv"
        j.dataset_a_snapshot = snap

    job_trav = _queue_job_at("Traversal Key", _traversal_key)
    assert run_once(sf, settings=settings, worker_id="w-trav", clock=lambda: t0) == "failed"
    with sf() as db:
        j = db.get(ReconciliationJob, job_trav)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_trav)).scalar_one()
        assert att.status == AttemptStatus.FAILED_PERMANENT.value
        assert att.failure_reason_code == "invalid_storage_key"
        assert "secret.csv" not in (j.error_message or "")

    # D. Transient storage TimeoutError -> retry_scheduled with safe message.
    job_timeout = _queue_job_at("Storage Timeout")
    claimed_to = claim_next_due_job(sf, worker_id="w-to", now=t0)
    assert claimed_to is not None
    with patch.object(LocalFileStorage, "resolve_key", side_effect=TimeoutError("nfs mount hung /mnt/secret")):
        res_to = process_claimed_job(sf, claimed=claimed_to, settings=settings, clock=lambda: t0)
    assert res_to == "retry_scheduled"
    with sf() as db:
        j = db.get(ReconciliationJob, job_timeout)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_timeout)).scalar_one()
        assert j.status == JobStatus.QUEUED.value
        assert j.retry_count == 1
        assert att.status == AttemptStatus.FAILED_TRANSIENT.value
        assert att.failure_reason_code == "io_temporary_error"
        assert "/mnt/secret" not in (att.failure_message or "")

    # E. Unexpected RuntimeError inside engine -> permanent failure, sanitized message.
    job_boom = _queue_job_at("Unexpected Error")
    with patch("app.worker.runner.reconcile", side_effect=RuntimeError("boom /internal/path")):
        assert run_once(sf, settings=settings, worker_id="w-boom", clock=lambda: t0) == "failed"
    with sf() as db:
        j = db.get(ReconciliationJob, job_boom)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_boom)).scalar_one()
        assert j.status == JobStatus.FAILED.value
        assert j.retry_count == 0
        assert att.status == AttemptStatus.FAILED_PERMANENT.value
        assert att.failure_reason_code == "unexpected_error"
        assert "/internal/path" not in (j.error_message or "")


def test_runner_heartbeat_updates_timestamps_and_stale_recovery_runs_in_run_once(env) -> None:
    client, sf, settings = env
    org_id, csrf = _register(client, "hb@example.com", "Heartbeat Org")
    ds_a, ds_b, mapping = _seed_pair_and_mapping(client, org_id, csrf)

    job_id = _create_job(client, org_id, csrf, "Heartbeat Job", ds_a, ds_b, mapping)["id"]
    t0 = datetime(2026, 5, 2, 10, 0, 0)
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        j.next_attempt_at = t0
        db.commit()

    claimed = claim_next_due_job(sf, worker_id="w-hb", now=t0)
    assert claimed is not None

    t1 = t0 + timedelta(seconds=30)
    assert heartbeat_job(sf, job_id=job_id, worker_id="w-hb", attempt_number=1, now=t1) is True
    # Wrong worker_id or attempt_number is rejected.
    assert heartbeat_job(sf, job_id=job_id, worker_id="other", attempt_number=1, now=t1) is False
    assert heartbeat_job(sf, job_id=job_id, worker_id="w-hb", attempt_number=99, now=t1) is False

    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_id)).scalar_one()
        assert j.heartbeat_at == t1
        assert att.heartbeat_at == t1

    # Advance past stale threshold -> run_once recovers stale job and schedules retry (60s backoff).
    t_stale = t1 + timedelta(seconds=settings.worker_stale_after_seconds + 1)
    assert run_once(sf, settings=settings, worker_id="w-reclaimer", clock=lambda: t_stale) is None
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        att = db.execute(select(ReconciliationAttempt).where(ReconciliationAttempt.job_id == job_id)).scalar_one()
        assert j.status == JobStatus.QUEUED.value
        assert j.retry_count == 1
        assert j.next_attempt_at == t_stale + timedelta(seconds=60)
        assert att.status == AttemptStatus.FAILED_TRANSIENT.value
        assert att.failure_reason_code == "worker_stale"

    # Once retry is due, another worker completes it cleanly.
    t_retry = t_stale + timedelta(seconds=60)
    assert run_once(sf, settings=settings, worker_id="w-reclaimer", clock=lambda: t_retry) == "completed"
    with sf() as db:
        j = db.get(ReconciliationJob, job_id)
        assert j.status == JobStatus.COMPLETED.value
        assert j.attempt_count == 2


def test_classify_failure_additional_branches() -> None:
    db_err = OperationalError("SELECT 1", {}, Exception("lost connection"))
    assert classify_failure(db_err).is_transient is True
    assert classify_failure(db_err).reason_code == "db_operational_error"
    assert classify_failure(StoragePathError("bad")).reason_code == "invalid_storage_key"
    assert classify_failure(AssertionError("invariant")).reason_code == "engine_invariant_error"


# ---------------------------------------------------------------------------
# 2. app/worker/__main__.py tests
# ---------------------------------------------------------------------------


def test_worker_entrypoint_main_initializes_and_exits_cleanly() -> None:
    fake_settings = MagicMock(python_log_level="INFO")
    fake_sf = MagicMock()
    fake_runner = MagicMock()

    with (
        patch("app.worker.__main__.get_settings", return_value=fake_settings) as m_settings,
        patch("app.worker.__main__.configure_logging") as m_logging,
        patch("app.worker.__main__.get_session_factory", return_value=fake_sf) as m_sf,
        patch("app.worker.__main__.WorkerRunner", return_value=fake_runner) as m_runner_cls,
    ):
        rc = worker_main.main()

    assert rc == 0
    m_settings.assert_called_once_with()
    m_logging.assert_called_once_with("INFO")
    m_sf.assert_called_once_with()
    m_runner_cls.assert_called_once_with(fake_sf, fake_settings)
    fake_runner.install_signal_handlers.assert_called_once_with()
    fake_runner.run_forever.assert_called_once_with()


def test_worker_entrypoint_startup_error_propagates_and_module_exits_zero() -> None:
    with patch("app.worker.__main__.get_settings", side_effect=RuntimeError("invalid env")):
        with pytest.raises(RuntimeError, match="invalid env"):
            worker_main.main()

    fake_settings = MagicMock(python_log_level="WARNING")
    fake_runner = MagicMock()
    with (
        patch("app.core.config.get_settings", return_value=fake_settings),
        patch("app.core.logging.configure_logging"),
        patch("app.db.session.get_session_factory", return_value=MagicMock()),
        patch("app.worker.runner.WorkerRunner", return_value=fake_runner),
    ):
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_path(worker_main.__file__, run_name="__main__")
    assert exc_info.value.code == 0
    fake_runner.install_signal_handlers.assert_called_once_with()
    fake_runner.run_forever.assert_called_once_with()


# ---------------------------------------------------------------------------
# 3. Reconciliation service & endpoint uncovered branches
# ---------------------------------------------------------------------------


def test_reconciliation_service_missing_resources_isolation_rbac_and_filters(env) -> None:
    client, sf, settings = env
    assert _strip_storage_key(None) == {}
    assert _strip_storage_key({"id": 1, "storage_key": "secret/a.csv"}) == {"id": 1}

    org_a, csrf_a = _register(client, "svc_a@example.com", "Service Org A")
    ds_a1, ds_a2, map_a = _seed_pair_and_mapping(client, org_a, csrf_a, scenario="financial", map_name="OrgA Map")
    job_a = _create_job(client, org_a, csrf_a, "Alpha Finance Run", ds_a1, ds_a2, map_a)

    org_b, csrf_b = _register(client, "svc_b@example.com", "Service Org B")
    h_b = _headers(org_b, csrf_b)
    ds_b1, ds_b2, map_b = _seed_pair_and_mapping(client, org_b, csrf_b, scenario="inventory", map_name="OrgB Map")
    _create_job(client, org_b, csrf_b, "Beta Inventory Run", ds_b1, ds_b2, map_b)

    # Cross-tenant detail and results from Org B -> 404.
    assert client.get(f"/api/v1/reconciliation/{job_a['id']}", headers=h_b).status_code == 404
    assert client.get(f"/api/v1/reconciliation/{job_a['id']}/results", headers=h_b).status_code == 404

    # Log back in as Org A admin to verify missing/cross-tenant references on POST and list filters.
    login_a0 = client.post("/api/v1/auth/login", json={"email": "svc_a@example.com", "password": STRONG_PW})
    assert login_a0.status_code == 200
    h_a = _headers(org_a, login_a0.cookies["datasync_csrf"])

    # Missing / cross-tenant dataset_a, dataset_b, mapping -> 404.
    assert (
        client.post(
            "/api/v1/reconciliation",
            headers=h_a,
            json={"name": "Cross A", "dataset_a_id": ds_b1["id"], "dataset_b_id": ds_a2["id"], "mapping_id": map_a["id"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/reconciliation",
            headers=h_a,
            json={"name": "Cross B", "dataset_a_id": ds_a1["id"], "dataset_b_id": ds_b2["id"], "mapping_id": map_a["id"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/reconciliation",
            headers=h_a,
            json={"name": "Cross Map", "dataset_a_id": ds_a1["id"], "dataset_b_id": ds_a2["id"], "mapping_id": map_b["id"]},
        ).status_code
        == 404
    )
    assert client.get("/api/v1/reconciliation/999999", headers=h_a).status_code == 404

    # List jobs with filters (q, status, scenario, dataset_id, date_from, date_to, sort, unknown param).
    today = datetime.now(timezone.utc).date().isoformat()
    listed = client.get(
        "/api/v1/reconciliation",
        headers=h_a,
        params={
            "q": "Alpha",
            "status": "queued",
            "scenario": "financial",
            "dataset_id": ds_a2["id"],
            "date_from": today,
            "date_to": today,
            "sort_by": "name",
            "sort_order": "asc",
        },
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == job_a["id"]

    # Escaped LIKE wildcard in job list returns 0 matches.
    assert client.get("/api/v1/reconciliation", headers=h_a, params={"q": "%"}).json()["total"] == 0
    # Unknown query param rejected with 422.
    assert client.get("/api/v1/reconciliation", headers=h_a, params={"unexpected": "1"}).status_code == 422

    # Viewer can list/get, cannot create (403).
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with sf() as db:
        v = User(
            email="viewer_svc@example.com",
            full_name="Viewer Svc",
            password_hash=hash_password(STRONG_PW),
            system_role="user",
            is_active=True,
            token_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(v)
        db.flush()
        db.add(OrganizationMember(organization_id=org_a, user_id=v.id, role=MemberRole.VIEWER.value, created_at=now))
        db.commit()

    login_v = client.post("/api/v1/auth/login", json={"email": "viewer_svc@example.com", "password": STRONG_PW})
    assert login_v.status_code == 200
    h_v = _headers(org_a, login_v.cookies["datasync_csrf"])
    assert client.get("/api/v1/reconciliation", headers=h_v).status_code == 200
    assert (
        client.post(
            "/api/v1/reconciliation",
            headers=h_v,
            json={"name": "Viewer Run", "dataset_a_id": ds_a1["id"], "dataset_b_id": ds_a2["id"], "mapping_id": map_a["id"]},
        ).status_code
        == 403
    )

    # Rate limit exceeded on POST /reconciliation -> 429 + Retry-After + auth.rate_limited audit.
    login_a = client.post("/api/v1/auth/login", json={"email": "svc_a@example.com", "password": STRONG_PW})
    h_a2 = _headers(org_a, login_a.cookies["datasync_csrf"])
    denied = RateLimitResult(
        allowed=False,
        bucket="reconciliation_user",
        limit=30,
        current_count=31,
        remaining=0,
        window_start=now,
        retry_after_seconds=42,
    )
    with patch.object(RateLimiter, "check_and_increment", return_value=denied):
        rl_resp = client.post(
            "/api/v1/reconciliation",
            headers=h_a2,
            json={"name": "Limited Run", "dataset_a_id": ds_a1["id"], "dataset_b_id": ds_a2["id"], "mapping_id": map_a["id"]},
        )
    assert rl_resp.status_code == 429
    assert rl_resp.json()["error"]["code"] == ErrorCode.RATE_LIMITED
    assert rl_resp.headers.get("Retry-After") == "42"
    with sf() as db:
        rl_audits = db.execute(select(AuditLog).where(AuditLog.action == "auth.rate_limited")).scalars().all()
        assert len(rl_audits) >= 1
