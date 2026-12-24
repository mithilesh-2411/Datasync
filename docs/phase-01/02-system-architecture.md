# 02 — System Architecture

> **Phase 1 deliverable** · This document defines how DataSync Enterprise is structured and why. Implementation must follow it unless an architecture decision is revised here first.

---

## 1. Architecture at a glance

DataSync Enterprise is a **modular monolith with a dedicated worker process**:

- **Web UI** — static HTML/CSS/JavaScript application using Bootstrap 5 and Chart.js, served by Nginx.
- **API** — FastAPI application delivering versioned REST endpoints, authentication, authorization, validation, uploads, reports, dashboard queries, and audit queries.
- **Worker** — a separate process from the same Python codebase that claims queued reconciliation jobs from MySQL and executes the pure reconciliation engine.
- **MySQL 8** — the single source of truth for relational metadata, configuration snapshots, results, exceptions, audit logs, queue state, and report metadata.
- **Shared file volume** — immutable uploaded datasets and generated report files. The database stores metadata and storage keys only.
- **Nginx** — static file server, reverse proxy, upload size guard, and security-header layer.

There is deliberately **no Redis, Celery, or message broker**. MySQL provides durability, transactional consistency, and queue semantics through `SELECT … FOR UPDATE SKIP LOCKED`. This keeps the deployment small while remaining safe for multiple API and worker replicas.

### 1.1 Architectural principles

1. **Evidence over mutation.** Source files are immutable; reconciliation never writes back. Original values are preserved in detail rows.
2. **Deterministic core.** The reconciliation engine is a pure library with no I/O, framework, or database imports. Same inputs and configuration always produce the same output.
3. **Explicit tenancy.** Every tenant-owned row carries `organization_id`, every org-scoped request resolves an organization context, and every service query is scoped to it.
4. **Snapshot history.** Jobs capture configuration and dataset metadata at creation. Editing a mapping or dataset metadata later cannot rewrite history.
5. **Transactional consistency.** Multi-step state changes commit or roll back together, including their audit entries. Files and rows are kept consistent with temp-file-then-rename patterns.
6. **Defense in depth.** Server-side authorization, scoped queries, account lockout throttling, CSRF protection, strict validation, safe errors, CSP, and append-only audit trails.
7. **Boring, testable technology.** Standard FastAPI, SQLAlchemy 2, Pydantic 2, Pandas, openpyxl, ReportLab, and vanilla ES modules. No hidden magic and no build toolchain for the frontend.
8. **Modular by business capability.** Code is grouped by domain (`datasets`, `mapping`, `reconciliation`, `exceptions`, `reports`, `organizations`, `auth`), not by technical bucket alone.

---

## 2. System context

```mermaid
flowchart LR
    Analyst["Reconciliation Analyst"] --> DS["DataSync Enterprise"]
    Admin["Organization Administrator"] --> DS
    Viewer["Auditor / Viewer"] --> DS
    SuperAdmin["Super Admin"] --> DS
    DS -->|"reads exported CSV / XLSX files"| Sources["HR, payroll, ERP, CRM, bank exports"]
    DS -->|"dashboards, reports, audit evidence"| Stakeholders["Auditors and managers"]
    DS -.->|"optional email notifications"| SMTP["SMTP relay"]
```

| External actor or system | Interaction |
|---|---|
| Analyst | Uploads datasets, builds mappings, runs reconciliations, investigates exceptions, generates reports. |
| Administrator | Manages organization settings and members, watches outcomes, reviews audit logs, can perform all analyst work. |
| Viewer / Auditor | Reads dashboards, jobs, results, exceptions, and reports; cannot modify anything. |
| Super Admin | Operates the platform, creates or manages organizations and users, can enter any organization's context. |
| Source business systems | Not connected directly in v1. Users export CSV/XLSX files from them and upload those files. |
| SMTP relay | Optional outbound email for exception assignment and job completion/failure notifications. Disabled by default. |

---

## 3. Container architecture

```mermaid
flowchart TB
    subgraph Users["Users"]
        Browser["Browser<br/>DataSync web application"]
    end

    subgraph WebTier["Web tier"]
        Nginx["Nginx<br/>static UI, TLS termination point, reverse proxy, security headers"]
    end

    subgraph AppTier["Application tier - same backend image"]
        API["FastAPI API<br/>REST /api/v1, auth, RBAC, uploads, reports, dashboard"]
        Worker["Worker<br/>queue claim loop, reconciliation runner, cleanup"]
    end

    subgraph DataTier["Data tier"]
        MySQL[("MySQL 8.4<br/>relational data, snapshots, results, audit, queue state")]
        Files[("Shared file volume<br/>immutable uploads/ and generated reports/")]
    end

    SMTP["SMTP relay<br/>optional"]

    Browser -->|"HTTPS"| Nginx
    Nginx -->|"/api/v1/*, /health, /ready"| API
    Nginx -->|"static assets"| Browser
    API -->|"SQLAlchemy 2 / PyMySQL"| MySQL
    Worker -->|"SQLAlchemy 2 / PyMySQL"| MySQL
    API -->|"read/write files"| Files
    Worker -->|"read datasets"| Files
    API -.->|"email when enabled"| SMTP
    Worker -.->|"email when enabled"| SMTP
```

### 3.1 Container responsibilities

| Container | Responsibilities | Explicitly not responsible for |
|---|---|---|
| **Nginx** | Serve `login.html`, `register.html`, `index.html` and static assets. Proxy `/api/`, `/health`, `/ready`. Enforce `client_max_body_size`. Add security headers and compression. Cache immutable static assets. | Business logic, authorization, TLS certificate automation (external LB or mounted certs). |
| **API (FastAPI, Uvicorn)** | Request validation, authentication, CSRF, rate limiting, RBAC, organization context, CRUD for datasets/mappings/orgs/users, job creation, results and exception APIs, dashboard queries, report generation and download, audit queries. | Running reconciliation jobs, sending in-process background tasks for jobs. |
| **Worker** | Reclaim stale leases and record attempt outcomes, claim due queued jobs with row locks, classify permanent versus transient failures, schedule bounded exponential-backoff retries, execute engine, atomically persist results/exceptions/job stats and attempt outcomes, clean expired tokens and rate-limit windows, send terminal job notifications. | Serving HTTP, generating reports, mutating uploaded files. |
| **MySQL** | Durable relational store and queue table. | Holding uploaded file blobs or report documents. |
| **Shared volume** | `uploads/` immutable dataset files, `reports/` generated report files, `tmp/` staging during upload/report generation. | Being mounted into Nginx or exposed as a public directory. |

### 3.2 Why the API does not run jobs in-process

A request-scoped background task dies if the process restarts and cannot be claimed safely by another replica. A database-backed queue owned by a separate worker survives API restarts, allows multiple worker replicas, provides retry state after a crash, and keeps API latency low. Reports are synchronous because they read already-computed results and are bounded by the job limits; their generation is request/response with a clear error contract.

---

## 4. Backend module decomposition

### 4.1 Layering

