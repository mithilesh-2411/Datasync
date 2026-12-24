"""Datetime(6)/UTC round trips and JSON, DECIMAL, BOOLEAN, MEDIUMTEXT behavior."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import (
    ColumnMapping,
    ColumnMappingField,
    Dataset,
    ExceptionRecord,
    NotificationLog,
    ReconciliationAttempt,
    User,
)
from tests.factories import (
    make_dataset,
    make_full_stack,
    make_job_context,
    make_mapping_field,
    make_org,
    make_result,
    make_user,
)
from tests.helpers import scalar


def test_datetime6_values_round_trip_with_microseconds(db: Session) -> None:
    stack = make_full_stack(db)
    base = datetime(2026, 12, 24, 10, 15, 30, 123456)

    def at(index: int, **kwargs) -> datetime:
        return base + timedelta(microseconds=index * 137, **kwargs)

    # Running attempts cannot carry finished_at; make it a valid completed row.
    stack.attempt.status = "completed"

    pairs: list[tuple[object, str, datetime]] = [
        (stack.user, "last_login_at", at(1)),
        (stack.user, "created_at", at(2)),
        (stack.user, "updated_at", at(3)),
        (stack.org, "created_at", at(4)),
        (stack.org, "updated_at", at(5)),
        (stack.membership, "created_at", at(6)),
        (stack.membership, "updated_at", at(7)),
        (stack.dataset_a, "created_at", at(8)),
        (stack.dataset_a, "updated_at", at(9)),
        (stack.column_a, "created_at", at(10)),
        (stack.mapping, "created_at", at(11)),
        (stack.mapping, "updated_at", at(12)),
        (stack.field, "created_at", at(13)),
        (stack.field, "updated_at", at(14)),
        (stack.job, "next_attempt_at", at(15, minutes=5)),
        (stack.job, "heartbeat_at", at(16)),
        (stack.job, "started_at", at(17)),
        (stack.job, "completed_at", at(18)),
        (stack.job, "failed_at", at(19)),
        (stack.job, "created_at", at(20)),
        (stack.job, "updated_at", at(21)),
        (stack.attempt, "started_at", at(22)),
        (stack.attempt, "heartbeat_at", at(23, seconds=1)),
        (stack.attempt, "finished_at", at(24, seconds=2)),
        (stack.attempt, "created_at", at(25)),
        (stack.attempt, "updated_at", at(26)),
        (stack.result, "created_at", at(27)),
        (stack.detail, "created_at", at(28)),
        (stack.exception, "resolved_at", at(29)),
        (stack.exception, "closed_at", at(30)),
        (stack.exception, "created_at", at(31)),
        (stack.exception, "updated_at", at(32)),
        (stack.comment, "created_at", at(33)),
        (stack.comment, "updated_at", at(34)),
        (stack.history, "created_at", at(35)),
        (stack.report, "created_at", at(36)),
        (stack.report, "updated_at", at(37)),
        (stack.audit, "created_at", at(38)),
        (stack.notification, "created_at", at(39)),
        (stack.notification, "sent_at", at(40)),
        (stack.revoked_token, "expires_at", at(41)),
        (stack.revoked_token, "revoked_at", at(42)),
        (stack.rate_limit, "window_start", at(43)),
        (stack.rate_limit, "created_at", at(44)),
        (stack.rate_limit, "updated_at", at(45)),
    ]
    for obj, attribute, value in pairs:
        setattr(obj, attribute, value)
    db.flush()

    db.expire_all()
    for obj, attribute, expected in pairs:
        actual = getattr(obj, attribute)
        assert actual == expected, f"{type(obj).__name__}.{attribute}"
        assert actual.microsecond == expected.microsecond


def test_session_time_zone_is_utc_and_server_defaults_are_utc(db: Session) -> None:
    tz, current_ts, utc_ts = db.execute(
        text("SELECT @@session.time_zone, CURRENT_TIMESTAMP(6), UTC_TIMESTAMP(6)")
    ).one()
    assert tz == "+00:00"
    assert abs((current_ts - utc_ts).total_seconds()) < 1
    assert isinstance(current_ts, datetime)

    before = utcnow()
    user = User(
        email="defaults-check@example.test",
        password_hash="$argon2id$dummy",
        full_name="Defaults Check",
    )
    db.add(user)
    db.flush()
    db.refresh(user)
    after = utcnow()

    assert user.system_role == "user"
    assert user.is_active is True
    assert user.token_version == 0
    assert user.last_login_at is None
    # Server-generated timestamps agree with UTC application time.
    assert before - timedelta(seconds=2) <= user.created_at <= after + timedelta(seconds=2)
    assert before - timedelta(seconds=2) <= user.updated_at <= after + timedelta(seconds=2)


def test_updated_at_is_refreshed_by_orm_on_update(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    dataset = make_dataset(db, org, user)
    old = datetime(2020, 1, 1, 0, 0, 0, 123456)
    dataset.updated_at = old
    db.flush()

    before_update = utcnow() - timedelta(seconds=1)
    dataset.name = "Renamed dataset"
    db.flush()
    after_update = utcnow() + timedelta(seconds=1)
    db.expire_all()
    reloaded = db.get(Dataset, dataset.id)
    assert reloaded is not None
    assert reloaded.name == "Renamed dataset"
    assert reloaded.updated_at > old
    # The ORM onupdate hook writes a current UTC value, not the old timestamp.
    assert before_update <= reloaded.updated_at <= after_update


def test_boolean_and_enum_like_defaults_apply_on_insert(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    mapping = ColumnMapping(
        organization_id=org.id, name="Defaults mapping", created_by_id=user.id
    )
    db.add(mapping)
    db.flush()
    db.refresh(mapping)
    assert mapping.scenario == "custom"

    field = ColumnMappingField(
        mapping_id=mapping.id,
        dataset_a_column="a",
        dataset_b_column="b",
        comparison_type="string",
        position=1,
    )
    db.add(field)
    db.flush()
    db.refresh(field)
    assert field.is_key is False
    assert field.normalize_case is False
    assert field.normalize_whitespace is True
    assert field.is_required is False

    ctx = make_job_context(db)
    result = make_result(db, ctx.job)
    exception = ExceptionRecord(
        organization_id=ctx.org.id,
        job_id=ctx.job.id,
        result_id=result.id,
        category="field_mismatch",
        title="Default status exception",
    )
    db.add(exception)
    db.flush()
    db.refresh(exception)
    assert exception.status == "open"

    notification = NotificationLog(
        organization_id=ctx.org.id,
        user_id=ctx.user.id,
        event_type="reconciliation_completed",
        recipient_email="recipient@example.test",
        subject="Done",
        template="reconciliation_completed",
    )
    db.add(notification)
    db.flush()
    db.refresh(notification)
    assert notification.channel == "email"
    assert notification.status == "queued"

    # Omitting attempt status defaults to running.
    assert ReconciliationAttempt.__table__.c.status.default is not None


def test_json_decimal_boolean_and_mediumtext_round_trip(db: Session) -> None:
    stack = make_full_stack(db)
    ctx = make_job_context(db)

    stack.dataset_a.validation_summary = {
        "warnings": [{"row": 2, "message": "Ünïcode value trimmed"}],
        "empty_cells": 3,
        "duplicate_sample_rows": [4, 5],
    }
    stack.column_a.type_counts = {"integer": 2, "string": 1}
    stack.column_a.sample_values = ["001", "42", "é"]
    stack.field.numeric_tolerance = Decimal("12.340000")
    date_field = make_mapping_field(
        db,
        stack.mapping,
        is_key=False,
        comparison_type="date",
        date_formats=["%Y-%m-%d", "%d/%m/%Y"],
        dataset_a_column="date_a",
        dataset_b_column="date_b",
    )
    snapshot = {
        "schema_version": 1,
        "mapping": {"id": stack.mapping.id, "name": "Snapshot", "scenario": "custom"},
        "key_fields": ["employee_id"],
        "fields": [
            {
                "position": 1,
                "dataset_a_column": "employee_id",
                "dataset_b_column": "emp_id",
                "is_key": True,
                "comparison_type": "string",
                "normalize_case": False,
                "normalize_whitespace": True,
                "is_required": False,
                "numeric_tolerance": None,
                "date_formats": None,
            }
        ],
        "ignored_columns": {"a": ["cost_center"], "b": []},
    }
    stack.job.config_snapshot = snapshot
    stack.job.success_rate = Decimal("98.75")
    stack.result.classification = "mismatched"
    stack.result.row_numbers_a = [1, 3]
    stack.result.row_numbers_b = [2]
    stack.audit.metadata_ = {
        "action": "reconciliation.retry_scheduled",
        "retry_count": 1,
        "nested": {"codes": ["db_operational_error"], "ok": True},
    }
    stack.notification.payload = {"job_id": stack.job.id, "items": [1, 2, None]}
    big_text = "é" * 40_000  # 80,000 bytes: exceeds TEXT(65,535 bytes) in utf8mb4.
    stack.detail.dataset_a_value = big_text
    stack.detail.dataset_b_value = "漢" * 25_000
    db.flush()

    db.expire_all()
    assert stack.dataset_a.validation_summary == {
        "warnings": [{"row": 2, "message": "Ünïcode value trimmed"}],
        "empty_cells": 3,
        "duplicate_sample_rows": [4, 5],
    }
    assert stack.column_a.type_counts == {"integer": 2, "string": 1}
    assert stack.column_a.sample_values == ["001", "42", "é"]
    assert stack.field.numeric_tolerance == Decimal("12.340000")
    assert stack.field.numeric_tolerance.as_tuple().exponent == -6
    assert date_field.date_formats == ["%Y-%m-%d", "%d/%m/%Y"]
    assert stack.job.config_snapshot == snapshot
    assert stack.job.success_rate == Decimal("98.75")
    assert stack.job.success_rate.as_tuple().exponent == -2
    assert stack.result.row_numbers_a == [1, 3]
    assert stack.result.row_numbers_b == [2]
    assert stack.audit.metadata_ == {
        "action": "reconciliation.retry_scheduled",
        "retry_count": 1,
        "nested": {"codes": ["db_operational_error"], "ok": True},
    }
    assert stack.notification.payload == {"job_id": stack.job.id, "items": [1, 2, None]}
    assert stack.detail.dataset_a_value == big_text
    assert stack.detail.dataset_b_value == "漢" * 25_000

    # The attempt table stores enum strings verbatim and booleans as 0/1.
    assert stack.attempt.status == "running"
    assert scalar(db, "SELECT COUNT(*) FROM reconciliation_attempts WHERE status = 'running'") >= 1
