"""Shared pytest fixtures for schema and application tests.

Schema tests run against a dedicated MySQL 8.4 schema supplied through
``TEST_DATABASE_URL``. Unit tests under ``tests/unit/`` do not require a live
database and run with ``pytest tests/unit``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (register all tables)
from tests.helpers import alembic_config, drop_all_tables

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALEMBIC_INI = os.path.join(BACKEND_ROOT, "alembic.ini")
DEFAULT_TEST_SECRET = "test-secret-key-for-unit-tests-only-minimum-32-bytes"


def pytest_configure(config: pytest.Config) -> None:
    test_url = os.environ.get("TEST_DATABASE_URL")
    if test_url:
        # Keep anything that reads application settings pointed at the test schema,
        # never at a developer's DATABASE_URL.
        os.environ["DATABASE_URL"] = test_url
    os.environ.setdefault("SECRET_KEY", DEFAULT_TEST_SECRET)
    os.environ.setdefault("APP_ENV", "test")
    os.environ.setdefault("SQL_ECHO", "false")


def _create_test_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={
            "charset": "utf8mb4",
            "init_command": "SET time_zone = '+00:00'",
        },
    )


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL is required for database/schema tests. "
            "Point it at a dedicated, disposable MySQL 8.4 schema, or run `pytest tests/unit`."
        )
    return url


@pytest.fixture(scope="session")
def alembic_cfg(test_database_url: str) -> Config:
    return alembic_config(test_database_url, ALEMBIC_INI)


@pytest.fixture(scope="session")
def engine(test_database_url: str, alembic_cfg: Config) -> Iterator[Engine]:
    test_engine = _create_test_engine(test_database_url)
    drop_all_tables(test_engine)
    command.upgrade(alembic_cfg, "head")
    try:
        yield test_engine
    finally:
        test_engine.dispose()


@pytest.fixture()
def db(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture()
def mysql_version(engine: Engine) -> str:
    with engine.connect() as connection:
        return str(connection.execute(text("SELECT VERSION()")).scalar_one())