```mermaid
flowchart TB
    Routers["API routers<br/>HTTP, status codes, dependencies"] --> Schemas["Pydantic schemas<br/>request and response contracts"]
    Routers --> Services["Domain services<br/>business rules, transactions, audit"]
    Services --> Models["SQLAlchemy models<br/>persistence mapping"]
    Services --> Engine["Pure reconciliation engine<br/>normalization, comparators, matcher"]
    Services --> Processing["File processing<br/>storage, parsers, profiling"]
    Services --> Reporting["Report generators<br/>XLSX, CSV, PDF"]
    Worker["Worker runner"] --> Services
    Worker --> Engine
    Models --> DB[("MySQL")]
    Processing --> FS[("Shared volume")]
    Reporting --> FS
```

Rules:

- Routers contain no SQL and no business decisions. They validate input through Pydantic, call one service function, and shape the response.
- Services own transaction boundaries, permission-sensitive invariants beyond simple role checks, audit writes, and file/database coordination.
- Models contain columns, relationships, constraints, and small pure helpers only. They never import services or schemas.
- `app/engine/` imports only the Python standard library (and type helpers); it receives plain row sequences and configuration objects. It has no SQLAlchemy, FastAPI, pandas, or filesystem imports. File parsing happens before the engine is invoked.
- `app/processing/` converts uploaded files into validated tabular data (list of row dictionaries or records) and profile metadata. It does not write to the database.
- `app/reporting/` builds report bytes from a job/report data structure. It does not query the database; the report service gathers data and passes it in.

### 4.2 Planned backend packages

| Package / module | Responsibility |
|---|---|
| `app/main.py` | Application factory, middleware, exception handlers, router registration, health endpoints. |
| `app/worker.py` | Worker process entry point: signal handling, polling loop, stale recovery, cleanup. |
| `app/cli.py` | Bootstrap Super Admin command, optional maintenance commands. |
| `app/core/config.py` | Pydantic Settings loaded from environment; validated once; cached settings accessor. |
| `app/core/logging.py` | JSON log formatter, request ID context, secret redaction helpers. |
| `app/core/security.py` | Argon2id hashing/verification, JWT encode/decode, CSRF token creation/verification, HMAC helpers. |
| `app/core/errors.py` | `AppError` hierarchy, error codes, exception handlers, standard error envelope. |
| `app/core/middleware.py` | Request ID, access logging, origin checks. |
| `app/core/dependencies.py` | `get_db`, `get_current_principal`, `get_org_context`, `require_org_roles`, rate-limit dependencies. |
| `app/core/rate_limit.py` | Database-backed fixed-window limiter. |
| `app/core/pagination.py` | Page envelope helpers and sort allowlist validation. |
| `app/db/base.py`, `app/db/session.py` | Declarative base with constraint naming conventions; engine/session factory. |
| `app/models/*.py` | `User`, `Organization`, `OrganizationMember`, `Dataset`, `DatasetColumn`, `ColumnMapping`, `ColumnMappingField`, `ReconciliationJob`, `ReconciliationAttempt`, `ReconciliationResult`, `ReconciliationDetail`, `ExceptionRecord`, `ExceptionComment`, `ExceptionHistory`, `Report`, `AuditLog`, `NotificationLog`, `RevokedToken`, `RateLimitCounter`. |
| `app/schemas/*.py` | Pydantic request/response models grouped by domain plus shared `Page`, `ErrorEnvelope`, enums. |
| `app/api/v1/router.py` | Aggregates endpoint routers under `/api/v1`. |
| `app/api/v1/endpoints/*.py` | `auth`, `organizations`, `users`, `datasets`, `mappings`, `reconciliation`, `exceptions`, `reports`, `dashboard`, `audit`. |
| `app/services/auth_service.py` | Registration, login, token issuance, logout revocation, profile, password change. |
| `app/services/organization_service.py` | Organization CRUD, slugs, membership add/change/remove, last-admin and assignee invariants. |
| `app/services/user_service.py` | Super Admin user directory and account status/role changes. |
| `app/services/dataset_service.py` | Upload orchestration, storage, profiling, preview, rename, guarded delete. |
| `app/services/mapping_service.py` | Mapping validation, CRUD, duplicate, compatibility checks. |
| `app/services/reconciliation_service.py` | Job creation with snapshots, job/result queries, worker `process_next_job`, atomic finalization. |
| `app/services/exception_service.py` | Exception list/detail, transition validation, assignment, comments, history, notification hooks. |
| `app/services/dashboard_service.py` | SQL aggregations for summary, trends, distribution, recent activity. |
| `app/services/report_service.py` | Gather report data, call generators, store files, metadata, downloads. |
| `app/services/audit_service.py` | Append-only audit writer and query filters. |
| `app/services/notification_service.py` | Template rendering, SMTP delivery, `notification_logs` persistence; post-commit dispatch. |
| `app/engine/types.py` | Pure dataclasses/enums for fields, rules, results, details, outcome. |
| `app/engine/normalization.py` | Whitespace/case normalization and text canonicalization helpers. |
| `app/engine/comparators.py` | Parsers and comparators for string, number, date, boolean values. |
| `app/engine/matcher.py` | Key grouping, precedence decisions, record grouping, detail creation. |
| `app/engine/pipeline.py` | Top-level `reconcile(rows_a, rows_b, config) -> Outcome`; stats and invariants. |
| `app/processing/storage.py` | Safe path resolution, temp file creation, atomic move, delete, checksums. |
| `app/processing/tabular.py` | CSV and XLSX readers that return raw string rows plus header and sheet metadata. |
| `app/processing/profiling.py` | Type profile, empty counts, distinct counts, sample values, duplicate row detection. |
| `app/reporting/sanitization.py` | Spreadsheet formula-injection protection. |
| `app/reporting/excel.py`, `csv_export.py`, `pdf.py`, `generator.py` | Format builders and dispatch. |
| `app/worker/queue.py`, `app/worker/runner.py` | Job claim/reclaim/finalize helpers and the worker loop. |

### 4.3 Dependency rule

```
api  →  schemas, services, core
services  →  models, engine, processing, reporting, core
models  →  db
engine  →  (standard library only)
processing  →  core config/errors only
reporting  →  (format libraries + standard library only)
```

No module in `engine`, `processing`, or `reporting` imports from `api`.

---

## 5. Key runtime flows

### 5.1 HTTP request pipeline

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as Nginx
    participant F as FastAPI
    participant D as Dependencies
    participant S as Service
    participant DB as MySQL
    B->>N: HTTPS request
    N->>F: proxy /api/v1/... with X-Forwarded-* headers
    F->>F: Request ID, origin check, access log context
    F->>D: validate session / token, CSRF for cookie unsafe calls, rate limit
    D->>DB: load user, check active, token_version, revoked jti
    F->>D: resolve X-Organization-Id and membership role
    F->>F: Pydantic request validation
    F->>S: call service
    S->>DB: transaction: authorization-sensitive reads, mutation, audit insert
    DB-->>S: commit
    S-->>F: response model input
    F-->>N: JSON or file stream with X-Request-ID
    N-->>B: response with security headers
