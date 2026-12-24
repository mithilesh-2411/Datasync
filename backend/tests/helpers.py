"""Database inspection and Alembic helpers for schema tests."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

APP_TABLE_NAMES: tuple[str, ...] = (
    "audit_logs",
    "column_mapping_fields",
    "column_mappings",
    "dataset_columns",
    "datasets",
    "exception_comments",
    "exception_history",
    "exceptions",
    "notification_logs",
    "organization_members",
    "organizations",
    "rate_limit_counters",
    "reconciliation_attempts",
    "reconciliation_details",
    "reconciliation_jobs",
    "reconciliation_results",
    "reports",
    "revoked_tokens",
    "users",
)


def alembic_config(url: str, ini_path: str) -> Config:
    config = Config(ini_path)
    # ConfigParser treats ``%`` specially.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def quote_identifier(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def drop_all_tables(engine: Engine) -> None:
    """Drop every base table in the schema selected by the engine URL.

    The URL must point at the disposable test schema; conftest requires
    ``TEST_DATABASE_URL`` and never uses ``DATABASE_URL`` for this step.
    """

    with engine.connect() as connection:
        connection.exec_driver_sql("SET FOREIGN_KEY_CHECKS = 0")
        try:
            names = [
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT TABLE_NAME FROM information_schema.TABLES "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
                        "ORDER BY TABLE_NAME"
                    )
                )
            ]
            for name in names:
                connection.exec_driver_sql(f"DROP TABLE IF EXISTS {quote_identifier(name)}")
        finally:
            connection.exec_driver_sql("SET FOREIGN_KEY_CHECKS = 1")
            connection.commit()


def table_names(engine: Engine) -> list[str]:
    with engine.connect() as connection:
        return [
            row[0]
            for row in connection.execute(
                text(
                    "SELECT TABLE_NAME FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
                    "ORDER BY TABLE_NAME"
                )
            )
        ]


def table_ddl(engine: Engine) -> dict[str, str]:
    """Return ``SHOW CREATE TABLE`` output for every table in the schema."""

    ddl: dict[str, str] = {}
    with engine.connect() as connection:
        for name in table_names(engine):
            row = connection.execute(
                text(f"SHOW CREATE TABLE {quote_identifier(name)}")
            ).one()
            ddl[name] = str(row[1])
    return ddl


def fetch_all(engine: Engine, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(text(sql), params or {}).all())


@contextmanager
def expect_integrity_error(db: Session) -> Iterator[None]:
    """Assert that the wrapped block is rejected by a database constraint.

    The block runs inside a savepoint so that a rejected statement (duplicate
    key, CHECK, or foreign-key violation) never poisons the outer test
    transaction. The outer transaction is rolled back by the fixture.

    PyMySQL reports duplicate-key and foreign-key violations as
    ``IntegrityError`` but reports MySQL CHECK-constraint violations (error
    3819) as ``OperationalError``. Both are database-enforced rejections, so
    accept either while ensuring the underlying cause is a constraint error.
    """

    with pytest.raises((IntegrityError, OperationalError)) as excinfo:
        with db.begin_nested():
            yield

    error = excinfo.value
    if isinstance(error, OperationalError):
        dbapi_code = error.orig.args[0] if error.orig is not None and error.orig.args else None
        assert dbapi_code in (3819, 4025), (
            f"unexpected OperationalError (not a CHECK constraint violation): {error}"
        )


def execute_row(db: Session, sql: str, params: dict[str, Any] | None = None) -> Any:
    return db.execute(text(sql), params or {})


def scalar(db: Session, sql: str, params: dict[str, Any] | None = None) -> Any:
    return db.execute(text(sql), params or {}).scalar_one()


def delete_row(db: Session, table: str, pk_column: str, pk_value: Any) -> None:
    """Issue a raw SQL DELETE to exercise database-level FK rules."""

    db.execute(
        text(f"DELETE FROM {quote_identifier(table)} WHERE {quote_identifier(pk_column)} = :pk"),
        {"pk": pk_value},
    )
