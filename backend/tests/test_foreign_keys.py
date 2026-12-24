"""Foreign-key enforcement and ON DELETE rule behavior tests."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    ExceptionHistory,
    ExceptionRecord,
    NotificationLog,
    ReconciliationJob,
    User,
)
from tests import schema_contract as contract
from tests.factories import (
    FullStack,
    make_attempt,
    make_audit,
    make_comment,
    make_dataset,
    make_dataset_column,
    make_detail,
    make_exception,
    make_full_stack,
    make_history,
    make_job,
    make_job_context,
    make_mapping,
    make_membership,
    make_notification,
    make_org,
    make_report,
    make_result,
    make_revoked_token,
    make_user,
)
from tests.helpers import delete_row, expect_integrity_error, scalar

MISSING_ID = 2_000_000_000


def _count(db: Session, table: str, where: str = "", params: dict[str, Any] | None = None) -> int:
    sql = f"SELECT COUNT(*) FROM {table}"
    if where:
        sql += f" WHERE {where}"
    return int(scalar(db, sql, params))


def _full_stack_rows(stack: FullStack) -> dict[str, tuple[str, Any]]:
    return {
        "users": ("id", stack.user.id),
        "organizations": ("id", stack.org.id),
        "organization_members": ("id", stack.membership.id),
        "datasets": ("id", stack.dataset_a.id),
        "dataset_columns": ("id", stack.column_a.id),
        "column_mappings": ("id", stack.mapping.id),
        "column_mapping_fields": ("id", stack.field.id),
        "reconciliation_jobs": ("id", stack.job.id),
        "reconciliation_attempts": ("id", stack.attempt.id),
        "reconciliation_results": ("id", stack.result.id),
        "reconciliation_details": ("id", stack.detail.id),
        "exceptions": ("id", stack.exception.id),
        "exception_comments": ("id", stack.comment.id),
        "exception_history": ("id", stack.history.id),
        "reports": ("id", stack.report.id),
        "audit_logs": ("id", stack.audit.id),
        "notification_logs": ("id", stack.notification.id),
        "revoked_tokens": ("jti", stack.revoked_token.jti),
        "rate_limit_counters": ("id", stack.rate_limit.id),
    }


def test_every_foreign_key_rejects_a_missing_parent(db: Session) -> None:
    stack = make_full_stack(db)
    rows = _full_stack_rows(stack)
    assert set(rows) == set(contract.EXPECTED_COLUMNS)
    assert len(contract.EXPECTED_FKS) == 38

    for (table, column), (constraint_name, _, _, _) in contract.EXPECTED_FKS.items():
        pk_column, pk_value = rows[table]
        with expect_integrity_error(db):
            db.execute(
                text(
                    f"UPDATE {table} SET {column} = :missing "
                    f"WHERE {pk_column} = :pk_value"
                ),
                {"missing": MISSING_ID, "pk_value": pk_value},
            )
        assert single_row_exists(db, table, pk_column, pk_value), (
            f"{table}.{column} update unexpectedly persisted ({constraint_name})"
        )


def single_row_exists(db: Session, table: str, pk_column: str, pk_value: Any) -> bool:
    return _count(db, table, f"{pk_column} = :pk", {"pk": pk_value}) == 1


def test_dataset_delete_is_blocked_by_jobs_and_cascades_columns_when_unreferenced(
    db: Session,
) -> None:
    stack = make_full_stack(db)

    # Referenced as dataset A and dataset B respectively: both RESTRICT.
    with expect_integrity_error(db):
        delete_row(db, "datasets", "id", stack.dataset_a.id)
    with expect_integrity_error(db):
        delete_row(db, "datasets", "id", stack.dataset_b.id)
    assert _count(db, "datasets", "id = :id", {"id": stack.dataset_a.id}) == 1

    # An unreferenced dataset can be removed; dataset_columns cascade.
    orphan = make_dataset(db, stack.org, stack.user)
    make_dataset_column(db, orphan)
    make_dataset_column(db, orphan)
    assert _count(db, "dataset_columns", "dataset_id = :id", {"id": orphan.id}) == 2

    delete_row(db, "datasets", "id", orphan.id)
    assert _count(db, "datasets", "id = :id", {"id": orphan.id}) == 0
    assert _count(db, "dataset_columns", "dataset_id = :id", {"id": orphan.id}) == 0


def test_mapping_delete_cascades_fields_and_nulls_job_mapping_reference(db: Session) -> None:
    stack = make_full_stack(db)
    job_id = stack.job.id
    mapping_id = stack.mapping.id
    snapshot = stack.job.config_snapshot
    assert stack.job.mapping_id == mapping_id
    assert _count(db, "column_mapping_fields", "mapping_id = :id", {"id": mapping_id}) == 2

    delete_row(db, "column_mappings", "id", mapping_id)

    assert _count(db, "column_mappings", "id = :id", {"id": mapping_id}) == 0
    assert _count(db, "column_mapping_fields", "mapping_id = :id", {"id": mapping_id}) == 0

    db.expire_all()
    job = db.get(ReconciliationJob, job_id)
    assert job is not None
    assert job.mapping_id is None
    assert job.config_snapshot == snapshot


def test_job_delete_cascades_attempts_results_and_details(db: Session) -> None:
    ctx = make_job_context(db)
    attempt = make_attempt(db, ctx.job)
    result = make_result(db, ctx.job)
    detail = make_detail(db, result)
    job_id = ctx.job.id

    delete_row(db, "reconciliation_jobs", "id", job_id)

    assert _count(db, "reconciliation_jobs", "id = :id", {"id": job_id}) == 0
    assert _count(db, "reconciliation_attempts", "id = :id", {"id": attempt.id}) == 0
    assert _count(db, "reconciliation_results", "id = :id", {"id": result.id}) == 0
    assert _count(db, "reconciliation_details", "id = :id", {"id": detail.id}) == 0
    # Parent evidence (organization, datasets, mapping) remains.
    assert _count(db, "datasets", "id = :id", {"id": ctx.dataset_a.id}) == 1
    assert _count(db, "organizations", "id = :id", {"id": ctx.org.id}) == 1


def test_job_delete_is_blocked_by_an_exception(db: Session) -> None:
    ctx = make_job_context(db)
    result = make_result(db, ctx.job)
    make_exception(db, ctx.job, result)

    with expect_integrity_error(db):
        delete_row(db, "reconciliation_jobs", "id", ctx.job.id)
    assert _count(db, "reconciliation_jobs", "id = :id", {"id": ctx.job.id}) == 1


def test_job_delete_is_blocked_by_a_report(db: Session) -> None:
    ctx = make_job_context(db)
    make_report(db, ctx.org, ctx.job, ctx.user)

    with expect_integrity_error(db):
        delete_row(db, "reconciliation_jobs", "id", ctx.job.id)
    assert _count(db, "reconciliation_jobs", "id = :id", {"id": ctx.job.id}) == 1


def test_result_delete_cascades_details_exception_and_exception_children(db: Session) -> None:
    stack = make_full_stack(db)
    result_id = stack.result.id

    delete_row(db, "reconciliation_results", "id", result_id)

    assert _count(db, "reconciliation_results", "id = :id", {"id": result_id}) == 0
    assert _count(db, "reconciliation_details", "result_id = :id", {"id": result_id}) == 0
    assert _count(db, "exceptions", "result_id = :id", {"id": result_id}) == 0
    assert _count(db, "exception_comments", "id = :id", {"id": stack.comment.id}) == 0
    assert _count(db, "exception_history", "id = :id", {"id": stack.history.id}) == 0
    # The job and unrelated evidence remain.
    assert _count(db, "reconciliation_jobs", "id = :id", {"id": stack.job.id}) == 1
    assert _count(db, "reports", "id = :id", {"id": stack.report.id}) == 1


def test_exception_delete_cascades_comments_and_history(db: Session) -> None:
    stack = make_full_stack(db)
    exception_id = stack.exception.id

    delete_row(db, "exceptions", "id", exception_id)

    assert _count(db, "exceptions", "id = :id", {"id": exception_id}) == 0
    assert _count(db, "exception_comments", "exception_id = :id", {"id": exception_id}) == 0
    assert _count(db, "exception_history", "exception_id = :id", {"id": exception_id}) == 0
    assert _count(db, "reconciliation_results", "id = :id", {"id": stack.result.id}) == 1
    assert _count(db, "reconciliation_jobs", "id = :id", {"id": stack.job.id}) == 1


def test_organization_delete_cascades_memberships_and_nulls_audit_and_notifications(
    db: Session,
) -> None:
    user = make_user(db)
    org = make_org(db, user)
    make_membership(db, org, user)
    audit = make_audit(db, org=org, actor=user)
    notification = make_notification(db, org=org, user=user)
    org_id = org.id

    delete_row(db, "organizations", "id", org_id)

    assert _count(db, "organizations", "id = :id", {"id": org_id}) == 0
    assert _count(db, "organization_members", "organization_id = :id", {"id": org_id}) == 0
    db.expire_all()
    stored_audit = db.get(AuditLog, audit.id)
    stored_notification = db.get(NotificationLog, notification.id)
    assert stored_audit is not None and stored_audit.organization_id is None
    assert stored_notification is not None and stored_notification.organization_id is None
    assert db.get(User, user.id) is not None


def test_organization_delete_is_blocked_by_datasets_mappings_jobs_attempts_and_reports(
    db: Session,
) -> None:
    # Full stack covers datasets, mappings, jobs, attempts, results, reports, etc.
    stack = make_full_stack(db)
    for other_org in [stack.org]:
        with expect_integrity_error(db):
            delete_row(db, "organizations", "id", other_org.id)
        assert _count(db, "organizations", "id = :id", {"id": other_org.id}) == 1

    # Minimal organizations isolate each class of blocking evidence.
    owner = make_user(db)
    org_dataset = make_org(db, owner)
    make_dataset(db, org_dataset, owner)
    with expect_integrity_error(db):
        delete_row(db, "organizations", "id", org_dataset.id)

    org_mapping = make_org(db, owner)
    make_mapping(db, org_mapping, owner)
    with expect_integrity_error(db):
        delete_row(db, "organizations", "id", org_mapping.id)

    org_job = make_org(db, owner)
    ds_a = make_dataset(db, org_job, owner)
    ds_b = make_dataset(db, org_job, owner)
    job = make_job(db, org_job, owner, ds_a, ds_b)
    make_attempt(db, job)
    with expect_integrity_error(db):
        delete_row(db, "organizations", "id", org_job.id)

    org_attempt = make_org(db, owner)
    ds_c = make_dataset(db, org_attempt, owner)
    ds_d = make_dataset(db, org_attempt, owner)
    attempt_job = make_job(db, org_attempt, owner, ds_c, ds_d)
    make_attempt(db, attempt_job)
    with expect_integrity_error(db):
        delete_row(db, "organizations", "id", org_attempt.id)


def test_user_delete_cascades_tokens_memberships_and_nulls_soft_references(db: Session) -> None:
    owner = make_user(db)
    org = make_org(db, owner)
    make_membership(db, org, owner)

    member = make_user(db)
    membership = make_membership(db, org, member, role="analyst")
    token = make_revoked_token(db, member)

    dataset_a = make_dataset(db, org, owner)
    dataset_b = make_dataset(db, org, owner)
    job = make_job(db, org, owner, dataset_a, dataset_b)
    result = make_result(db, job)
    exception = make_exception(db, job, result, assignee_id=member.id)
    comment = make_comment(db, exception, owner)
    history = make_history(db, exception, actor=member)
    audit = make_audit(db, org=org, actor=member)
    notification = make_notification(db, org=org, user=member)

    delete_row(db, "users", "id", member.id)

    assert _count(db, "users", "id = :id", {"id": member.id}) == 0
    assert _count(db, "organization_members", "id = :id", {"id": membership.id}) == 0
    assert _count(db, "revoked_tokens", "jti = :jti", {"jti": token.jti}) == 0

    db.expire_all()
    stored_exception = db.get(ExceptionRecord, exception.id)
    stored_history = db.get(ExceptionHistory, history.id)
    stored_audit = db.get(AuditLog, audit.id)
    stored_notification = db.get(NotificationLog, notification.id)
    assert stored_exception is not None and stored_exception.assignee_id is None
    assert stored_history is not None and stored_history.actor_id is None
    assert stored_audit is not None and stored_audit.actor_user_id is None
    assert stored_notification is not None and stored_notification.user_id is None
    # Unrelated evidence authored by the owner remains.
    assert _count(db, "exception_comments", "id = :id", {"id": comment.id}) == 1
    assert _count(db, "reconciliation_jobs", "id = :id", {"id": job.id}) == 1

    # The owner is referenced with RESTRICT rules and cannot be deleted.
    with expect_integrity_error(db):
        delete_row(db, "users", "id", owner.id)