```

Every request resolves the following context before a service is called:

| Context value | Source | Failure behavior |
|---|---|---|
| `request_id` | Incoming `X-Request-ID` if valid UUID, else generated UUID4 | Always present in response header. |
| `principal` | `Authorization: Bearer` if present, else `datasync_access_token` cookie | `401 authentication_required` or specific token error. |
| `organization_id` + `role` | `X-Organization-Id` header for org-scoped endpoints | `400 organization_required`, `403 organization_access_denied`. Super Admin resolves to role `super_admin` for any existing organization. |
| Rate-limit bucket | User ID or HMAC(IP/email) depending on endpoint | `429 rate_limited` with `Retry-After`. |

The `Authorization` header takes precedence over cookies. When the cookie is used, unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require a valid `X-CSRF-Token`. When a Bearer token is used, CSRF is not applicable.

### 5.2 Authentication and session security

**Password storage**

- Argon2id via `argon2-cffi` with library defaults (`time_cost=3`, `memory_cost=65536 KiB`, `parallelism=4`, 16-byte salt, 32-byte hash). The encoded hash string is stored in `users.password_hash`.
- A dummy hash verification runs when the email is unknown so response time does not reveal account existence.
- Password policy is enforced before hashing and never echoed back in errors or logs.

**JWT access tokens**

| Claim | Value |
|---|---|
| `sub` | User ID as string |
| `jti` | Random UUID4, unique per token |
| `tv` | `users.token_version` at issue time |
| `iat` | Issued-at UTC epoch |
| `exp` | `iat + ACCESS_TOKEN_EXPIRE_MINUTES × 60` (default 30 minutes) |
| `iss` | `JWT_ISSUER` (default `datasync-enterprise`) |
| `aud` | `JWT_AUDIENCE` (default `datasync-api`) |

Algorithm is HS256. `SECRET_KEY` must be at least 32 bytes; the settings validator refuses weak/default values in production. Every authenticated request loads the user and rejects the token if the user is inactive, `tv` differs from `users.token_version`, the current time is past `exp`, or the `jti` exists in `revoked_tokens`. Issuer and audience are verified. Role and membership are always read from the database, never trusted from token claims.

**Cookies**

| Cookie | HttpOnly | Secure | SameSite | Purpose |
|---|---|---|---|---|
| `datasync_access_token` | Yes | `COOKIE_SECURE` (true in production) | Lax | JWT access token, `Max-Age` = token lifetime. |
| `datasync_csrf` | No | Same as above | Lax | CSRF token readable by same-origin JavaScript and echoed in `X-CSRF-Token`. |

**CSRF (signed double-submit bound to the session)**

- At login/registration/token-cookie issuance, the API generates a random 32-byte nonce and derives the CSRF token as `nonce + "." + HMAC-SHA256(SECRET_KEY, "csrf:" + nonce + ":" + jti)`.
- For unsafe cookie-authenticated requests, the API recomputes the HMAC using the JWT's `jti`, compares it in constant time to the cookie value, and compares the cookie value in constant time to the `X-CSRF-Token` header. Any mismatch returns `403 csrf_failed`.
- Because the token is bound to the JWT's `jti`, a forged cookie cannot be paired with a victim's session.
- Browser auth endpoints (`login`, `register`, `token`) reject requests whose `Origin` header is present and not in the configured allowlist.

**Logout and revocation**

- `POST /api/v1/auth/logout` extracts the current `jti` and `exp`, inserts `(jti, user_id, expires_at, now)` into `revoked_tokens` (idempotent), clears both cookies, and audit-logs the action.
- Tokens remain revoked until natural expiry; the worker deletes rows whose `expires_at` is in the past.
- Password change increments `users.token_version`, invalidating every outstanding token for that user, clears cookies, and requires a fresh login. Deactivation also prevents authentication immediately.

**Bearer API flow**

`POST /api/v1/auth/token` accepts JSON `{email, password}`, applies the same rate limits and verification, and returns `{access_token, token_type: "bearer", expires_in}` without setting cookies. API clients send `Authorization: Bearer <token>`. Logout with a Bearer token revokes that `jti`.

### 5.3 Organization context and tenant isolation

1. All org-scoped routes declare a dependency on `get_org_context`.
2. The dependency requires a positive integer `X-Organization-Id` header.
3. If `principal.system_role == super_admin`, the organization is loaded by ID and the effective role is `super_admin`. No membership row is required.
4. Otherwise, a single query loads the membership for `(organization_id, user_id)`. A missing membership returns `403 organization_access_denied` without revealing whether the organization exists.
5. Every service function that reads or writes a tenant-owned entity receives `org_id` explicitly and includes `entity.organization_id == org_id` in its queries. Child entities are reached through parent joins or carry `organization_id` themselves.
6. Cross-tenant references inside request bodies (dataset IDs, mapping IDs, job IDs, assignee IDs, report IDs, parent IDs in URLs) are resolved with organization scope. A foreign ID is reported as `404` (or `422` for an invalid reference) without disclosing foreign data.
7. Tests attempt cross-tenant access on every resource family with another organization's IDs and expect denial/not-found.

### 5.4 Dataset upload and validation pipeline

```mermaid
flowchart TB
    A["POST /api/v1/datasets/upload<br/>multipart file + optional name, description"] --> B["Stream request to DATA_DIR/tmp<br/>count bytes, SHA-256, enforce MAX_UPLOAD_SIZE_MB"]
    B -->|"too large"| X["422 dataset_validation_failed<br/>delete temp file, audit rejection"]
    B --> C["Detect format<br/>extension + magic/decoding checks"]
    C --> D["Stream-parse rows as raw text<br/>CSV via pandas dtype=str, UTF-8 only<br/>XLSX via openpyxl read_only data_only"]
    D --> E["Structural checks<br/>non-empty header, no blank/duplicate headers,<br/>rows/columns/cell limits, XLSX uncompressed limit"]
    E -->|"invalid"| X
    E --> F["Profile columns and rows<br/>types, empties, distincts, mixed types,<br/>exact duplicate groups"]
    F --> G["Move temp file atomically to uploads/org_ID/UUID.ext"]
    G --> H["One DB transaction:<br/>datasets + dataset_columns + audit log"]
    H --> I["201 dataset detail with validation summary"]
