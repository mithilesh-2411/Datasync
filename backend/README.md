# DataSync Enterprise — Backend (Phase 3)

This directory contains the Phase 2 database foundation (SQLAlchemy 2 models for
all 19 application tables, Alembic initial migration, schema tests) and the
Phase 3 backend foundation (full validated settings, structured JSON logging with
secret redaction, error envelope handlers, request-ID middleware, Argon2id/JWT/CSRF/HMAC
security primitives, fixed-window rate limiter, pagination helpers, FastAPI app
factory, and `/health` + `/ready` probes). No product feature endpoints or UI pages
are part of Phase 3.

## Requirements

- Python 3.12+
- MySQL 8.4 LTS (MySQL 8.0.16+ is also compatible; the test suite was verified on
  MySQL 8.4.6)
- Two schemas/accounts recommended: one application schema (`datasync`) and one
  disposable test schema (`datasync_test`). The test suite **drops every table** in
  the schema selected by `TEST_DATABASE_URL`.

## Install

From `backend/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

On Linux/macOS, activate with `source .venv/bin/activate` instead.

## Start MySQL 8.4

Use an existing MySQL 8.4 server, or initialize and run a local instance. For a
portable Windows ZIP install, for example:

```powershell
# One-time data directory initialization (creates a passwordless root account
# for local development only; use proper credentials for shared environments).
& "C:\mysql84\bin\mysqld.exe" --initialize-insecure --datadir="C:\mysql84\data"

# Start the server on a local non-default port.
& "C:\mysql84\bin\mysqld.exe" --datadir="C:\mysql84\data" --port=3307 --bind-address=127.0.0.1 --console
```

Leave that process running, then in another terminal create the databases and
application user (use a strong local password of your own):

```sql
CREATE DATABASE datasync CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE datasync_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'datasync'@'127.0.0.1' IDENTIFIED BY 'change-this-local-password';
GRANT ALL PRIVILEGES ON datasync.* TO 'datasync'@'127.0.0.1';
GRANT ALL PRIVILEGES ON datasync_test.* TO 'datasync'@'127.0.0.1';
FLUSH PRIVILEGES;
```

All tables use InnoDB, `utf8mb4`, and collation `utf8mb4_0900_ai_ci`. Alembic and
the SQLAlchemy engine force each connection's session time zone to `+00:00` so
`DATETIME(6)` values and `CURRENT_TIMESTAMP(6)` defaults are UTC.

## Environment variables

Set these in the shell or in an untracked `backend/.env` file:

| Variable | Required | Purpose |
|---|---|---|
| `DATABASE_URL` | Yes | SQLAlchemy URL for the application schema, e.g. `mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync?charset=utf8mb4` |
| `SECRET_KEY` | Yes | Signing secret (min 32 bytes) for JWT, CSRF HMAC, and rate-limit key HMAC. Placeholder/weak values are refused when `APP_ENV=production`. |
| `TEST_DATABASE_URL` | For schema tests | SQLAlchemy URL for the disposable test schema, e.g. `mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync_test?charset=utf8mb4` |
| `APP_ENV` | No (default `development`) | `development`, `test`, or `production` |
| `SQL_ECHO` | No (default `false`) | Echo SQL statements when `true` |

See the root [`.env.example`](../.env.example) for the complete Phase 3–12 environment surface.

PowerShell example:

```powershell
$env:DATABASE_URL = 'mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync?charset=utf8mb4'
$env:TEST_DATABASE_URL = 'mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync_test?charset=utf8mb4'
```

CI or another OS can pass the same variables inline, for example:

```bash
DATABASE_URL='mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync?charset=utf8mb4' \
  python -m alembic upgrade head
```

## Migrations

From `backend/` with `DATABASE_URL` set:

```powershell
python -m alembic upgrade head       # create all 19 tables, constraints, indexes, FKs
python -m alembic check              # verify no pending model/schema differences
python -m alembic downgrade base     # drop all application tables (revision stays)
python -m alembic upgrade head       # re-create the identical schema
```

The initial revision is `0001` in `alembic/versions/0001_initial_schema.py`.
`downgrade()` drops tables in reverse dependency order because MySQL does not allow
dropping an index that backs a foreign key.

## Tests

Run Phase 3 unit tests (no MySQL server required) from `backend/`:

```powershell
python -m pytest tests/unit -v
```

Run the full suite including Phase 2 live MySQL schema tests with `TEST_DATABASE_URL` pointing at a disposable schema:

```powershell
$env:TEST_DATABASE_URL = 'mysql+pymysql://datasync:PASSWORD@127.0.0.1:3307/datasync_test?charset=utf8mb4'
python -m pytest -q
```

Test behavior:

- The session fixture drops every table in `TEST_DATABASE_URL` and runs
  `alembic upgrade head` once.
- Each test runs inside a transaction that is rolled back, with savepoints around
  expected constraint failures, so tests are independent of execution order.
- Migration tests exercise `upgrade head`, `downgrade base`, comparison of normalized
  `SHOW CREATE TABLE` DDL before/after, and an Alembic autogenerate drift check.
- Schema tests cover column types/nullability, defaults, case-sensitive ASCII
  hash/token columns, all 49 CHECK constraints, all unique constraints, all 38
  foreign keys and their delete rules, multiple `NULL` `record_key_hash` rows per
  job, escaped `LIKE` searches, UTC `DATETIME(6)` microsecond round trips, and the
  D6 retry/attempt-history constraints.

## Layout

```text
backend/
  alembic.ini
  alembic/
    env.py
    versions/0001_initial_schema.py
  app/
    core/config.py          # DATABASE_URL, TEST_DATABASE_URL, SQL_ECHO settings
    db/base.py              # declarative Base, naming convention, UTC helper
    db/session.py           # engine/session factory, UTC + utf8mb4 connections
    db/types.py             # DATETIME(6), ASCII CHAR, shared MySQL table options
    models/                 # SQLAlchemy 2 models for all 19 tables
  tests/
    conftest.py             # test engine, migration bootstrap, savepoint rollback
    factories.py            # valid-row factories for all tables
    helpers.py              # schema inspection and constraint-error helpers
    schema_contract.py      # expected tables/columns/checks/FKs/indexes from the data model
    test_migrations.py
    test_schema_contract.py
    test_unique_constraints.py
    test_check_constraints.py
    test_foreign_keys.py
    test_retry_and_attempts.py
    test_nulls_and_search.py
    test_types_and_time.py
```
