"""Unique-constraint rejection tests for every unique key in the schema."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import (
    make_attempt,
    make_dataset,
    make_dataset_column,
    make_exception,
    make_job,
    make_job_context,
    make_mapping,
    make_mapping_field,
    make_membership,
    make_org,
    make_rate_limit_counter,
    make_report,
    make_result,
    make_revoked_token,
    make_user,
)
from tests.helpers import expect_integrity_error


def test_users_email_is_unique_case_insensitively(db: Session) -> None:
    user = make_user(db, email="unique.person@example.test")
    with expect_integrity_error(db):
        make_user(db, email=user.email)
    # utf8mb4_0900_ai_ci makes the unique email index case-insensitive.
    with expect_integrity_error(db):
        make_user(db, email=user.email.upper())


def test_organizations_slug_is_unique(db: Session) -> None:
    creator = make_user(db)
    org = make_org(db, creator, slug="acme-corp")
    with expect_integrity_error(db):
        make_org(db, creator, slug=org.slug)


def test_organization_member_pair_is_unique(db: Session) -> None:
    creator = make_user(db)
    org = make_org(db, creator)
    other_user = make_user(db)
    make_membership(db, org, creator, role="administrator")

    with expect_integrity_error(db):
        make_membership(db, org, creator, role="viewer")

    # Same organization with a different user is allowed.
    make_membership(db, org, other_user, role="analyst")
    # Same user in a different organization is allowed.
    second_org = make_org(db, creator)
    make_membership(db, second_org, creator, role="administrator")


def test_dataset_storage_key_is_globally_unique(db: Session) -> None:
    user = make_user(db)
    org_a = make_org(db, user)
    org_b = make_org(db, user)
    dataset = make_dataset(db, org_a, user, storage_key="uploads/org_a/shared.csv")
    with expect_integrity_error(db):
        make_dataset(db, org_b, user, storage_key=dataset.storage_key)


def test_dataset_column_name_and_position_are_unique_per_dataset(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    dataset = make_dataset(db, org, user)
    other_dataset = make_dataset(db, org, user)
    make_dataset_column(db, dataset, name="amount", position=1)

    with expect_integrity_error(db):
        make_dataset_column(db, dataset, name="amount", position=2)
    with expect_integrity_error(db):
        make_dataset_column(db, dataset, name="amount_2", position=1)

    # The same name and position in another dataset is allowed.
    make_dataset_column(db, other_dataset, name="amount", position=1)


def test_mapping_name_is_unique_per_organization(db: Session) -> None:
    user = make_user(db)
    org_a = make_org(db, user)
    org_b = make_org(db, user)
    make_mapping(db, org_a, user, name="Payroll mapping")

    with expect_integrity_error(db):
        make_mapping(db, org_a, user, name="Payroll mapping")

    # Same name in a different organization is allowed.
    make_mapping(db, org_b, user, name="Payroll mapping")


def test_mapping_fields_unique_a_column_b_column_and_position(db: Session) -> None:
    user = make_user(db)
    org = make_org(db, user)
    mapping = make_mapping(db, org, user)
    other_mapping = make_mapping(db, org, user)
    make_mapping_field(db, mapping, dataset_a_column="a_id", dataset_b_column="b_id", position=1)

    # Duplicate dataset_a_column.
    with expect_integrity_error(db):
        make_mapping_field(db, mapping, dataset_a_column="a_id", dataset_b_column="b_x", position=2)
    # Duplicate dataset_b_column.
    with expect_integrity_error(db):
        make_mapping_field(db, mapping, dataset_a_column="a_y", dataset_b_column="b_id", position=3)
    # Duplicate position.
    with expect_integrity_error(db):
        make_mapping_field(db, mapping, dataset_a_column="a_z", dataset_b_column="b_z", position=1)

    # The same column names and positions in a different mapping are allowed.
    make_mapping_field(
        db, other_mapping, dataset_a_column="a_id", dataset_b_column="b_id", position=1
    )


def test_attempt_number_is_unique_per_job(db: Session) -> None:
    ctx = make_job_context(db)
    make_attempt(db, ctx.job, attempt_number=1)

    with expect_integrity_error(db):
        make_attempt(db, ctx.job, attempt_number=1)

    # A different attempt number on the same job is allowed.
    make_attempt(db, ctx.job, attempt_number=2)
    # The same attempt number on another job is allowed.
    other_job = make_job(db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping)
    make_attempt(db, other_job, attempt_number=1)


def test_result_key_hash_is_unique_per_job(db: Session) -> None:
    ctx = make_job_context(db)
    key_hash = "a" * 64
    make_result(db, ctx.job, record_key="EMP-1", record_key_hash=key_hash)

    with expect_integrity_error(db):
        make_result(db, ctx.job, record_key="EMP-2", record_key_hash=key_hash)

    # Same hash in a different job is allowed.
    other_job = make_job(db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping)
    make_result(db, other_job, record_key="EMP-1", record_key_hash=key_hash)


def test_one_exception_per_result(db: Session) -> None:
    ctx = make_job_context(db)
    result = make_result(db, ctx.job)
    make_exception(db, ctx.job, result)

    with expect_integrity_error(db):
        make_exception(db, ctx.job, result, category="missing_in_a")


def test_report_storage_key_is_unique_but_multiple_null_failed_rows_allowed(db: Session) -> None:
    ctx = make_job_context(db)
    storage_key = "reports/org/shared-report.xlsx"
    make_report(db, ctx.org, ctx.job, ctx.user, storage_key=storage_key)

    with expect_integrity_error(db):
        make_report(db, ctx.org, ctx.job, ctx.user, storage_key=storage_key)

    # Failed reports have NULL storage keys; SQL unique indexes allow many NULLs.
    failed_one = make_report(db, ctx.org, ctx.job, ctx.user, status="failed")
    failed_two = make_report(db, ctx.org, ctx.job, ctx.user, status="failed")
    assert failed_one.storage_key is None
    assert failed_two.storage_key is None
    assert failed_one.id != failed_two.id


def test_rate_limit_counter_window_key_is_unique(db: Session) -> None:
    window = datetime(2026, 12, 24, 10, 0, 0, 123456)
    key_hash = "b" * 64
    make_rate_limit_counter(db, key_hash=key_hash, bucket="login_ip", window_start=window)

    with expect_integrity_error(db):
        make_rate_limit_counter(db, key_hash=key_hash, bucket="login_ip", window_start=window)

    # Different bucket or window for the same key hash is allowed.
    make_rate_limit_counter(db, key_hash=key_hash, bucket="login_email", window_start=window)
    make_rate_limit_counter(
        db, key_hash=key_hash, bucket="login_ip", window_start=window.replace(minute=1)
    )


def test_revoked_token_jti_is_primary_key_unique(db: Session) -> None:
    user = make_user(db)
    token = make_revoked_token(db, user)
    with expect_integrity_error(db):
        db.execute(
            text(
                "INSERT INTO revoked_tokens (jti, user_id, expires_at) "
                "VALUES (:jti, :user_id, :expires_at)"
            ),
            {"jti": token.jti, "user_id": user.id, "expires_at": token.expires_at},
        )

    # ascii_bin treats upper- and lower-case JWT IDs as distinct.
    make_revoked_token(db, user, jti=token.jti.upper())
    assert token.jti == str(uuid.UUID(token.jti))


def test_ascii_hash_columns_compare_case_sensitively(db: Session) -> None:
    ctx = make_job_context(db)
    lower_hash = "c" * 64
    upper_hash = lower_hash.upper()
    make_result(db, ctx.job, record_key="key-1", record_key_hash=lower_hash)
    # Under utf8mb4_0900_ai_ci these would collide; ascii_bin keeps them distinct.
    result = make_result(db, ctx.job, record_key="key-2", record_key_hash=upper_hash)
    assert result.record_key_hash == upper_hash

    with expect_integrity_error(db):
        make_result(db, ctx.job, record_key="key-3", record_key_hash=lower_hash)