```

- Validation never relies on the client-supplied filename path or MIME type. The storage filename is `<uuid4>.<csv|xlsx>` under the organization folder.
- Header names are trimmed of surrounding whitespace; original data values are preserved exactly as text (with canonical text conversion for typed Excel cells, see [04-reconciliation-spec.md](04-reconciliation-spec.md)).
- Failed uploads remove the temporary file and never create `datasets` rows. Rejections are recorded in `audit_logs` with organization, actor, filename, and reason.
- Column profiling reads values as raw text; it does not alter the stored file.
- Preview and profiling detail endpoints re-read the stored file in bounded chunks; preview returns at most 100 rows.

### 5.5 Reconciliation job lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Analyst as Analyst (browser)
    participant API as FastAPI API
    participant DB as MySQL
    participant W as Worker
    participant FS as Shared volume
    Analyst->>API: POST /api/v1/reconciliation {name, dataset_a_id, dataset_b_id, mapping_id}
    API->>DB: validate org scope, datasets, mapping compatibility
    API->>DB: INSERT job queued + config/dataset snapshots + audit (one tx)
    API-->>Analyst: 202 {id, status: queued}
    loop Worker poll
        W->>DB: recover stale running jobs:<br/>close attempt as failed_transient, schedule backoff retry or fail terminal
        W->>DB: claim one due queued job (next_attempt_at <= now) FOR UPDATE SKIP LOCKED:<br/>attempt_count += 1, insert running attempt, reconciliation.started
    end
    W->>FS: read dataset A and B by snapshot storage keys
    W->>W: parse rows + run pure reconciliation engine
    alt Success and ownership guard passes
        W->>DB: ONE transaction: guard running + worker_id + attempt_count,<br/>insert results, details, exceptions + history,<br/>complete attempt + job, append reconciliation.completed
    else Permanent failure, or transient failure with no retries left
        W->>DB: rollback, short guarded transaction:<br/>close attempt failed_permanent/failed_transient, mark job failed, append reconciliation.failed
    else Transient failure with retries remaining
        W->>DB: rollback, short guarded transaction:<br/>close attempt failed_transient, retry_count += 1,<br/>job queued with next_attempt_at = now + exponential backoff, append reconciliation.retry_scheduled
    end
    W->>DB: after terminal commit only: notification hook (never changes job state)
    loop Until terminal
        Analyst->>API: GET /api/v1/reconciliation/{job_id}
        API->>DB: scoped job + summary
        API-->>Analyst: status, counts, timestamps, snapshots
    end
    Analyst->>API: GET /api/v1/reconciliation/{job_id}/results?classification=mismatched
    API->>DB: scoped paginated results + details
    API-->>Analyst: result groups with field-level differences
```

**Job creation (API transaction)**

1. Resolve active organization and role (`super_admin`, `administrator`, or `analyst` required).
2. Load Dataset A, Dataset B, and mapping scoped to the organization; reject if any is missing (`404`) or datasets are identical (`422`).
3. Validate all mapping columns exist in the respective datasets; collect missing columns and return `422 mapping_incompatible` if any.
4. Build `config_snapshot`: schema version, mapping id/name/scenario, ordered fields with every rule, key fields, ignored columns for both datasets.
5. Build `dataset_a_snapshot` and `dataset_b_snapshot`: IDs, names, original filename, format, SHA-256, row/column counts, storage key, sheet name.
6. Insert the job with status `queued`; insert the audit log `reconciliation.created`; commit.
7. Return `202 Accepted` with the job header. `Location` header points to the job resource.

**Worker recovery, claims, and retry policy**

- **Failure classification.** Worker code classifies a failure before changing job state. **Transient** is an explicit allowlist of recoverable infrastructure conditions: a stale worker lease, database operational errors/deadlocks/lock timeouts, temporary storage or I/O unavailability, and temporary resource exhaustion. **Permanent** covers deterministic data, configuration, and engine errors (unsupported snapshot version, invalid configuration, missing or invalid dataset evidence, parse failures that will recur, engine contract/invariant failures) and any exception not recognized as transient. Unknown errors are permanent.
- **Stale recovery.** Jobs with `status = 'running'` and `heartbeat_at < now − WORKER_STALE_AFTER_SECONDS` are candidates. Under a row lock, close the running `reconciliation_attempts` row as `failed_transient` with `finished_at = now`, `failure_reason_code = 'worker_stale'`, and a safe failure message. If `retry_count < WORKER_MAX_RETRIES`, increment `retry_count`, set the attempt's `retry_delay_seconds` and `next_attempt_at`, then set the job `status = 'queued'`, `next_attempt_at = now + delay`, and clear `worker_id`, `started_at`, `heartbeat_at`, `failed_at`, and `error_message`; append `reconciliation.retry_scheduled`. Otherwise mark the job `status = 'failed'`, set `failed_at = now`, keep a safe `error_message`, clear `next_attempt_at`, and append `reconciliation.failed`. Each candidate's state changes and audit row commit in one transaction.
- **Claim step.** Within a short transaction, select one `queued` job with `next_attempt_at <= now` ordered by `next_attempt_at, id` using `FOR UPDATE SKIP LOCKED`. Set `status='running'`, `worker_id` to a generated worker identifier (hostname + pid + random suffix), `started_at=now`, `heartbeat_at=now`, `attempt_count += 1`, `next_attempt_at = NULL`, clear `failed_at`/`error_message`, insert the `reconciliation_attempts` row (`attempt_number = attempt_count`, `status='running'`, `started_at=now`, `heartbeat_at=now`), and insert the `reconciliation.started` audit row (actor null); commit.
- **Exponential backoff.** For the `n`-th scheduled retry (`n = 1, 2, 3`), `delay_seconds = WORKER_RETRY_BACKOFF_BASE_SECONDS × 2^(n−1)` and `next_attempt_at = failure_or_recovery_time + delay_seconds`. Defaults are 60 s, 120 s, and 240 s. There is no jitter in v1 so tests are deterministic. `WORKER_MAX_RETRIES` defaults to 3 and may only be lowered (0–3); the hard ceiling is 3 retries after the initial attempt.
- Workers poll every `WORKER_POLL_INTERVAL_SECONDS` (default 2) when no due job is available.

**Processing**

1. Read snapshot config and both dataset files from the shared volume using snapshot storage keys; parse with the same raw-text parsers used at upload, re-checking configured limits.
2. Run `reconcile(rows_a, rows_b, config)` in memory. No database writes occur during engine execution.
3. Convert the outcome into bulk insert payloads: results, details, exceptions, initial exception history (`created`, actor null/system, to status `open`), and job summary fields.
4. Write everything in **one transaction**. The first statement locks the job row with `SELECT … FOR UPDATE` and verifies `status == 'running'`, `worker_id == this worker`, and `attempt_count == the claimed attempt`. If not, roll back (the attempt was reclaimed or the job completed). Insert results in chunks, details, exceptions, and history rows; close the attempt row as `completed` with `finished_at`/`heartbeat_at`; update the job's counts, `result_count`, `rows_a`, `rows_b`, `success_rate`, `completed_at`, `heartbeat_at`, `status='completed'`; and add the `reconciliation.completed` audit row (actor null, metadata includes worker ID and attempt). Commit.
5. On any exception: roll back the finalization transaction. In a new short transaction, lock and verify the job is still `running` with this `worker_id` and `attempt_count`; if not, do nothing (a reclaimed owner or completed job is never modified). Otherwise classify and apply one outcome:
   - **Permanent:** close the attempt `failed_permanent` with a safe reason code/message, set the job `failed` with `failed_at`, safe `error_message`, and `next_attempt_at = NULL`, and audit `reconciliation.failed`.
   - **Transient with retries remaining (`retry_count < WORKER_MAX_RETRIES`):** close the attempt `failed_transient` with reason code/message, `retry_delay_seconds`, and `next_attempt_at`; increment `retry_count`; set the job `queued` with `next_attempt_at` and clear `worker_id`/`started_at`/`heartbeat_at`/`failed_at`/`error_message`; audit `reconciliation.retry_scheduled`.
   - **Transient with no retries remaining:** close the attempt `failed_transient` with no scheduled retry, set the job `failed` with `failed_at`, safe `error_message`, and `next_attempt_at = NULL`, and audit `reconciliation.failed`.
   No results or exceptions exist for a failed attempt because they were never committed.
