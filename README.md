# DataSync Enterprise

**Enterprise Data Reconciliation & Exception Management Platform**

DataSync Enterprise helps organizations compare records exported from two independent business systems (for example HR vs Payroll, Inventory vs Accounting, or CRM vs Billing), detect mismatches and anomalies deterministically, manage accountable exception investigations, monitor analytics, export reports, and maintain an append-only audit trail — without ever modifying original source files.

---

## Key Features

- **Authentication & Account Security:** Public registration (auto-creates an organization with registrant as Administrator), Argon2id password hashing, HttpOnly JWT cookie + Bearer token auth, CSRF double-submit binding, token revocation, password change invalidating all active sessions, DB-backed rate limiting, and CLI-bootstrapped global `super_admin` accounts.
- **Organizations & Membership (Multi-Tenant):** Strict `X-Organization-Id` workspace isolation, organization CRUD, member lifecycle (`administrator`, `analyst`, `viewer`), last-Administrator and active-exception safeguards, and platform-wide Super Admin user administration.
- **Dataset Management & Upload:** Streaming CSV (UTF-8 / BOM) and XLSX (first-sheet, cached values, macro-free) ingestion, SHA-256 hashing, server-generated storage keys outside the web root, column profiling, duplicate row detection, raw-value previews, and guarded deletion (`409 dataset_in_use`).
- **Column Mapping Profiles:** Reusable field pairs (1–50 fields), single & composite string business keys (leading zeros preserved), `string` / `number` / `date` / `boolean` rules, absolute numeric tolerance, custom date formats, case/whitespace normalization, optional dataset guidance with `Suggest pairs`, and immutable job snapshots.
- **Deterministic Reconciliation Engine (`app/engine/`):** Pure Python package with zero framework/IO imports. Exact normalized business-key matching (no fuzzy matching), deterministic classification (`matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, `unprocessed`), full row accounting, and `ROUND_HALF_UP` success rates.
- **Asynchronous Background Worker:** Separate `python -m app.worker` process claiming due jobs from MySQL via `SELECT ... FOR UPDATE SKIP LOCKED`, heartbeating, stale-job recovery, bounded D6 retries (max 3 retries with `60s / 120s / 240s` backoff), permanent failure isolation, attempt history in `reconciliation_attempts`, and ownership-plus-attempt-guarded atomic result finalization.
- **Exception Management:** Automatic exception creation for every non-matched result group, row-locked workflow transitions (`open → in_progress → resolved → closed ↔ reopened`), mandatory transition notes for resolve/close/reopen, eligible assignee validation, immutable comments, chronological history, and optional email notifications (disabled by default per D8, logged as `skipped`).
- **Analytics Dashboard:** All-time org summary (KPIs, job statuses, classification ledger) plus UTC-windowed daily trends, exception distribution, recent jobs, and recent activity — rendered via locally vendored Chart.js with accessible data tables and zero hardcoded statistics.
- **Report Generation & Downloads:** Synchronous exports built strictly from stored job snapshots/results/exceptions (never touching source dataset files) in **CSV** (complete flattened), **XLSX** (complete 5-sheet workbook), and **PDF** (ReportLab, capped at 500 exception detail lines with explicit truncation notice per D7). Spreadsheet formula-injection sanitization on CSV/XLSX. Concurrency-safe database-assigned `report.id` embedding.
- **Append-Only Audit Logs:** Filterable, paginated audit trail (`GET /audit-logs`) scoped to organization for Administrators and platform-wide (`scope=all`) for Super Admins, with JSON metadata inspection and zero mutation endpoints.
- **Hardened Frontend & Deployment:** Vanilla ES modules + locally vendored Bootstrap 5.3.3, Bootstrap Icons 1.11.3, Chart.js 4.4.8, Manrope, and JetBrains Mono (zero CDN URLs, zero unsafe DOM sinks, light/dark/system themes). Multi-container Docker Compose stack with Nginx reverse proxy and shared storage volume.

---

## Architecture

```text
Browser (ES Modules, Bootstrap 5, Chart.js)
   │  HTTPS / HTTP (port 8080)
   ▼
web (Nginx 1.27 Alpine — static assets, security headers, strict CSP)
   │  /api/*, /health, /ready (internal datasync_net)
   ▼
api (FastAPI + Uvicorn, non-root `datasync`)  ◄──►  datasync_files (/data)
   │                                                       ▲
   ▼                                                       │
db (MySQL 8.4 LTS, UTC, utf8mb4_0900_ai_ci)                │
   ▲                                                       │
   │  SELECT ... FOR UPDATE SKIP LOCKED                    │
worker (`python -m app.worker`, non-root `datasync`) ──────┘
```

- `migrate` runs `alembic upgrade head` once before `api` and `worker` start.
- Only `web` publishes a host port; `db`, `api`, and `worker` stay internal on `datasync_net`.
- Only the pinned Nginx proxy IP (`WEB_PROXY_IP`, default `172.28.0.10`) is trusted in Uvicorn's `--forwarded-allow-ips`.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| API Framework | FastAPI, Pydantic v2, Uvicorn |
| Database & ORM | MySQL 8.4 LTS, SQLAlchemy 2.0, Alembic, PyMySQL |
| Auth & Security | Argon2id (`argon2-cffi`), PyJWT, CSRF HMAC, DB rate limiter |
| Data & Reporting | Pandas, openpyxl, ReportLab (`5.2.0`) |
| Frontend | HTML5, CSS3, ES Modules, Bootstrap 5.3.3, Chart.js 4.4.8 (all vendored) |
| Testing | Pytest, pytest-cov, HTTPX TestClient |
| Deployment | Docker, Docker Compose v2, Nginx 1.27 Alpine |

---

## Database Summary

- **19 application tables** + `alembic_version` (initial migration `0001_initial_schema.py`):
  - Identity & Auth: `users`, `organizations`, `organization_members`, `revoked_tokens`, `rate_limit_counters`
  - Datasets & Mappings: `datasets`, `dataset_columns`, `column_mappings`, `column_mapping_fields`
  - Reconciliation: `reconciliation_jobs`, `reconciliation_attempts`, `reconciliation_results`, `reconciliation_details`
  - Exceptions: `exceptions`, `exception_comments`, `exception_history`
  - Reporting, Notifications & Audit: `reports`, `notification_logs`, `audit_logs`
- Engine: InnoDB, `utf8mb4` / `utf8mb4_0900_ai_ci`, UTC `DATETIME(6)`.
- Full specification: [docs/phase-01/03-data-model.md](docs/phase-01/03-data-model.md).

---

## Quick Start (Docker Compose)

See [docs/deployment.md](docs/deployment.md) for full deployment, backup/restore, and troubleshooting instructions.

```bash
cp .env.example .env
# Generate a strong secret and set SECRET_KEY, MYSQL_PASSWORD, MYSQL_ROOT_PASSWORD in .env:
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

docker compose build
docker compose up -d
docker compose ps
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8080/ready

# Bootstrap initial global Super Admin
docker compose exec api python -m app.cli bootstrap-super-admin \
  --email admin@example.com \
  --full-name "Platform Administrator"
```

> For local plain-HTTP evaluation on `http://localhost:8080`, set `COOKIE_SECURE=false` in `.env`. Keep `COOKIE_SECURE=true` and `DOCS_ENABLED=false` behind HTTPS in production.

---

## Local Development & Testing

```bash
cd backend
python -m venv .venv
# Activate .venv, then:
python -m pip install -r requirements-dev.txt

# Run unit & integration test suite (no external DB required)
python -m pytest tests/unit -v --cov=app --cov-report=term-missing

# Run full suite including live MySQL 8.4 schema tests (disposable DB only!)
export TEST_DATABASE_URL="mysql+pymysql://datasync:<pw>@127.0.0.1:3306/datasync_test?charset=utf8mb4"
python -m pytest -q
```

Frontend static syntax check:

```bash
node --check frontend/assets/js/*.js
```

---

## Documentation Index

- [docs/deployment.md](docs/deployment.md) — Docker deployment, backup/restore, troubleshooting, security checklist
- [docs/phase-12-qa-summary.md](docs/phase-12-qa-summary.md) — Final QA, security audit, verification status, and known limitations
- [docs/decisions.md](docs/decisions.md) — Architectural amendments (`AMD-001`)
- [docs/phase-01/README.md](docs/phase-01/README.md) — Complete Phase 1 architectural specification suite
  - `01-requirements.md`, `02-system-architecture.md`, `03-data-model.md`, `04-reconciliation-spec.md`, `05-api-blueprint.md`, `05-ui-blueprint.md`, `06-delivery-and-test-plan.md`

---

## Repository Structure

```text
datasync2/
├── backend/
│   ├── alembic/                  # Alembic migrations (0001_initial_schema.py)
│   ├── app/
│   │   ├── api/v1/endpoints/     # auth, organizations, users, datasets, mappings, reconciliation, exceptions, dashboard, reports, audit
│   │   ├── core/                 # config, auth, security, logging, errors, middleware, rate_limit, pagination
│   │   ├── db/                   # SQLAlchemy base, session, MySQL types
│   │   ├── engine/               # Pure deterministic reconciliation engine
│   │   ├── models/               # SQLAlchemy 2 models (19 app tables)
│   │   ├── processing/           # Storage abstraction, CSV/XLSX parser, profiler
│   │   ├── reporting/            # CSV, XLSX, PDF exporters + formula sanitization
│   │   ├── schemas/              # Strict Pydantic v2 request/response schemas
│   │   ├── services/             # Business services & transactions
│   │   └── worker/               # Queue, runner, maintenance, __main__
│   ├── tests/                    # MySQL schema tests + unit/integration suite
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements-dev.txt
├── deploy/nginx/                 # nginx.conf, default.conf, security-headers.conf
├── docs/                         # Phase 1 specs, decisions, deployment & QA docs
├── frontend/
│   ├── assets/                   # css, img, js (36 ES modules), vendored libs/fonts
│   ├── index.html, login.html, register.html
│   └── Dockerfile
├── .dockerignore
├── .env.example
└── docker-compose.yml
```
