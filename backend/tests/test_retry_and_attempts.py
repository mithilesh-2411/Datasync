"""D6 retry contract and reconciliation_attempts lifecycle tests."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ReconciliationAttempt, ReconciliationJob
from tests.factories import make_attempt, make_job_context
from tests.helpers import expect_integrity_error

BASE = datetime(2026, 12, 24, 12, 0, 0, 123456)


def test_job_retry_lifecycle_with_full_attempt_history_is_accepted(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job
    assert job.status == "queued"
    assert job.attempt_count == 0
    assert job.retry_count == 0
    assert job.next_attempt_at is not None

    # --- Claim attempt 1 (initial attempt) -------------------------------
    t0 = BASE
    attempt1 = make_attempt(
        db, job, attempt_number=1, worker_id="worker-a", started_at=t0, heartbeat_at=t0
    )
    job.status = "running"
    job.attempt_count = 1
    job.worker_id = "worker-a"
    job.heartbeat_at = t0
    job.started_at = t0
    job.next_attempt_at = None
    db.flush()

    # --- Attempt 1 transient failure schedules retry 1 (60 s) ------------
    finished1 = t0 + timedelta(seconds=5)
    due1 = finished1 + timedelta(seconds=60)
    attempt1.status = "failed_transient"
    attempt1.finished_at = finished1
    attempt1.failure_reason_code = "db_operational_error"
    attempt1.failure_message = "Deadlock while writing results."
    attempt1.retry_delay_seconds = 60
    attempt1.next_attempt_at = due1
    job.status = "queued"
    job.retry_count = 1
    job.next_attempt_at = due1
    job.worker_id = None
    job.heartbeat_at = None
    job.started_at = None
    db.flush()
    assert job.attempt_count == job.retry_count == 1

    # --- Claim attempt 2 ------------------------------------------------
    t1 = due1
    attempt2 = make_attempt(
        db, job, attempt_number=2, worker_id="worker-b", started_at=t1, heartbeat_at=t1
    )
    job.status = "running"
    job.attempt_count = 2
    job.worker_id = "worker-b"
    job.heartbeat_at = t1
    job.started_at = t1
    job.next_attempt_at = None
    db.flush()
    assert job.attempt_count == job.retry_count + 1

    # --- Attempt 2 transient failure schedules retry 2 (120 s) -----------
    finished2 = t1 + timedelta(seconds=7)
    due2 = finished2 + timedelta(seconds=120)
    attempt2.status = "failed_transient"
    attempt2.finished_at = finished2
    attempt2.failure_reason_code = "db_connection_error"
    attempt2.failure_message = "Database connection dropped during processing."
    attempt2.retry_delay_seconds = 120
    attempt2.next_attempt_at = due2
    job.status = "queued"
    job.retry_count = 2
    job.next_attempt_at = due2
    job.worker_id = None
    job.heartbeat_at = None
    job.started_at = None
    db.flush()

    # --- Claim attempt 3 ------------------------------------------------
    t2 = due2
    attempt3 = make_attempt(
        db, job, attempt_number=3, worker_id="worker-c", started_at=t2, heartbeat_at=t2
    )
    job.status = "running"
    job.attempt_count = 3
    job.worker_id = "worker-c"
    job.heartbeat_at = t2
    job.started_at = t2
    job.next_attempt_at = None
    db.flush()

    # --- Attempt 3 transient failure schedules retry 3 (240 s) -----------
    finished3 = t2 + timedelta(seconds=9)
    due3 = finished3 + timedelta(seconds=240)
    attempt3.status = "failed_transient"
    attempt3.finished_at = finished3
    attempt3.failure_reason_code = "file_io_error"
    attempt3.failure_message = "Shared volume temporarily unavailable."
    attempt3.retry_delay_seconds = 240
    attempt3.next_attempt_at = due3
    job.status = "queued"
    job.retry_count = 3
    job.next_attempt_at = due3
    job.worker_id = None
    job.heartbeat_at = None
    job.started_at = None
    db.flush()
    assert job.attempt_count == job.retry_count == 3
    assert job.retry_count == 3  # ceiling

    # --- Claim attempt 4 (last permitted attempt) ------------------------
    t3 = due3
    attempt4 = make_attempt(
        db, job, attempt_number=4, worker_id="worker-d", started_at=t3, heartbeat_at=t3
    )
    job.status = "running"
    job.attempt_count = 4
    job.worker_id = "worker-d"
    job.heartbeat_at = t3
    job.started_at = t3
    job.next_attempt_at = None
    db.flush()

    # --- Attempt 4 permanent failure: terminal, no further retry ---------
    finished4 = t3 + timedelta(seconds=11)
    attempt4.status = "failed_permanent"
    attempt4.finished_at = finished4
    attempt4.failure_reason_code = "invalid_config"
    attempt4.failure_message = "Mapping configuration is invalid."
    job.status = "failed"
    job.failed_at = finished4
    job.heartbeat_at = finished4
    job.error_message = "Reconciliation failed permanently: mapping configuration is invalid."
    job.worker_id = None
    job.next_attempt_at = None
    db.flush()

    # Everything survives a reload from MySQL with history intact.
    db.expire_all()
    stored_job = db.get(ReconciliationJob, job.id)
    assert stored_job is not None
    assert stored_job.status == "failed"
    assert stored_job.attempt_count == 4
    assert stored_job.retry_count == 3
    assert stored_job.next_attempt_at is None
    assert stored_job.failed_at == finished4
    assert stored_job.completed_at is None

    attempts = db.scalars(
        select(ReconciliationAttempt)
        .where(ReconciliationAttempt.job_id == stored_job.id)
        .order_by(ReconciliationAttempt.attempt_number)
    ).all()
    assert [(a.attempt_number, a.status, a.retry_delay_seconds) for a in attempts] == [
        (1, "failed_transient", 60),
        (2, "failed_transient", 120),
        (3, "failed_transient", 240),
        (4, "failed_permanent", None),
    ]
    assert [a.failure_reason_code for a in attempts] == [
        "db_operational_error",
        "db_connection_error",
        "file_io_error",
        "invalid_config",
    ]
    assert [a.next_attempt_at for a in attempts] == [due1, due2, due3, None]
    assert all(a.finished_at is not None and a.finished_at >= a.started_at for a in attempts)


def test_completed_attempt_lifecycle_is_accepted(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job
    started = BASE
    finished = started + timedelta(seconds=12, microseconds=345678)
    attempt = make_attempt(
        db, job, attempt_number=1, worker_id="worker-a", started_at=started, heartbeat_at=started
    )

    job.status = "running"
    job.attempt_count = 1
    job.worker_id = "worker-a"
    job.started_at = started
    job.heartbeat_at = finished
    job.next_attempt_at = None
    db.flush()

    attempt.status = "completed"
    attempt.heartbeat_at = finished
    attempt.finished_at = finished
    job.status = "completed"
    job.completed_at = finished
    job.heartbeat_at = finished
    job.worker_id = None
    job.rows_a = 2
    job.rows_b = 2
    job.result_count = 2
    job.matched_count = 2
    job.success_rate = 100
    db.flush()

    db.expire_all()
    stored_attempt = db.get(ReconciliationAttempt, attempt.id)
    stored_job = db.get(ReconciliationJob, job.id)
    assert stored_attempt is not None and stored_attempt.status == "completed"
    assert stored_attempt.finished_at == finished
    assert stored_attempt.failure_reason_code is None
    assert stored_attempt.retry_delay_seconds is None
    assert stored_attempt.next_attempt_at is None
    assert stored_job is not None and stored_job.status == "completed"
    assert stored_job.completed_at == finished


def _attempt_kwargs(**overrides):
    started = overrides.pop("started_at", BASE)
    kwargs = {
        "started_at": started,
        "heartbeat_at": overrides.pop("heartbeat_at", started),
    }
    kwargs.update(overrides)
    return kwargs


def test_attempt_running_consistency_and_heartbeat_checks(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job

    # Valid running rows: heartbeat equal to start, and later than start.
    make_attempt(db, job, attempt_number=1, status="running", started_at=BASE, heartbeat_at=BASE)
    make_attempt(
        db,
        job,
        attempt_number=2,
        status="running",
        started_at=BASE,
        heartbeat_at=BASE + timedelta(seconds=3),
    )

    # ck_attempts_heartbeat: heartbeat may not precede started_at.
    with expect_integrity_error(db):
        make_attempt(
            db,
            job,
            attempt_number=3,
            status="running",
            started_at=BASE,
            heartbeat_at=BASE - timedelta(microseconds=1),
        )

    finished = BASE + timedelta(seconds=5)
    # ck_attempts_running_consistency: no close/retry/failure fields while running.
    invalid_running = (
        {"finished_at": finished},
        {"failure_reason_code": "db_operational_error"},
        {"failure_message": "boom"},
        {"retry_delay_seconds": 60},
        {"next_attempt_at": finished},
    )
    for overrides in invalid_running:
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=3,
                status="running",
                **_attempt_kwargs(**overrides),
            )


def test_attempt_completed_consistency_checks(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job
    finished = BASE + timedelta(seconds=5)

    # Valid completed row.
    make_attempt(
        db,
        job,
        attempt_number=1,
        status="completed",
        started_at=BASE,
        heartbeat_at=BASE + timedelta(seconds=1),
        finished_at=finished,
    )

    with expect_integrity_error(db):
        make_attempt(
            db, job, attempt_number=2, status="completed", **_attempt_kwargs(finished_at=None)
        )
    with expect_integrity_error(db):
        make_attempt(
            db,
            job,
            attempt_number=2,
            status="completed",
            **_attempt_kwargs(finished_at=BASE - timedelta(seconds=1)),
        )
    invalid_completed = (
        {"finished_at": finished, "failure_reason_code": "worker_stale"},
        {"finished_at": finished, "failure_message": "should not be present"},
        {"finished_at": finished, "retry_delay_seconds": 60},
        {"finished_at": finished, "next_attempt_at": finished + timedelta(seconds=60)},
    )
    for overrides in invalid_completed:
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=2,
                status="completed",
                **_attempt_kwargs(**overrides),
            )


def test_attempt_failed_transient_consistency_checks(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job
    finished = BASE + timedelta(seconds=8)

    # Valid scheduled retry and valid exhausted transient failure.
    make_attempt(
        db,
        job,
        attempt_number=1,
        status="failed_transient",
        started_at=BASE,
        finished_at=finished,
        failure_reason_code="worker_stale",
        failure_message="Worker lease expired; attempt recovered as stale.",
        retry_delay_seconds=60,
        next_attempt_at=finished + timedelta(seconds=60),
    )
    make_attempt(
        db,
        job,
        attempt_number=2,
        status="failed_transient",
        started_at=BASE,
        finished_at=finished,
        failure_reason_code="db_operational_error",
        failure_message="Transient failure on the final permitted attempt.",
    )

    base_failure = {
        "finished_at": finished,
        "failure_reason_code": "db_operational_error",
        "failure_message": "Transient failure.",
    }
    invalid_transient = (
        {"finished_at": None},
        {"finished_at": BASE - timedelta(seconds=1)},
        {"failure_reason_code": None},
        {"failure_message": None},
        {"retry_delay_seconds": 60},
        {"next_attempt_at": finished + timedelta(seconds=60)},
        {"retry_delay_seconds": 0, "next_attempt_at": finished + timedelta(seconds=60)},
        {"retry_delay_seconds": -5, "next_attempt_at": finished + timedelta(seconds=60)},
        {"retry_delay_seconds": 60, "next_attempt_at": finished - timedelta(seconds=1)},
        {"retry_delay_seconds": 0},
        {"retry_delay_seconds": -5},
    )
    for overrides in invalid_transient:
        kwargs = {**base_failure, **overrides}
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=3,
                status="failed_transient",
                **_attempt_kwargs(**kwargs),
            )

    # ck_attempts_failure_text: blank reason/message strings are rejected.
    for overrides in (
        {"failure_reason_code": "   "},
        {"failure_message": "   "},
        {"failure_reason_code": ""},
        {"failure_message": ""},
    ):
        kwargs = {**base_failure, **overrides}
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=3,
                status="failed_transient",
                **_attempt_kwargs(**kwargs),
            )


def test_attempt_failed_permanent_consistency_checks(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job
    finished = BASE + timedelta(seconds=4)

    # Valid permanent failure.
    make_attempt(
        db,
        job,
        attempt_number=1,
        status="failed_permanent",
        started_at=BASE,
        finished_at=finished,
        failure_reason_code="dataset_parse_error",
        failure_message="Dataset header does not match the saved mapping snapshot.",
    )

    base_failure = {
        "finished_at": finished,
        "failure_reason_code": "dataset_parse_error",
        "failure_message": "Permanent failure.",
    }
    invalid_permanent = (
        {"finished_at": None},
        {"finished_at": BASE - timedelta(seconds=1)},
        {"failure_reason_code": None},
        {"failure_message": None},
        {"retry_delay_seconds": 60},
        {"next_attempt_at": finished + timedelta(seconds=60)},
        {"retry_delay_seconds": 60, "next_attempt_at": finished + timedelta(seconds=60)},
    )
    for overrides in invalid_permanent:
        kwargs = {**base_failure, **overrides}
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=2,
                status="failed_permanent",
                **_attempt_kwargs(**kwargs),
            )

    for overrides in ({"failure_reason_code": "   "}, {"failure_message": "   "}):
        kwargs = {**base_failure, **overrides}
        with expect_integrity_error(db):
            make_attempt(
                db,
                job,
                attempt_number=2,
                status="failed_permanent",
                **_attempt_kwargs(**kwargs),
            )


def test_attempt_number_status_and_default_checks(db: Session) -> None:
    ctx = make_job_context(db)
    job = ctx.job

    # Valid boundaries of attempt_number.
    make_attempt(db, job, attempt_number=1, status="running", started_at=BASE, heartbeat_at=BASE)
    make_attempt(db, job, attempt_number=4, status="running", started_at=BASE, heartbeat_at=BASE)

    for number in (0, -1, 5):
        with expect_integrity_error(db):
            make_attempt(db, job, attempt_number=number, status="running", started_at=BASE)

    for status in ("failed", "queued", "", "running_typo"):
        with expect_integrity_error(db):
            make_attempt(db, job, attempt_number=2, status=status, started_at=BASE)

    # ck_attempts_status default: omitting status inserts 'running'.
    no_status = ReconciliationAttempt(
        organization_id=job.organization_id,
        job_id=job.id,
        attempt_number=2,
        worker_id="worker-default",
        started_at=BASE,
        heartbeat_at=BASE,
    )
    db.add(no_status)
    db.flush()
    db.refresh(no_status)
    assert no_status.status == "running"