6. After a terminal commit only, send notifications (job completed or failed) through the notification service; failures here are logged and never alter the job state.

**Why there are no partial or duplicate results**

- Results are not inserted incrementally. Bulk inserts happen inside the finalization transaction after the engine has produced the complete outcome in memory.
- If the process dies before commit, MySQL rolls back everything; the job remains `running` until stale recovery closes the attempt and either schedules a backoff retry or fails the job terminally. If it dies after commit, the job is `completed` and no retry is scheduled.
- Every attempt recomputes from the immutable snapshot and dataset files. The single-writer guard checks status, worker ID, and attempt number, so a stale worker cannot commit a second result set after its attempt was reclaimed.
- `(job_id, record_key_hash)` uniqueness on `reconciliation_results`, one-exception-per-result uniqueness, and one attempt row per `(job_id, attempt_number)` reinforce idempotency at the schema level.

**Limits of in-memory processing**

Default limits (100,000 rows per dataset, 100 columns, 50 mapped fields) keep engine input in memory within the reference container budget. Larger volumes require raising limits and worker memory proportionally; streaming reconciliation is a future improvement.

### 5.6 Exception state changes

```mermaid
stateDiagram-v2
    [*] --> open: job completes, exception created for non-matched result
    open --> in_progress: start investigation
    open --> resolved: resolved directly, note required
    in_progress --> resolved: resolution note required
    resolved --> closed: close, note required
    resolved --> reopened: reopen, note required
    closed --> reopened: reopen, note required
    reopened --> in_progress: resume investigation
    reopened --> resolved: resolution note required
```

Only the transitions shown are allowed. In particular, `open`, `in_progress`, and `reopened` cannot jump directly to `closed`; the exception must be resolved first. A `closed` exception can only move to `reopened`.

- `PATCH /api/v1/exceptions/{id}` accepts an optional `assignee_id` and/or `status`, with `note`.
- Assignment and status changes made in the same request are validated together and applied inside one transaction. Each actual change appends its own `exception_history` row, in order: assignment first, then status.
- Resolving, closing, and reopening require a non-empty `note`. Notes are trimmed and limited to 4,000 characters.
- `resolved_at` is set on transition to `resolved`; `closed_at` is set on transition to `closed`; both reset to null when reopened. Other transitions leave timestamps as they are.
- Comments are separate rows in `exception_comments`; adding one also appends an `exception_history` row with action `commented` and the comment text as `note`.
- Assignments must target an active member of the same organization with role `administrator` or `analyst`. `assignee_id: null` unassigns.
- The exception row is locked with `SELECT … FOR UPDATE` before validation and update to prevent concurrent transitions from racing.
- After commit, a new assignee receives a notification (logged, emailed only when SMTP is enabled). Notification failure does not roll back the change.
- Viewer requests are rejected with `403`; cross-organization IDs resolve as not found/forbidden without leaking data.

### 5.7 Report generation and download

1. `POST /api/v1/reports` validates role (`super_admin`, `administrator`, `analyst`), org-scoped job existence, `job.status == 'completed'`, and format in `{xlsx, csv, pdf}`.
2. The report service reads job snapshots, result aggregates, detail rows, and exceptions with assignee names joined, ordered deterministically. It never reads source dataset files.
3. The selected generator writes to `DATA_DIR/tmp/<uuid>.<ext>` and flushes/closes the file. Excel/CSV outputs pass every untrusted text cell through formula-injection sanitization. PDF caps detail rows at `REPORT_PDF_MAX_DETAIL_ROWS` (default 500) and prints a truncation notice when needed.
4. The file is moved atomically to `reports/org_<id>/<uuid>.<ext>`, size and SHA-256 are computed, and a `reports` row is inserted with status `ready` and a deterministic `download_filename`. An audit entry `report.generated` is written in the same transaction.
5. If generation fails, the temp file is removed; a `failed` report row is recorded in a fresh transaction with a safe `error_message`; `report.generation_failed` is audit-logged; the API returns `500 report_generation_failed` with the request ID.
6. `GET /api/v1/reports/{id}/download` checks org scope and status, verifies the file exists under the storage root, writes an audit entry `report.downloaded`, and streams the file with `Content-Type` and `Content-Disposition: attachment; filename="…"`. Missing files return `410 report_file_missing`.

### 5.8 Dashboard queries

- All numbers are computed from database records for the active organization inside the request; no materialized cache in v1.
- Summary metrics aggregate `reconciliation_jobs` where `status='completed'` and `exceptions` by status. Job count covers all statuses.
- Daily trend uses `DATE(completed_at)` grouped in UTC for completed jobs in the window, then zero-fills in Python. The optional `scenario` filter applies to the trend, exception category distribution, and recent jobs; summary cards remain organization-wide all-time, and recent activity is not filtered by scenario because audit rows carry no scenario.
- Exception distribution groups exceptions created in the selected window by category (joined to jobs when a scenario filter is present).
- Recent jobs select the latest 5 jobs created in the window (any status, filtered by scenario when provided). Recent activity selects the latest 8 audit entries for the organization created in the window.
- Missing metric equals `missing_in_a_count + missing_in_b_count`; resolved exceptions equal `resolved + closed`; open exceptions equal `open + in_progress + reopened`.
- Queries rely on the composite indexes in [03-data-model.md](03-data-model.md); dashboard reads use short-lived read transactions.

---

## 6. Security architecture

