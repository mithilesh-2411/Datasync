"""CHECK-constraint tests: every documented constraint accepts valid boundaries
and rejects the invalid states it is meant to prevent."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.db.base import utcnow
from tests.factories import (
    make_dataset,
    make_dataset_column,
    make_detail,
    make_exception,
    make_history,
    make_job,
    make_job_context,
    make_mapping,
    make_mapping_field,
    make_membership,
    make_notification,
    make_org,
    make_rate_limit_counter,
    make_report,
    make_result,
    make_user,
)
from tests.helpers import expect_integrity_error


def test_users_check_constraints(db: Session) -> None:
    make_user(db, system_role="super_admin", token_version=0)
    make_user(db, system_role="user", token_version=7)

    with expect_integrity_error(db):
        make_user(db, system_role="owner")
    with expect_integrity_error(db):
        make_user(db, system_role="")
    with expect_integrity_error(db):
        make_user(db, token_version=-1)


def test_organization_member_role_check(db: Session) -> None:
    creator = make_user(db)
    org = make_org(db, creator)
    for role in ("administrator", "analyst", "viewer"):
        member_user = make_user(db)
        membership = make_membership(db, org, member_user, role=role)
        assert membership.role == role

    other = make_user(db)
    with expect_integrity_error(db):
        make_membership(db, org, other, role="super_admin")
    with expect_integrity_error(db):
        make_membership(db, org, other, role="owner")


def test_dataset_check_constraints(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    # Lower bounds are inclusive/exclusive exactly as documented.
    make_dataset(
        db,
        org,
        user,
        file_format="xlsx",
        file_size_bytes=1,
        row_count=0,
        column_count=1,
        exact_duplicate_group_count=0,
        exact_duplicate_row_count=0,
    )

    with expect_integrity_error(db):
        make_dataset(db, org, user, file_format="parquet")
    with expect_integrity_error(db):
        make_dataset(db, org, user, file_size_bytes=0)
    with expect_integrity_error(db):
        make_dataset(db, org, user, file_size_bytes=-1)
    with expect_integrity_error(db):
        make_dataset(db, org, user, row_count=-1)
    with expect_integrity_error(db):
        make_dataset(db, org, user, column_count=0)
    with expect_integrity_error(db):
        make_dataset(db, org, user, exact_duplicate_group_count=-1)
    with expect_integrity_error(db):
        make_dataset(db, org, user, exact_duplicate_row_count=-1)


def test_dataset_column_check_constraints(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    dataset = make_dataset(db, org, user)

    for inferred_type in ("integer", "decimal", "boolean", "date", "string", "empty"):
        column = make_dataset_column(db, dataset, inferred_type=inferred_type)
        assert column.inferred_type == inferred_type
    make_dataset_column(db, dataset, empty_count=0, distinct_count=0)

    with expect_integrity_error(db):
        make_dataset_column(db, dataset, position=0)
    with expect_integrity_error(db):
        make_dataset_column(db, dataset, position=-2)
    with expect_integrity_error(db):
        make_dataset_column(db, dataset, inferred_type="float")
    with expect_integrity_error(db):
        make_dataset_column(db, dataset, empty_count=-1)
    with expect_integrity_error(db):
        make_dataset_column(db, dataset, distinct_count=-1)


def test_column_mapping_check_constraints(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    for scenario in ("employee", "financial", "inventory", "customer", "custom"):
        mapping = make_mapping(db, org, user, scenario=scenario)
        assert mapping.scenario == scenario

    with expect_integrity_error(db):
        make_mapping(db, org, user, scenario="payroll")
    with expect_integrity_error(db):
        make_mapping(db, org, user, scenario="")


def test_mapping_field_check_constraints(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    mapping = make_mapping(db, org, user)

    # Valid representative rows for every comparison type.
    make_mapping_field(
        db, mapping, is_key=True, comparison_type="string", dataset_a_column="k_a", dataset_b_column="k_b"
    )
    make_mapping_field(
        db,
        mapping,
        is_key=False,
        comparison_type="number",
        numeric_tolerance=Decimal("0"),
        dataset_a_column="n_a",
        dataset_b_column="n_b",
    )
    make_mapping_field(
        db,
        mapping,
        is_key=False,
        comparison_type="number",
        numeric_tolerance=Decimal("0.010000"),
        dataset_a_column="n2_a",
        dataset_b_column="n2_b",
    )
    make_mapping_field(
        db,
        mapping,
        is_key=False,
        comparison_type="date",
        date_formats=["%Y-%m-%d", "%d/%m/%Y"],
        dataset_a_column="d_a",
        dataset_b_column="d_b",
    )
    make_mapping_field(
        db,
        mapping,
        is_key=False,
        comparison_type="boolean",
        dataset_a_column="b_a",
        dataset_b_column="b_b",
    )

    # Invalid comparison type and position.
    with expect_integrity_error(db):
        make_mapping_field(db, mapping, is_key=False, comparison_type="integer")
    with expect_integrity_error(db):
        make_mapping_field(db, mapping, is_key=False, comparison_type="string", position=0)

    # ck_mapping_fields_tolerance: tolerance only on number, never negative.
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="string",
            numeric_tolerance=Decimal("0.01"),
        )
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="number",
            numeric_tolerance=Decimal("-0.000001"),
        )
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="date",
            numeric_tolerance=Decimal("0.01"),
        )

    # ck_mapping_fields_dates: date_formats only on date.
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="string",
            date_formats=["%Y-%m-%d"],
        )
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="number",
            date_formats=["%Y-%m-%d"],
        )
    with expect_integrity_error(db):
        make_mapping_field(
            db,
            mapping,
            is_key=False,
            comparison_type="boolean",
            date_formats=["%Y-%m-%d"],
        )

    # ck_mapping_fields_key_string: keys must be string fields.
    for comparison_type in ("number", "date", "boolean"):
        with expect_integrity_error(db):
            make_mapping_field(
                db, mapping, is_key=True, comparison_type=comparison_type
            )


def test_reconciliation_job_enum_and_distinct_dataset_checks(db: Session) -> None:
    ctx = make_job_context(db)

    for scenario in ("employee", "financial", "inventory", "customer", "custom"):
        job = make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, scenario=scenario
        )
        assert job.scenario == scenario
    for status in ("queued", "running", "completed", "failed"):
        job = make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, status=status
        )
        assert job.status == status

    with expect_integrity_error(db):
        make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, scenario="payroll"
        )
    with expect_integrity_error(db):
        make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, status="paused"
        )
    # ck_jobs_distinct_datasets: A and B must be different datasets.
    with expect_integrity_error(db):
        make_job(db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_a, ctx.mapping)


def test_reconciliation_job_retry_columns_accept_initial_and_retry_states(db: Session) -> None:
    ctx = make_job_context(db)

    def job(**overrides):
        return make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, **overrides
        )

    # Initial queued state: 0 attempts, 0 retries, due immediately.
    job(status="queued", attempt_count=0, retry_count=0)
    # Running the initial attempt: 1 attempt, 0 retries.
    job(status="running", attempt_count=1, retry_count=0)
    # Queued for retry n: attempt_count == retry_count for n = 1..3.
    for retry in (1, 2, 3):
        job(status="queued", attempt_count=retry, retry_count=retry)
    # Running attempt n+1 after n retries: attempt_count == retry_count + 1.
    for retry in (0, 1, 2, 3):
        job(status="running", attempt_count=retry + 1, retry_count=retry)
    # Terminal outcomes at the fourth and final attempt.
    job(
        status="completed",
        attempt_count=4,
        retry_count=3,
        completed_at=utcnow(),
        success_rate=Decimal("100.00"),
    )
    job(
        status="failed",
        attempt_count=4,
        retry_count=3,
        failed_at=utcnow(),
        error_message="Transient failure persisted after three automatic retries.",
    )
    # Immediate terminal failure on the initial attempt stays within the ceiling.
    job(
        status="failed",
        attempt_count=1,
        retry_count=0,
        failed_at=utcnow(),
        error_message="Permanent configuration failure.",
    )


def test_reconciliation_job_retry_ranges_and_accounting_reject_invalid_states(db: Session) -> None:
    ctx = make_job_context(db)

    def job(**overrides):
        make_job(db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, **overrides)

    # retry_count ceiling is 3.
    with expect_integrity_error(db):
        job(status="queued", attempt_count=4, retry_count=4)
    with expect_integrity_error(db):
        job(status="queued", attempt_count=3, retry_count=4)
    with expect_integrity_error(db):
        job(status="running", attempt_count=0, retry_count=-1)
    # attempt_count range is 0..4.
    with expect_integrity_error(db):
        job(status="running", attempt_count=5, retry_count=3)
    with expect_integrity_error(db):
        job(status="running", attempt_count=-1, retry_count=0)
    # ck_jobs_retry_accounting: attempt_count is retry_count or retry_count + 1.
    with expect_integrity_error(db):
        job(status="running", attempt_count=2, retry_count=0)
    with expect_integrity_error(db):
        job(status="running", attempt_count=3, retry_count=1)
    with expect_integrity_error(db):
        job(status="queued", attempt_count=0, retry_count=1)
    with expect_integrity_error(db):
        job(status="queued", attempt_count=1, retry_count=2)
    with expect_integrity_error(db):
        job(status="running", attempt_count=4, retry_count=1)


def test_reconciliation_job_next_attempt_at_must_match_queued_status(db: Session) -> None:
    ctx = make_job_context(db)

    def job(**overrides):
        make_job(db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, **overrides)

    # Queued without a due time is rejected.
    with expect_integrity_error(db):
        job(status="queued", attempt_count=0, retry_count=0, next_attempt_at=None)
    # A queued retry without a due time is rejected too.
    with expect_integrity_error(db):
        job(status="queued", attempt_count=1, retry_count=1, next_attempt_at=None)
    # Every non-queued status must clear next_attempt_at.
    for status in ("running", "completed", "failed"):
        with expect_integrity_error(db):
            job(status=status, next_attempt_at=utcnow())


def test_reconciliation_job_count_and_success_rate_checks(db: Session) -> None:
    ctx = make_job_context(db)

    def job(**overrides):
        return make_job(
            db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping, **overrides
        )

    count_fields = (
        "matched_count",
        "mismatched_count",
        "missing_in_a_count",
        "missing_in_b_count",
        "duplicate_count",
        "invalid_count",
        "unprocessed_count",
        "rows_a",
        "rows_b",
        "result_count",
    )
    for field in count_fields:
        with expect_integrity_error(db):
            job(**{field: -1})

    # Non-negative counts and nullable metrics are accepted.
    job(
        rows_a=0,
        rows_b=3,
        result_count=0,
        matched_count=0,
        mismatched_count=0,
        missing_in_a_count=0,
        missing_in_b_count=0,
        duplicate_count=0,
        invalid_count=0,
        unprocessed_count=0,
    )

    # ck_jobs_success_rate: null or 0.00..100.00.
    job(success_rate=Decimal("0.00"))
    job(success_rate=Decimal("100.00"))
    job(success_rate=Decimal("88.50"))
    job(success_rate=None)
    for value in (Decimal("-0.01"), Decimal("100.01"), Decimal("250.00")):
        with expect_integrity_error(db):
            job(success_rate=value)


def test_result_and_detail_check_constraints(db: Session) -> None:
    ctx = make_job_context(db)

    for classification in (
        "matched",
        "mismatched",
        "missing_in_a",
        "missing_in_b",
        "duplicate",
        "invalid",
        "unprocessed",
    ):
        result = make_result(db, ctx.job, classification=classification)
        assert result.classification == classification

    with expect_integrity_error(db):
        make_result(db, ctx.job, classification="unknown")
    with expect_integrity_error(db):
        make_result(db, ctx.job, difference_count=-1)
    # Non-negative difference counts are accepted.
    make_result(db, ctx.job, difference_count=0)
    make_result(db, ctx.job, difference_count=3)

    result = make_result(db, ctx.job, classification="mismatched", difference_count=2)
    for detail_type in (
        "value_mismatch",
        "invalid_value",
        "duplicate_key",
        "record_error",
        "unprocessed",
    ):
        detail = make_detail(db, result, detail_type=detail_type)
        assert detail.detail_type == detail_type

    with expect_integrity_error(db):
        make_detail(db, result, detail_type="other")


def test_exception_and_history_check_constraints(db: Session) -> None:
    ctx = make_job_context(db)

    for category in (
        "field_mismatch",
        "missing_in_a",
        "missing_in_b",
        "duplicate_key",
        "invalid_data",
        "unprocessed",
    ):
        result = make_result(db, ctx.job)
        exception = make_exception(db, ctx.job, result, category=category)
        assert exception.category == category

    for status in ("open", "in_progress", "resolved", "reopened", "closed"):
        result = make_result(db, ctx.job)
        exception = make_exception(db, ctx.job, result, status=status)
        assert exception.status == status

    bad_result = make_result(db, ctx.job)
    with expect_integrity_error(db):
        make_exception(db, ctx.job, bad_result, category="other")
    with expect_integrity_error(db):
        make_exception(db, ctx.job, bad_result, status="pending")

    result = make_result(db, ctx.job)
    exception = make_exception(db, ctx.job, result)
    for action in ("created", "assigned", "unassigned", "status_changed", "commented"):
        history = make_history(db, exception, actor=ctx.user, action=action)
        assert history.action == action
    # System-created history rows may have no actor.
    make_history(db, exception, actor=None, action="created")
    with expect_integrity_error(db):
        make_history(db, exception, actor=ctx.user, action="deleted")


def test_report_check_constraints(db: Session) -> None:
    ctx = make_job_context(db)

    for fmt in ("xlsx", "csv", "pdf"):
        report = make_report(db, ctx.org, ctx.job, ctx.user, format=fmt)
        assert report.status == "ready"
    # PDF detail cap is allowed for ready reports.
    make_report(db, ctx.org, ctx.job, ctx.user, format="pdf", row_limit_applied=500)
    # A clean failed report is valid.
    make_report(db, ctx.org, ctx.job, ctx.user, status="failed")

    # Enum checks.
    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, format="docx")
    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, status="pending")

    # ck_reports_ready_consistency.
    for overrides in (
        {"status": "ready", "storage_key": None},
        {"status": "ready", "file_size_bytes": None},
        {"status": "ready", "file_sha256": None},
        {"status": "ready", "error_message": "should not be set"},
        {"status": "failed", "storage_key": "reports/org/should-be-null.csv"},
        {"status": "failed", "error_message": None},
        {"status": "failed", "row_limit_applied": 10},
        {"status": "failed", "file_size_bytes": 0},
        {"status": "failed", "file_sha256": "d" * 64},
    ):
        with expect_integrity_error(db):
            make_report(db, ctx.org, ctx.job, ctx.user, **overrides)

    # ck_reports_file_size.
    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, file_size_bytes=-1)

    # ck_reports_row_limit.
    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, row_limit_applied=0)
    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, row_limit_applied=-5)


def test_notification_and_rate_limit_check_constraints(db: Session) -> None:
    ctx = make_job_context(db)

    make_notification(db, org=ctx.org, user=ctx.user, channel="email", status="queued")
    for status in ("queued", "sent", "failed", "skipped"):
        notification = make_notification(
            db, org=ctx.org, user=ctx.user, channel="email", status=status
        )
        assert notification.status == status

    with expect_integrity_error(db):
        make_notification(db, org=ctx.org, user=ctx.user, channel="sms")
    with expect_integrity_error(db):
        make_notification(db, org=ctx.org, user=ctx.user, status="pending")

    make_rate_limit_counter(db, attempt_count=0)
    make_rate_limit_counter(db, attempt_count=12)
    with expect_integrity_error(db):
        make_rate_limit_counter(db, attempt_count=-1)
