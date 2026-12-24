"""Shared MySQL column types and table options."""

from __future__ import annotations

from sqlalchemy.dialects import mysql

# Every table is InnoDB with utf8mb4 and the MySQL 8 default collation.
MYSQL_TABLE_OPTIONS: dict[str, str] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def datetime6() -> mysql.DATETIME:
    """UTC timestamp with microsecond precision."""

    return mysql.DATETIME(fsp=6)


def ascii_char(length: int) -> mysql.CHAR:
    """Fixed-width, case-sensitive ASCII token/hash column."""

    return mysql.CHAR(length, charset="ascii", collation="ascii_bin")