| Control | Design |
|---|---|
| Password protection | Argon2id hashing, policy validation, dummy verification for unknown users, no password reuse in logs/audit. |
| Token security | Short-lived HS256 JWT, strong env secret, issuer/audience validation, `jti` + `token_version` revocation, DB-backed user state checked per request. |
| Browser session | `HttpOnly` cookie, `SameSite=Lax`, `Secure` in production, no tokens in web storage, signed double-submit CSRF bound to `jti`, Origin validation on auth endpoints. |
| Authorization | Role checks at dependency level, organization membership per request, service-level invariant checks, scoped queries in every service, no UI-only enforcement. |
| Tenant isolation | Organization context mandatory, `organization_id` predicates in queries, foreign IDs resolved within org scope, cross-tenant attempts covered by dedicated tests. |
| Injection | SQLAlchemy ORM/parameter binding only, allowlisted sort/filter columns, Jinja-free API (JSON only), frontend uses `textContent`/escaping. |
| Rate limiting | DB-backed fixed-window counters with HMAC-hashed keys; limits defined in `SEC-06`; `429` with `Retry-After`; cleanup by worker. |
| File uploads | Streaming size limit, extension plus content/magic validation, no macro XLSX, decompression size cap, structural checks, UUID storage names, private storage directory. |
| File downloads | Authorization plus org scope, storage-key path containment check, attachment disposition, no direct URL. |
| Spreadsheet export | Formula injection prefixing for cells starting with `=`, `+`, `-`, `@`, tab, or carriage return. |
| Error handling | Stable error envelope and codes, generic production messages, request ID for correlation, stack traces only in server logs. |
| Audit | Append-only audit table written in the same transaction as successful mutations; failed logins and rate limits logged separately; no secrets in metadata. |
| Headers / browser hardening | CSP without inline scripts, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` minimal, `frame-ancestors 'none'`, HSTS when TLS is terminated. |
| Secrets | Environment variables via `.env`/orchestrator secrets, `.env` ignored, `.env.example` placeholders only, no defaults for production secrets. |
| Logging | JSON logs with request ID; passwords, tokens, cookies, authorization headers, and SMTP credentials never logged. |

### 6.1 Error envelope

All non-2xx responses (including framework validation errors and unhandled production errors) return:

```json
{
  "error": {
    "code": "mapping_incompatible",
    "message": "Mapping columns do not exist in the selected datasets.",
    "details": [
      {"field": "dataset_a", "message": "Missing column 'salary'."}
    ],
    "request_id": "7f0c6c1e-7cc9-4d6d-9a8b-0e2f9f0d6a11"
  }
}
```

`details` is always a list (empty when no details apply). Error codes are defined in [05-api-blueprint.md](05-api-blueprint.md).

### 6.2 Security headers at Nginx

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none';
  base-uri 'self'; form-action 'self'; frame-ancestors 'none'
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
X-Frame-Options: DENY
```

`style-src 'unsafe-inline'` is permitted because Bootstrap and Chart.js set style attributes at runtime; scripts remain restricted to same-origin files with no inline event handlers or `<script>` blocks. HSTS is added only when HTTPS is enabled.

---

## 7. Data and storage architecture

### 7.1 Database

- MySQL 8.4 LTS, InnoDB, `utf8mb4` with `utf8mb4_0900_ai_ci` for general text and `ascii_bin` for hashes where appropriate.
- All timestamps stored as UTC in `DATETIME(6)`; application sets defaults and updates.
- SQLAlchemy 2.x declarative models; Alembic is the only mechanism that changes schema.
- Full table design: [03-data-model.md](03-data-model.md).

### 7.2 File storage layout

```
DATA_DIR/
  uploads/
    org_<organization_id>/
      <uuid4>.csv
      <uuid4>.xlsx
  reports/
    org_<organization_id>/
      <uuid4>.xlsx
      <uuid4>.csv
      <uuid4>.pdf
  tmp/
    <uuid4>.part
```

- `storage_key` columns store paths relative to `DATA_DIR` (for example `uploads/org_12/3f2c….csv`).
- Path resolution rejects absolute keys, `..`, symlinks escaping the root, and any resolved path not inside the configured storage root.
- Dataset files are written once and never edited (no update endpoint modifies a file).
- Nginx never mounts or serves `DATA_DIR`.
- `StorageBackend` interface (`save_temp`, `move_to_final`, `open`, `delete`, `exists`, `resolve_path`) isolates local-disk details and leaves room for an S3 adapter later.

### 7.3 Data flow and lineage

```mermaid
flowchart LR
    SRC["Source system export"] --> UP["Uploaded file<br/>immutable, SHA-256"]
    UP --> DS["datasets + dataset_columns"]
    DS --> MAP["column_mappings + fields"]
    DS --> JOB["reconciliation_jobs<br/>dataset + config snapshots"]
    MAP --> JOB
    JOB --> RES["reconciliation_results"]
    RES --> DET["reconciliation_details<br/>original values"]
    RES --> EXC["exceptions"]
    EXC --> COM["exception_comments"]
    EXC --> HIS["exception_history"]
    JOB --> REP["reports<br/>file + metadata"]
    JOB -.-> AUD["audit_logs"]
```

Deleting a mapping after jobs exist leaves jobs intact (`mapping_id` becomes null; snapshot remains). Deleting a dataset is blocked while any job references it, so evidence files remain readable for future report generation and audit.

---

## 8. Deployment architecture

```mermaid
flowchart TB
    Client["Browser<br/>HTTPS via external TLS terminator or Nginx certs"] --> WEB

    subgraph Host["Single-host Docker Compose deployment"]
        subgraph Network["Internal Docker network"]
            WEB["web<br/>Nginx :80<br/>published port ${WEB_PORT:-8080}"]
            MIGRATE["migrate<br/>one-shot alembic upgrade head"]
            API["api<br/>Uvicorn :8000 x UVICORN_WORKERS<br/>not published"]
            WORKER["worker<br/>python -m app.worker<br/>not published"]
            DB[("db<br/>mysql:8.4 :3306<br/>not published")]
        end
        subgraph Volumes["Named volumes"]
            MYSQLDATA[("mysql_data")]
            FILEDATA[("datasync_files<br/>/data")]
        end
    end

    SMTP["SMTP relay"]
    WEB -->|"/api/*, /health, /ready"| API
    API --> DB
    WORKER --> DB
    API --> FILEDATA
    WORKER --> FILEDATA
    DB --> MYSQLDATA
    MIGRATE --> DB
    API -.-> SMTP
    WORKER -.-> SMTP
```

### 8.1 Containers and startup order

| Service | Image / build | Command | Depends on | Published port |
|---|---|---|---|---|
| `db` | `mysql:8.4` | MySQL with `utf8mb4`, UTC, healthcheck | — | None in production-like compose |
| `migrate` | `backend` image | `alembic upgrade head` | `db` healthy | None |
| `api` | `backend` image | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${UVICORN_WORKERS:-2} --proxy-headers --forwarded-allow-ips=*` | `migrate` completed, `db` healthy | None |
| `worker` | `backend` image | `python -m app.worker` | `migrate` completed, `db` healthy | None |
| `web` | `nginx:stable-alpine` + frontend files + config | Nginx | `api` | `${WEB_PORT:-8080}:80` |

- Migrations run only in the `migrate` service; API and worker never call `create_all` or run Alembic at startup. This avoids concurrent DDL races when scaling.
- `api` and `worker` can each be scaled horizontally (`docker compose up --scale api=2 --scale worker=2`) on the internal network. MySQL row locks coordinate workers; API is stateless apart from DB and files.
- TLS is terminated by an external load balancer/reverse proxy in production, or by mounting certificates into Nginx. The Compose file maps HTTP on `${WEB_PORT}` for local and demo use; a TLS overlay is documented in Phase 12.
- Container healthchecks: `db` (`mysqladmin ping`), `api` (`/health`), `worker` (heartbeat file updated by loop or process check), `web` (`wget` to local Nginx).
- Logs go to stdout/stderr and are captured by Docker logging.

### 8.2 Nginx responsibilities

- `location /` → static frontend with `try_files $uri $uri/ /index.html` (hash routing means only `/index.html` is needed for the app shell; `login.html` and `register.html` are separate files).
- `location /api/` → `proxy_pass http://api:8000;` with `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Request-ID` forwarding.
- `location = /health`, `location = /ready` → proxied to API.
- `client_max_body_size 26m` (25 MB upload limit plus multipart overhead); oversized requests are rejected with Nginx's 413 and the API also enforces the byte limit while streaming.
- `proxy_read_timeout` long enough for report generation (default 120s) and upload parsing (default 120s).
- Static caching: fingerprinted or version-query assets can be cached; HTML files use `Cache-Control: no-cache`.
- Security headers from section 6.2; gzip enabled; server tokens off.
- Error pages for 413/502/504 return JSON for `/api/` paths and plain text otherwise.

