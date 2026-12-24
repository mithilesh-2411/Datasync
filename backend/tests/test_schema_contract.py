"""Static schema-contract assertions: tables, types, defaults, keys, checks."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import configure_mappers

from app.db.base import Base
from tests import schema_contract as contract
from tests.helpers import APP_TABLE_NAMES, fetch_all


def _rows(engine: Engine, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    return fetch_all(engine, sql, params)


def test_mysql_version_is_supported(engine: Engine, mysql_version: str) -> None:
    # Target is MySQL 8.4 LTS (8.0+ compatible); the local CI server is 8.4.x.
    assert mysql_version.startswith("8.4.") or mysql_version.startswith("8.0.")


def test_all_expected_tables_are_innodb_utf8mb4(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, ENGINE, TABLE_COLLATION FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE' "
        "AND TABLE_NAME <> 'alembic_version' ORDER BY TABLE_NAME",
    )
    assert [row[0] for row in rows] == sorted(APP_TABLE_NAMES)
    assert len(rows) == 19
    for table_name, storage_engine, collation in rows:
        assert storage_engine == "InnoDB", table_name
        assert collation == "utf8mb4_0900_ai_ci", table_name


@pytest.mark.parametrize("table", sorted(contract.EXPECTED_COLUMNS))
def test_columns_types_and_nullability_match_contract(engine: Engine, table: str) -> None:
    rows = _rows(
        engine,
        "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table",
        {"table": table},
    )
    actual = {name: (column_type, nullable) for name, column_type, nullable in rows}
    assert actual == contract.EXPECTED_COLUMNS[table]


@pytest.mark.parametrize("table", sorted(contract.EXPECTED_COLUMNS))
def test_column_defaults_match_contract(engine: Engine, table: str) -> None:
    rows = _rows(
        engine,
        "SELECT COLUMN_NAME, COLUMN_DEFAULT FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table "
        "AND COLUMN_DEFAULT IS NOT NULL",
        {"table": table},
    )
    actual = {name: default for name, default in rows}
    assert actual == contract.EXPECTED_DEFAULTS.get(table, {})


def test_all_datetime_columns_are_datetime6(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, DATETIME_PRECISION "
        "FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND DATA_TYPE = 'datetime'",
    )
    expected_datetimes = {
        (table, column)
        for table, columns in contract.EXPECTED_COLUMNS.items()
        for column, (column_type, _) in columns.items()
        if column_type == "datetime(6)"
    }
    actual = {(table, column) for table, column, _, _ in rows}
    assert actual == expected_datetimes
    for table_name, column_name, column_type, precision in rows:
        assert column_type == "datetime(6)", f"{table_name}.{column_name}"
        assert int(precision) == 6, f"{table_name}.{column_name}"


def test_character_columns_use_expected_charset_and_collation(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, COLUMN_NAME, CHARACTER_SET_NAME, COLLATION_NAME "
        "FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND CHARACTER_SET_NAME IS NOT NULL "
        "AND TABLE_NAME <> 'alembic_version'",
    )
    actual = {(table, column): (charset, collation) for table, column, charset, collation in rows}
    expected: dict[tuple[str, str], tuple[str, str]] = {}
    for table, columns in contract.EXPECTED_COLUMNS.items():
        for column, (column_type, _) in columns.items():
            if column_type.startswith(("varchar(", "char(", "text", "mediumtext")):
                if column in contract.ASCII_COLUMNS.get(table, set()):
                    expected[(table, column)] = ("ascii", "ascii_bin")
                else:
                    expected[(table, column)] = ("utf8mb4", "utf8mb4_0900_ai_ci")
    assert actual == expected


def test_check_constraint_names_match_contract(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS "
        "WHERE TABLE_SCHEMA = DATABASE() AND CONSTRAINT_TYPE = 'CHECK'",
    )
    actual: dict[str, set[str]] = defaultdict(set)
    for table_name, constraint_name in rows:
        actual[table_name].add(constraint_name)

    expected = {table: set(names) for table, names in contract.EXPECTED_CHECKS.items()}
    assert dict(actual) == {table: names for table, names in expected.items() if names}
    assert len(rows) == 49


def test_foreign_keys_match_contract(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT kcu.TABLE_NAME, kcu.COLUMN_NAME, kcu.CONSTRAINT_NAME, "
        "kcu.REFERENCED_TABLE_NAME, kcu.REFERENCED_COLUMN_NAME, rc.DELETE_RULE "
        "FROM information_schema.KEY_COLUMN_USAGE kcu "
        "JOIN information_schema.REFERENTIAL_CONSTRAINTS rc "
        "  ON rc.CONSTRAINT_SCHEMA = kcu.CONSTRAINT_SCHEMA "
        " AND rc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME "
        " AND rc.TABLE_NAME = kcu.TABLE_NAME "
        "WHERE kcu.TABLE_SCHEMA = DATABASE() AND kcu.REFERENCED_TABLE_NAME IS NOT NULL",
    )
    actual = {
        (table, column): (name, ref_table, ref_column, delete_rule)
        for table, column, name, ref_table, ref_column, delete_rule in rows
    }
    assert actual == contract.EXPECTED_FKS
    assert len(rows) == 38


def test_unique_indexes_match_contract(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND NON_UNIQUE = 0 AND INDEX_NAME <> 'PRIMARY' "
        "ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX",
    )
    actual: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for table_name, index_name, column_name in rows:
        actual[table_name][index_name].append(column_name)

    expected = contract.EXPECTED_UNIQUE_INDEXES
    assert set(actual) == {table for table, indexes in expected.items() if indexes}
    for table, indexes in expected.items():
        assert dict(actual.get(table, {})) == indexes, table


def test_documented_indexes_exist_and_support_every_foreign_key(engine: Engine) -> None:
    rows = _rows(
        engine,
        "SELECT TABLE_NAME, INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() "
        "ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX",
    )
    all_indexes: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for table_name, index_name, column_name in rows:
        all_indexes[table_name][index_name].append(column_name)

    for table, indexes in contract.EXPECTED_INDEXES.items():
        for index_name, columns in indexes.items():
            assert all_indexes[table].get(index_name) == columns, f"{table}.{index_name}"

    # MySQL may add an index named after a foreign key when the FK column is not
    # the leading column of an existing index. Those implicit indexes are the
    # only permitted extras beyond the documented list (plus PRIMARY and the
    # documented unique indexes).
    for table, indexes in all_indexes.items():
        for index_name in indexes:
            if index_name == "PRIMARY":
                continue
            documented = (
                index_name in contract.EXPECTED_INDEXES.get(table, {})
                or index_name in contract.EXPECTED_UNIQUE_INDEXES.get(table, {})
            )
            assert documented or index_name.startswith("fk_"), f"unexpected index {table}.{index_name}"

    # Every FK column must be the leading column of some index (MySQL
    # requirement). Unique indexes and the primary key can satisfy this too.
    for table, column in contract.EXPECTED_FKS:
        assert any(
            columns[0] == column for columns in all_indexes.get(table, {}).values()
        ), f"missing supporting index for {table}.{column}"


def test_orm_metadata_registers_exactly_the_19_tables() -> None:
    configure_mappers()
    assert set(Base.metadata.tables) == set(APP_TABLE_NAMES)
    assert len(Base.metadata.tables) == 19
    for table_name, expected_columns in contract.EXPECTED_COLUMNS.items():
        table = Base.metadata.tables[table_name]
        assert set(table.columns.keys()) == set(expected_columns), table_name
        for column_name, (_, nullable) in expected_columns.items():
            assert table.columns[column_name].nullable is (nullable == "YES"), (
                f"{table_name}.{column_name}"
            )
