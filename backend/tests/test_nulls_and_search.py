"""NULL uniqueness semantics and escaped LIKE search behavior."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import (
    make_exception,
    make_job,
    make_job_context,
    make_result,
)
from tests.helpers import expect_integrity_error, scalar


def test_multiple_null_record_key_hashes_are_allowed_per_job(db: Session) -> None:
    ctx = make_job_context(db)

    invalid_rows = [
        make_result(
            db, ctx.job, record_key=None, record_key_hash=None, classification="invalid"
        )
        for _ in range(3)
    ]
    assert len({row.id for row in invalid_rows}) == 3
    assert all(row.record_key is None and row.record_key_hash is None for row in invalid_rows)
    assert (
        scalar(
            db,
            "SELECT COUNT(*) FROM reconciliation_results "
            "WHERE job_id = :job_id AND record_key_hash IS NULL",
            {"job_id": ctx.job.id},
        )
        == 3
    )

    # Non-NULL hash remains unique within the job; another job may reuse it.
    key_hash = "e" * 64
    make_result(db, ctx.job, record_key="EMP-1", record_key_hash=key_hash)
    with expect_integrity_error(db):
        make_result(db, ctx.job, record_key="EMP-2", record_key_hash=key_hash)

    other_job = make_job(
        db, ctx.org, ctx.user, ctx.dataset_a, ctx.dataset_b, ctx.mapping
    )
    make_result(db, other_job, record_key="EMP-1", record_key_hash=key_hash)


def _escape_like(value: str) -> str:
    """Escape user input for ``LIKE ... ESCAPE '!'``."""

    return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def test_like_search_escapes_wildcards_and_is_case_insensitive(db: Session) -> None:
    ctx = make_job_context(db)
    make_result(db, ctx.job, record_key="EMP_100%", classification="invalid")
    make_result(db, ctx.job, record_key="emp_100%", classification="invalid")
    make_result(db, ctx.job, record_key="EMPX100Y", classification="invalid")
    make_result(db, ctx.job, record_key="A!B_100%", classification="invalid")

    def matching_record_keys(search_term: str) -> list[str]:
        pattern = f"%{_escape_like(search_term)}%"
        rows = db.execute(
            text(
                "SELECT record_key FROM reconciliation_results "
                "WHERE job_id = :job_id AND record_key LIKE :pattern ESCAPE '!' "
                "ORDER BY record_key"
            ),
            {"job_id": ctx.job.id, "pattern": pattern},
        ).scalars().all()
        return list(rows)

    # Escaped _ and % match literally; unescaped they would also match EMPX100Y.
    assert sorted(matching_record_keys("emp_100%")) == ["EMP_100%", "emp_100%"]
    # The escape character itself is escaped correctly.
    assert matching_record_keys("A!B") == ["A!B_100%"]
    # A plain substring works as a contains-search.
    assert matching_record_keys("MPX") == ["EMPX100Y"]


def test_like_search_on_exception_titles_escapes_wildcards(db: Session) -> None:
    ctx = make_job_context(db)
    result_a = make_result(db, ctx.job, record_key="title-a")
    result_b = make_result(db, ctx.job, record_key="title-b")
    result_c = make_result(db, ctx.job, record_key="title-c")
    exception_a = make_exception(
        db, ctx.job, result_a, title="Row flagged: 50% discount mismatch"
    )
    exception_b = make_exception(
        db, ctx.job, result_b, title="Row flagged: 500 discount mismatch"
    )
    exception_c = make_exception(
        db, ctx.job, result_c, title="Duplicate Key in Payroll Batch"
    )

    def matching_exception_ids(search_term: str) -> list[int]:
        pattern = f"%{_escape_like(search_term)}%"
        rows = db.execute(
            text(
                "SELECT id FROM exceptions "
                "WHERE organization_id = :org_id AND title LIKE :pattern ESCAPE '!' "
                "ORDER BY id"
            ),
            {"org_id": ctx.org.id, "pattern": pattern},
        ).scalars().all()
        return list(rows)

    # Literal percent: only the 50% row matches, not the 500 row.
    assert matching_exception_ids("50%") == [exception_a.id]
    # Case-insensitive utf8mb4_0900_ai_ci matching.
    assert matching_exception_ids("duplicate key") == [exception_c.id]
    assert matching_exception_ids("DUPLICATE KEY") == [exception_c.id]
    # Unescaped wildcard path would match more rows; escaped "500" stays exact.
    assert matching_exception_ids("500") == [exception_b.id]