### 8.3 Configuration surface

All settings are read once by `app/core/config.py` (Pydantic Settings) from environment variables or an untracked `.env` file. `.env.example` (created in Phase 3, finalized in Phase 12) documents placeholders only.

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `development`, `test`, or `production`. Production enables strict secret validation. |
| `SECRET_KEY` | — (required) | At least 32 random bytes; used for JWT signing, CSRF HMAC, rate-limit key HMAC. Placeholder in `.env.example`, never a real value. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | 5–120. |
| `JWT_ISSUER` / `JWT_AUDIENCE` | `datasync-enterprise` / `datasync-api` | Token verification. |
| `DATABASE_URL` | — (required) | `mysql+pymysql://user:pass@host:3306/datasync?charset=utf8mb4`. |
| `TEST_DATABASE_URL` | — | Separate MySQL schema for integration tests. |
| `DATA_DIR` | `/data` in containers, `./var/data` locally | Storage root. |
| `MAX_UPLOAD_SIZE_MB` | `25` | 1–200. |
| `MAX_DATASET_ROWS` | `100000` | Per dataset. |
| `MAX_DATASET_COLUMNS` | `100` | Per dataset. |
| `MAX_CELL_LENGTH` | `32767` | Characters per cell. |
| `MAX_MAPPING_FIELDS` | `50` | Per mapping and job. |
| `XLSX_MAX_UNCOMPRESSED_MB` | `200` | Zip-bomb guard. |
| `REPORT_PDF_MAX_DETAIL_ROWS` | `500` | Detail lines included in PDF. |
| `COOKIE_SECURE` | `true` in production, `false` otherwise | Must be true when served over HTTPS. |
| `CORS_ORIGINS` | `["http://localhost:8080"]` | JSON array or comma-separated list; exact origins only. |
| `TRUSTED_PROXY_HOPS` | `1` | For client IP extraction behind Nginx. |
| `DOCS_ENABLED` | `true` in development, `false` in production | Controls `/docs`, `/redoc`, `/openapi.json`. |
| `LOG_LEVEL` | `INFO` | Standard Python levels. |
| `WORKER_POLL_INTERVAL_SECONDS` | `2` | Idle poll interval. |
| `WORKER_STALE_AFTER_SECONDS` | `1800` | Running job reclaim threshold. |
| `WORKER_MAX_RETRIES` | `3` | Maximum automatic retries after the initial attempt; valid range 0–3 (hard ceiling 3). |
| `WORKER_RETRY_BACKOFF_BASE_SECONDS` | `60` | Base delay for exponential backoff; retry `n` waits base × 2^(n−1); valid range 1–3600. |
| `RATE_LIMIT_LOGIN_EMAIL_PER_MINUTE` | `5` | Per IP+email. |
| `RATE_LIMIT_LOGIN_IP_PER_MINUTE` | `30` | Per IP. |
| `RATE_LIMIT_REGISTER_PER_HOUR` | `5` | Per IP. |
| `RATE_LIMIT_PASSWORD_CHANGE_PER_15_MIN` | `5` | Per user. |
| `RATE_LIMIT_UPLOAD_PER_HOUR` | `30` | Per user. |
| `RATE_LIMIT_RECONCILIATION_PER_HOUR` | `30` | Per user. |
| `RATE_LIMIT_REPORT_PER_HOUR` | `60` | Per user. |
| `SMTP_ENABLED` | `false` | When false, emails are logged as `skipped`. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_STARTTLS`, `SMTP_TIMEOUT_SECONDS` | empty / `587` / `true` / `10` | Required only when SMTP is enabled. |
| `APP_PUBLIC_URL` | `http://localhost:8080` | Used in email links. |
| Compose-only: `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `WEB_PORT`, `UVICORN_WORKERS` | — | Consumed by Docker Compose and `.env`; never committed with real values. |

### 8.4 Production operational notes

- Run MySQL with UTC (`TZ=UTC`, `--default-time-zone=+00:00`), a dedicated non-root application user with privileges limited to the application schema, and persistent `mysql_data` volume.
- Back up `mysql_data` with `mysqldump --single-transaction --routines --triggers` and snapshot the `datasync_files` volume on the same operational cadence; restore instructions are written in Phase 12.
- Containers run as non-root users where the base images permit; API/worker only need write access to `DATA_DIR`.
- Keep `SECRET_KEY` and database credentials in the orchestrator's secret store or an untracked `.env` with restricted permissions. Rotating `SECRET_KEY` invalidates all active sessions (users sign in again).
- The OpenAPI docs are disabled in production unless explicitly enabled.
- Horizontal scaling: add API and worker replicas behind the same Nginx upstream; all state is in MySQL and the shared volume. The local volume requires all replicas to share the same host volume (or replace the storage backend with shared object storage).

---

## 9. Technology stack

| Layer | Technology | Version target | Use |
|---|---|---|---|
| Language | Python | 3.12 (3.11+ supported) | Backend, tests, tooling |
| Web framework | FastAPI | 0.115+ | REST API, dependency injection, OpenAPI |
| ASGI server | Uvicorn | 0.30+ | Serving API in containers/local dev |
| Validation / settings | Pydantic + pydantic-settings | 2.x | Request/response schemas, environment config |
| ORM | SQLAlchemy | 2.0.x | Models, sessions, transactions, queries |
| MySQL driver | PyMySQL + cryptography | 1.1+ | MySQL 8 connection (caching_sha2_password) |
| Migrations | Alembic | 1.13+ | Versioned schema migrations |
| Database | MySQL | 8.4 LTS (8.0+ compatible) | Relational store and job queue |
| Data processing | pandas | 2.2+ | Raw-text CSV parsing, DataFrame profiling helpers |
| XLSX parsing | openpyxl | 3.1+ | Read-only XLSX ingestion, XLSX report writing |
| PDF generation | ReportLab | 4.x | PDF reports |
| Auth crypto | PyJWT, argon2-cffi | current stable | JWT signing, Argon2id hashing |
| Email | smtplib + email.message (stdlib) | — | Optional SMTP notifications |
| Frontend | HTML5, CSS3, JavaScript ES2022 modules | evergreen browsers | UI application |
| UI framework | Bootstrap 5.3 + Bootstrap Icons | vendored locally | Layout, components, modals, icons |
| Charts | Chart.js 4.x | vendored locally | Dashboard visualizations |
| Testing | pytest, pytest-cov, FastAPI TestClient (httpx) | current stable | Unit and integration tests |
| Containers | Docker, Docker Compose | current stable | Local and production-style deployment |
| Web server | Nginx | stable-alpine | Static hosting, reverse proxy, headers |

Frontend vendor assets are checked into `frontend/assets/vendor/` with their license files so the application runs offline and the CSP can remain same-origin.

---

## 10. Planned repository structure

```
datasync/
├── README.md                          # Created in Phase 12 (overview, screenshots, run guide)
├── .env.example                       # Placeholders only; Phase 3, finalized Phase 12
├── .gitignore
├── docker-compose.yml                 # db, migrate, api, worker, web
├── docs/
│   ├── phase-01/                      # This phase
│   └── screenshots/                   # Added in Phase 12
├── deploy/
│   └── nginx/
│       ├── nginx.conf
│       └── default.conf
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── pyproject.toml                 # pytest config, project metadata
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── worker.py
│   │   ├── cli.py
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── api/v1/endpoints/
│   │   ├── services/
│   │   ├── engine/
│   │   ├── processing/
│   │   ├── reporting/
│   │   ├── worker/
│   │   └── templates/emails/
│   └── tests/
│       ├── conftest.py
│       ├── unit/                      # engine, security helpers, normalization
│       ├── services/                  # service behavior with test DB where needed
│       ├── integration/               # API workflows via TestClient + MySQL
│       └── fixtures/                  # sample CSV/XLSX generators
└── frontend/
    ├── login.html
    ├── register.html
    ├── index.html
    └── assets/
        ├── css/                       # tokens, base, layout, components
        ├── js/
        │   ├── app.js, router.js, api.js, state.js, ui.js
        │   ├── components/
        │   └── pages/
        ├── img/
        └── vendor/                    # bootstrap, bootstrap-icons, chart.js, fonts
```

---

## 11. Architecture decision record summary

| ADR | Decision | Rationale | Main consequence / trade-off |
|---|---|---|---|
| ADR-01 | Modular monolith + separate worker from one codebase | Simple deployment, shared domain code, durable jobs | Two processes to operate; monolith boundaries must be kept disciplined. |
| ADR-02 | MySQL-backed job queue with `SKIP LOCKED` | No extra broker; transactional job state and results | Polling adds up to `WORKER_POLL_INTERVAL_SECONDS` latency and DB polling load (small at this scale). |
| ADR-03 | Synchronous SQLAlchemy 2 + PyMySQL | Straightforward transaction handling, mature tooling, predictable tests | A blocked DB call occupies a thread; Uvicorn runs sync endpoints in a threadpool, scaled with workers. |
| ADR-04 | Browser JWT in `HttpOnly` cookie with signed CSRF; Bearer via separate token endpoint | Protects tokens from script access and unsafe cross-site requests while supporting API clients | CSRF handling required for cookie flows; two auth transport paths to test. |
| ADR-05 | Global `super_admin` vs per-organization membership roles | Prevents tenant admins from creating platform admins; supports multi-org users | Two role concepts to explain in UI and docs. |
| ADR-06 | Exact string-based business keys; type-aware per-field comparison | Deterministic, explainable, preserves leading zeros | No fuzzy matching; data with inconsistent IDs needs cleanup before reconciliation. |
| ADR-07 | Immutable files + job config snapshots | Auditable, reproducible history; deleting mappings is safe | Storage grows; cleanup policies must respect audit retention. |
| ADR-08 | Local shared volume behind a storage abstraction | Fits required stack; supports Compose; S3 can be added later | Horizontal scaling requires a shared host volume; not multi-region. |
| ADR-09 | Vanilla ES modules with vendored Bootstrap/Chart.js, hash routing | No Node build pipeline, offline-capable, strict CSP-friendly, direct control of look and feel | More manual DOM/state code than a framework; must enforce escaping discipline. |
| ADR-10 | Reports generated synchronously from stored results | Results are bounded; simple UX; no second job type | Very large exception sets can take seconds; PDF detail cap keeps PDFs usable. |
| ADR-11 | Database-backed rate limiting | Consistent across API replicas without Redis | Extra DB write per limited request; expired windows cleaned by worker. |
| ADR-12 | PDF via ReportLab; XLSX/CSV via openpyxl/pandas/stdlib | Pure Python, no system libraries, consistent container | PDF layout is coded manually rather than HTML/CSS. |

---

## 12. Capacity, limits, and scaling path

| Dimension | Default limit | Enforcement | Scaling path |
|---|---|---|---|
| Upload size | 25 MB | Nginx body limit + API streaming counter | Raise env + Nginx limit; object storage |
| Rows per dataset | 100,000 | Parser during upload + worker re-check | Raise env + worker memory; streaming engine later |
| Columns per dataset | 100 | Parser | Raise env |
| Cell length | 32,767 chars | Parser | Fixed by MySQL TEXT capacity and Excel compatibility |
| Mapped fields | 50 | Pydantic + service | Raise env |
| XLSX uncompressed size | 200 MB | Zip inspection before openpyxl | Raise env |
| PDF detail rows | 500 | Report generator + stored cap marker | Raise env or use XLSX/CSV |
| API page size | 100 | Pydantic query validation | Cursor pagination for large result sets later |
| Worker concurrency | 1 job per worker process | One job at a time per worker | Run more worker replicas |
| Report generation | Synchronous per request | Bounded by job limits | Move to worker queue if generation time grows |

**Unknown at Phase 1, measured in Phase 11:** actual timings for a 10,000-row and 100,000-row job on the reference container profile, dashboard query latency with 50,000 exceptions, and report generation time for high-difference jobs. If targets in [01-requirements.md](01-requirements.md) are missed, indexes or batch sizes will be tuned and results recorded in the test summary.

---

## 13. Cross-cutting conventions

- **Identifiers:** positive `BIGINT` auto-increment primary keys. APIs expose numeric IDs; authorization checks always run. No public opaque IDs in v1.
- **Timestamps:** database columns `DATETIME(6)` stored as naive UTC; Pydantic serializes with `Z`. The app never relies on the MySQL server time zone.
- **Money and tolerance:** `DECIMAL`/Python `Decimal`; tolerance is stored as `DECIMAL(21,6)` and serialized as a string to avoid float rounding. JSON numbers are never used for comparisons.
- **JSON columns:** used only for bounded configuration and metadata (snapshots, rule options, audit metadata, row-number lists); never for full datasets or result tables.
- **Transactions:** one service call equals one transaction unless it explicitly coordinates a post-commit notification or file compensation. `Session.commit()` is called by services, not routers.
- **Logging:** `request_id`, `user_id`, `organization_id`, route, status, and duration are logged per request. Job logs include `job_id`, `worker_id`, `attempt_count`, `retry_count`, and the failure reason code when an attempt fails.
- **Pagination envelope:** `{items, page, page_size, total, pages}` for all list endpoints.
- **Time handling in tests:** tests freeze or inject time only where expiry/window logic is tested; database defaults remain explicit UTC values supplied by the application to avoid server timezone differences.
