# 06 — Delivery and Test Plan

> **Phase 1 deliverable** · Normative plan for Phases 2–12 and the test traceability contract  
> Every later phase ends with a written hand-off and a gate. The next phase starts only after explicit user approval.

---

## 1. Delivery model

1. **One phase at a time.** Phases run in the order below. No phase starts work belonging to a later phase unless this document is formally revised.
2. **Phase hand-off.** At the end of each phase the implementer reports:
   - what was developed and why;
   - every file added or changed and its purpose;
   - exact steps to run the new functionality;
   - test cases executed, with commands and actual results;
   - explicit regression evidence for earlier phases;
   - any known limitation, defect, or deviation from this plan.
3. **No claims without execution.** A test is “passing” only when it was run in the reported phase and environment. Untested behavior is labeled untested. Placeholder or mock-only functionality is not counted as delivered.
4. **Change control.** A design change discovered during implementation is recorded as an amendment in `docs/decisions.md`, naming affected requirement IDs and documents. The Phase 1 documents remain the baseline.
5. **Definition of done.** Every phase satisfies the common definition of done in section 4.1 before its approval gate.

The commands and file names below describe the planned end state. In Phase 1 only documentation exists, so no application command is runnable yet.

---

## 2. Phase plan

### 2.1 Overview

| Phase | Name | Primary outcome | New user-visible pages |
|---:|---|---|---|
| 1 | Requirements & System Architecture | Approved contracts for product, data, engine, API, UI, delivery, and tests | None (documentation only) |
| 2 | Database Schema & Relationships | All 19 tables, constraints, indexes, and the initial Alembic migration verified on MySQL 8 | None |
| 3 | Backend & Web Foundation | Configured FastAPI skeleton, error/logging/security primitives, health probes, vendored frontend assets and design tokens | None |
| 4 | Authentication & Account Security | Registration, login, logout, tokens, CSRF, rate limits, password change, bootstrap CLI; auth pages and first shell | Login, Registration, Account Settings |
| 5 | Organizations, Membership & Platform Users | Organizations, members, platform users, organization switcher, role-aware shell | Organization Management, User Management |
| 6 | Dataset Management & Upload | Streaming CSV/XLSX ingestion, profiling, previews, guarded deletion | Dataset Management, Dataset Upload |
| 7 | Reconciliation Engine | Pure, deterministic reconciliation package with exhaustive unit tests and benchmarks | None |
| 8 | Column Mapping, Jobs, Worker & Results | Mapping profiles, snapshotted jobs, durable MySQL queue, atomic finalization, results browser | Column Mapping, Reconciliation Configuration, Reconciliation Results |
| 9 | Exceptions, Notifications & Dashboard | Exception workflow with history/comments, notification logging, analytics dashboard, worker maintenance | Exception Management, Dashboard |
| 10 | Reports & Audit Logs | XLSX/CSV/PDF reports from stored results, audit log explorer, report and audit controls on existing pages | Report Management, Audit Logs (completes all 14 pages) |
| 11 | Test Hardening, Security & Performance | Full regression, security abuse cases, accessibility and browser matrix, performance evidence, defect fixes | None (fixes only) |
| 12 | Deployment, Documentation & Final Handoff | Docker/Compose/Nginx deployment, README with diagrams and screenshots, clean-room verification | None |

### 2.2 Phase 1 — Requirements & System Architecture

**Goal.** Freeze an implementable, internally consistent contract and obtain approval, including confirmation of defaults D1–D10 in [README.md](README.md#3-decisions-that-need-your-confirmation).

**Deliverables.**

- [README.md](README.md), [01-requirements.md](01-requirements.md), [02-system-architecture.md](02-system-architecture.md), [03-data-model.md](03-data-model.md), [04-reconciliation-spec.md](04-reconciliation-spec.md), [05-api-ui-blueprint.md](05-api-ui-blueprint.md) with [05-api-blueprint.md](05-api-blueprint.md) and [05-ui-blueprint.md](05-ui-blueprint.md), and this document.
- Traceability matrix in section 5 covering every functional, non-functional, and business-rule ID.

**Exit gate / verification.**

- Automated documentation checks in section 6 pass: all links resolve, requirement IDs are unique, traceability coverage is 100%, the required tables/endpoints/pages are present, tables and code fences are balanced, and Mermaid diagrams parse (or any validator limitation is recorded precisely).
- User approves Phase 1 and confirms or amends D1–D10.
- No application code exists yet; application tests are therefore not applicable in Phase 1.

### 2.3 Phase 2 — Database Schema & Relationships

**Goal.** Turn [03-data-model.md](03-data-model.md) into a migration-verified MySQL schema.

**Deliverables.**

- Backend project skeleton under `backend/`: pinned `requirements.txt` / `requirements-dev.txt`, `pyproject.toml` (pytest configuration), package layout, `.gitignore` entries for virtual environments, caches, and `.env`.
- `app/core/config.py`: `Settings` with `DATABASE_URL` and test database support (full environment surface is completed in Phase 3).
- `app/db/base.py` (declarative base with naming convention) and `app/db/session.py` (engine/session factory).
- SQLAlchemy 2 models for all 19 tables (see [decisions.md](../decisions.md) AMD-001 for the D6 amendment): `User`, `Organization`, `OrganizationMember`, `Dataset`, `DatasetColumn`, `ColumnMapping`, `ColumnMappingField`, `ReconciliationJob`, `ReconciliationAttempt`, `ReconciliationResult`, `ReconciliationDetail`, `ExceptionRecord`, `ExceptionComment`, `ExceptionHistory`, `Report`, `AuditLog`, `NotificationLog`, `RevokedToken`, `RateLimitCounter`.
- `alembic.ini`, `alembic/env.py`, initial migration creating every table, constraint, index, and FK delete rule in dependency order, with a working downgrade.
- Test harness for a dedicated MySQL test schema (`TEST_DATABASE_URL`), plus schema tests listed in [03-data-model.md](03-data-model.md#101-schema-level-test-checklist-phase-2).
- A short `backend/README.md` section (or root development notes) describing how to start a MySQL 8.4 instance for tests, set environment variables, and run migrations. The full Compose stack arrives in Phase 12.

**Exit gate.**

- `alembic upgrade head` succeeds on an empty MySQL 8.4 schema; `alembic downgrade base` succeeds and a second upgrade returns to the same DDL.
- Alembic autogenerate comparison after upgrade reports no pending model changes.
- All schema tests pass: column types/nullability, unique constraints, CHECK constraints, FK delete rules, multiple `NULL` key hashes permitted per job, cascade rules, UTC `DATETIME(6)` round-trips, and job retry / attempt-history constraints from D6.
- No feature endpoints or frontend pages are added.

### 2.4 Phase 3 — Backend & Web Foundation

**Goal.** Provide the shared platform every later endpoint and page depends on, without implementing product features yet.

**Deliverables.**

- FastAPI application factory (`app/main.py`) with router namespace `/api/v1`, `/health` (no DB), and `/ready` (`SELECT 1`).
- Full `Settings` surface from [02-system-architecture.md](02-system-architecture.md#83-configuration-surface) with startup validation, including refusal to start in production with a missing/weak `SECRET_KEY` or unsafe defaults. `.env.example` with placeholders only, created here and finalized in Phase 12.
- `app/core/logging.py`: JSON formatter, request ID context, secret redaction rules.
- `app/core/errors.py`: `AppError` hierarchy, stable error codes, handlers producing the standard envelope for application, validation, HTTP, and unhandled errors; production responses never expose traces, SQL, or paths.
- `app/core/middleware.py`: request ID (accept valid incoming UUID, otherwise generate), access logging, origin checks on browser auth endpoints (wired to auth in Phase 4).
- `app/core/security.py`: Argon2id hash/verify with dummy verification helper, JWT encode/decode with claim validation, CSRF token derivation/verification, HMAC helper for rate-limit keys. Pure-ish helpers are unit tested now; endpoints use them from Phase 4.
- `app/core/pagination.py`, common schema primitives (`Page`, error envelope, enums), and DB dependency wiring.
- `app/core/rate_limit.py` implementation and unit tests (endpoint wiring happens with the relevant endpoints).
- Test configuration: `pytest` command, `conftest.py` with MySQL test schema bootstrap/migration, FastAPI `TestClient` fixture, organization/user factories, and deterministic UTC clock helper.
- Frontend static foundation: vendored Bootstrap 5.3, Bootstrap Icons, Chart.js 4, Manrope and JetBrains Mono with license files; `tokens.css`, `base.css`, `theme-init.js`, and the documented CSP-compatible loading approach. No application pages yet.

**Exit gate.**

- `/health`, `/ready` success and failure behavior covered by tests.
- Error envelope tests cover application errors, Pydantic 422 mapping, 404/405, 500-safe production behavior, and request ID propagation.
- Security primitive tests cover password policy/hash verify, JWT valid/expired/tampered/wrong issuer/audience, CSRF derivation and mismatch, HMAC determinism, and rate-limit window/upsert logic.
- Settings tests cover every limit/bound validation and production secret refusal.
- Vendored assets exist locally with pinned versions and licenses; a static check confirms no CDN URLs in first-party HTML/CSS/JS.
- Phase 2 migration/schema tests still pass.

### 2.5 Phase 4 — Authentication & Account Security

**Goal.** Deliver secure sign-in and self-service account management, plus the first usable frontend shell.

**Backend deliverables.**

- Endpoints: `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `POST /auth/token`, `GET /auth/me`, `PATCH /auth/me`, `POST /auth/change-password`.
- Database-backed rate limiting wired to register, login/token, and password-change endpoints with HMAC-derived buckets and `Retry-After`; rate-limit rejection audit rows written independently.
- Cookie issuance/clearing helpers (`HttpOnly` access cookie, readable CSRF cookie, `Secure` per config), CSRF dependency for unsafe cookie-authenticated requests, Bearer precedence, token revocation via `revoked_tokens`, `token_version` checks and increment on password change.
- `app/services/audit_service.py` base writer (append-only) and auth audit actions; system actions for login failures/rate limits logged outside business transactions.
- `app/cli.py` bootstrap command: create or promote a Super Admin by email, prompting for the password with hidden input when not supplied through a test-only argument; validates password policy; never echoes or logs the password. This is the only way to create the first Super Admin.

**Frontend deliverables.**

- `index.html`, `login.html`, `register.html`, and the shared modules `app.js`, `router.js`, `api.js`, `state.js`, `permissions.js`, `ui.js`, `format.js`, `theme.js`, base components (toast, form helpers, confirm dialog, data states), and CSS.
- P01 Login, P02 Registration, and P14 Account Settings (profile, appearance, password, memberships from `/auth/me`; full organization data arrives in Phase 5).
- Authenticated shell with ledger rail, top bar, theme switching, user menu, logout, and guarded route table. Because workspace pages are not built yet, the authenticated default route after sign-in is `#/settings`; Phase 9 changes the default to `#/dashboard`.

**Tests and verification.**

- Registration creates user + organization + Administrator membership + audit in one transaction; client-sent `system_role` is rejected; duplicate email (including case variants) returns `409 email_already_registered`.
- Password hashing uses Argon2id; policy cases; dummy verify invoked for unknown emails; login failures are generic and audit-logged without passwords.
- Cookie flags, CSRF rejection on missing/mismatched header, Origin rejection, Bearer token works without CSRF, Authorization precedence, token expiry/tampering/issuer/audience, logout revocation idempotency, password change invalidating all tokens (cookie and Bearer), inactive user rejection.
- Rate-limit boundary tests for each Phase 4 bucket, including `429` + `Retry-After` and hashed keys in the database.
- Bootstrap CLI create/promote tests and no-password-in-logs check.
- Browser acceptance: login, registration, password policy checklist, expired-session redirect, account profile/password change and forced re-login, theme persistence, 360 px layout and keyboard pass for the pages added.
- All earlier backend tests still pass.

### 2.6 Phase 5 — Organizations, Membership & Platform Users

**Goal.** Complete multi-tenant workspace administration and the organization switcher.

**Backend deliverables.**

- Endpoints: `GET/POST /organizations`, `GET/PATCH /organizations/{id}`, `GET/POST /organizations/{id}/members`, `PATCH/DELETE /organizations/{id}/members/{user_id}`, `GET /users`, `PATCH /users/{user_id}`.
- `organization_service.py` and `user_service.py`: slug generation/uniqueness, creation transaction with creator Administrator membership, list/count queries, row-locked last-Administrator checks, active-assignment checks (`assignee_has_active_exceptions`), last-active-Super-Admin and self-deactivation checks, token-version increment on deactivation, audit rows for every mutation.
- Authorization rules exactly as in [05-api-blueprint.md](05-api-blueprint.md): path-organization authorization for management endpoints; `POST /organizations` allowed only for Super Admin or a user holding an Administrator membership in at least one organization; `GET /organizations` returns accessible organizations only; foreign organizations resolve to `404`.

**Frontend deliverables.**

- P04 Organization Management (list, create, detail, profile edit, members with add/change role/remove dialogs) and P12 User Management (Super Admin only).
- Organization switcher in the top bar fed by `GET /organizations`; selection persisted only as `datasync.active_organization_id`; role-aware sidebar groups updated; Account Settings memberships upgraded to full `/organizations` data.
- Shared organization state supports future `api.org()` calls adding `X-Organization-Id`.

**Tests and verification.**

- Organization CRUD, slug collisions, Super Admin/Administrator/Analyst/Viewer access matrix for list/detail/create/edit/members/users.
- Member add by email (existing/unknown/inactive/already member), role change, removal; last-Administrator protection; active-assignment protection using fixture exception rows; removed member loses path access immediately; historical rows remain.
- Last-active-Super-Admin protection, self-deactivation protection, role promotion/demotion, deactivation invalidating tokens, reactivation, full-name edits.
- Browser acceptance: create organization, switch active organization, add/change/remove a member, read-only states for Analyst/Viewer, Super Admin user administration, role warnings, error states (409 messages), keyboard/focus of dialogs and menus.
- Regression: auth, CSRF, logout, settings flows and all earlier tests.

### 2.7 Phase 6 — Dataset Management & Upload

**Goal.** Safely ingest immutable CSV/XLSX files and expose metadata, profiles, previews, and guarded deletion.

**Backend deliverables.**

- `app/processing/storage.py`: storage root containment, temp files, atomic move, delete, SHA-256 helper, orphan handling.
- `app/processing/tabular.py`: CSV reader (UTF-8/UTF-8 BOM, comma-delimited, `dtype=str`, `keep_default_na=False`) and XLSX reader (first worksheet, `read_only=True`, `data_only=True`, macro rejection, zip/uncompressed size limit), canonical typed-cell text extraction, header normalization, structural checks, and configurable limits.
- `app/processing/profiling.py`: inferred type, empty/distinct counts, type profile, samples, mixed-type/empty-column warnings, exact duplicate row groups/counts and samples.
- Endpoints: `POST /datasets/upload`, `GET /datasets`, `GET /datasets/{id}`, `GET /datasets/{id}/preview`, `PATCH /datasets/{id}`, `DELETE /datasets/{id}` with upload rate limit, storage/DB coordination, audit rows, and `409 dataset_in_use` guarded deletion.

**Frontend deliverables.**

- P05 Dataset Management (list, filters, detail, column profile, validation summary, preview, edit dialog, delete flow) and P06 Dataset Upload (dropzone, optional metadata, XHR progress, validation errors, redirect to detail).
- Read-only experiences for Viewers; no upload control is rendered for them.

**Tests and verification.**

- CSV and XLSX valid uploads including BOM, quoted/multiline CSV cells, leading zeros, large numeric IDs, dates, booleans, sparse/empty cells, first-sheet selection; formula cells read cached values only; typed cells converted by the documented canonical rules.
- Rejections: bad extension, fake extension/wrong magic bytes, invalid UTF-8, malformed CSV rows, zero data rows, blank/duplicate headers, invalid XLSX, macro-enabled workbook, zip-bomb/uncompressed limit, row/column/cell limits, size limit; each returns `422 dataset_validation_failed` or `413 payload_too_large`, leaves no dataset row and no final/temp file, and writes `dataset.upload_rejected`.
- Profile values match hand-computed fixtures; exact duplicates and warnings correct; preview pagination returns raw stored text; list filters/sort/pagination; rename/description audit.
- Delete succeeds only when unreferenced (files and rows removed); blocked (`409 dataset_in_use`) when a job references the dataset; a file-deletion failure after commit leaves no dangling row and logs an orphan.
- Path traversal/storage-key containment tests; no API response includes `storage_key`.
- Browser acceptance: upload, validation summary, column profile, preview, edit, delete confirm/conflict, Viewer read-only; 360 px table scroll and progress announcements.
- Regression: migrations, auth/org tests, earlier browser flows.

### 2.8 Phase 7 — Reconciliation Engine

**Goal.** Implement and prove the deterministic core before exposing it through jobs.

**Deliverables.**

- Pure package `app/engine/`: `types.py`, `normalization.py`, `comparators.py`, `matcher.py`, `pipeline.py` exposing `reconcile(rows_a, rows_b, config) -> Outcome`.
- No imports of FastAPI, SQLAlchemy, pandas, filesystem, network, or settings; configuration is plain dataclasses/mappings validated inside the package.
- Unit tests for every vector ENG-01..ENG-35 in [04-reconciliation-spec.md](04-reconciliation-spec.md#11-rule-and-edge-case-test-vectors), the full worked example, key hashing/display rules, composite keys, equivalence classes for normalization, numeric boundary/tolerance cases, date formats/time zones/fractional seconds, booleans, required/empty matrix, duplicate/missing precedence, invalid paired fields, `unprocessed` injection, empty inputs, config validation, invariants, and deterministic output.
- Seeded randomized property tests (standard library `random` with fixed seeds) checking row accounting, unique key groups, precedence consistency, and input immutability over generated row sets and configs.
- Benchmarks (not gated by default test run) generating realistic 10,000-row and 100,000-row inputs and recording engine-only duration/memory in the phase report.

**Exit gate.**

- Engine line and branch coverage ≥ 95%; all engine tests pass; import-rule test proves the package stays pure.
- Worked example output matches every count, row number, hash/display key, detail description, and success rate exactly.
- No API, worker, or UI change except shared documentation notes; regression suite still passes.

### 2.9 Phase 8 — Column Mapping, Jobs, Worker & Results

**Goal.** Connect mappings, immutable files, the engine, and a durable worker into the first complete reconcile-to-results flow.

**Backend deliverables.**

- `mapping_service.py`: create/list/detail/replace/duplicate/delete mappings and field rules validation from [05-api-blueprint.md](05-api-blueprint.md); cross-field rules; unique name per organization; snapshots unaffected by later edits.
- Endpoints: `/mappings` (GET, POST, GET/{id}, PUT/{id}, POST/{id}/duplicate, DELETE/{id}); `POST /reconciliation`, `GET /reconciliation`, `GET /reconciliation/{job_id}`, `GET /reconciliation/{job_id}/results`.
- Job creation service: organization-scoped resource loading, dataset pair check, mapping compatibility check, config/dataset snapshot construction with schema version, queued job + audit in one transaction, `202` with `Location`.
- `app/worker/queue.py`, `app/worker/runner.py`, `app/worker.py`: poll loop, due-only claim of `queued` jobs (`next_attempt_at <= now`) with `SELECT … FOR UPDATE SKIP LOCKED`, attempt counter and running `reconciliation_attempts` row, lease heartbeat, stale-job recovery with `failed_transient` closure and retry scheduling, permanent-versus-transient failure classification, bounded exponential backoff (at most 3 automatic retries), graceful shutdown, worker identifier, ownership-plus-attempt-guarded single-transaction finalization of results/details/exceptions/initial history/job counts/attempt closure/completed audit, terminal failure marking, retry/failure audit rows, batch inserts.
- Results query service: classification filter, key search with escaped `LIKE`, allowlisted sort, pagination, batched detail + exception fetch (no N+1), `409 results_not_ready`.
- Worker reads snapshots and parses dataset files with the same parser as Phase 6 (re-checking limits), runs `reconcile`, and maps outcomes to database rows.

**Frontend deliverables.**

- P07 Column Mapping: list, read-only detail, create/edit editor with conditional rule controls, reorder, dirty guard, duplicate/delete, guidance datasets and `Suggest pairs` (no auto-save, no auto-key).
- P08 Reconciliation Configuration: async pickers, compatibility panel, ignored-column review, snapshot notice, queued redirect.
- P09 Reconciliation Results: job list with polling, job detail with polling/terminal states, KPI strip, classification filters, expandable result rows and details, snapshots, exception links. The “Generate report” control is added in Phase 10 when its API exists; no dead control is rendered in Phase 8.

**Tests and verification.**

- Mapping valid/invalid matrix: missing/valid keys, non-string keys, duplicate/blank columns, field count 1–50, type-specific options, tolerance bounds/decimals, allowed date directives/length/count, scenario defaults, name uniqueness, update replacement rollback, duplicate, delete.
- Compatibility missing columns per side; dataset pair identical; snapshot excludes no required rule and contains no live foreign-key dependence; editing/deleting mapping after job creation leaves job detail config unchanged; deleting an in-use dataset blocked.
- Job create transaction and audit; `202` response; list/detail filters/sorts/pagination; results only for completed jobs and error before completion.
- Worker: due-only claim ordering (`next_attempt_at`, then ID), concurrent claims with two independent sessions/threads (no duplicate processing), stale recovery closes the attempt as `failed_transient` and schedules backoff retry while retries remain, exponential backoff delays 60/120/240 s with defaults, permanent failure marks the job `failed` immediately with a safe message and no results, transient failure schedules at most 3 retries then fails terminal, unknown errors treated as permanent, failure while finalizing rolls back all result/detail/exception/attempt rows and the job is closed/retried/failed in a fresh guarded transaction, stale owner finalize rejected by status + worker ID + attempt-number guard, one attempt row per `(job_id, attempt_number)`, batched inserts, audit rows (`reconciliation.started`, `reconciliation.retry_scheduled`, `reconciliation.failed`, `reconciliation.completed`) commit with their state transitions, graceful shutdown leaves claims recoverable via stale recovery.
- End-to-end API test using the [04 worked example](04-reconciliation-spec.md#10-worked-example): expected 14 result groups, classifications, counts, success rate, row numbers, detail values/descriptions, 9 exceptions, and initial history rows.
- Results filters/search (including `%`/`_` literal search), sorting allowlist, pagination, batched queries; no `storage_key` in job/results responses.
- Browser acceptance: mapping editor (rules, suggestions, unsaved guard), new reconciliation flow, queued → running → completed states with polling, failed state, classification filters, detail expansion with raw values, snapshot panels, no report control yet, Viewer read-only states.
- Regression: full test suite and browser flows from Phases 4–6.

### 2.10 Phase 9 — Exceptions, Notifications & Dashboard

**Goal.** Turn non-matched results into accountable investigations and provide organization analytics.

**Backend deliverables.**

- Exception endpoints: `GET /exceptions`, `GET /exceptions/{id}`, `PATCH /exceptions/{id}`, `POST /exceptions/{id}/comments`; row-locked transitions, note rules, allowed-transition computation, assignment eligibility, `exception_history` rows, timestamps rules, audit rows, label resolution for assignment history, no delete endpoints.
- `notification_service.py` and email templates: queue/log row per event, SMTP send only when enabled, `skipped` when disabled, `sent` only after server acceptance, `failed` with safe error; events: `exception_assigned`, `reconciliation_completed`, `reconciliation_failed`; dispatch occurs after commit and never changes the business outcome.
- `dashboard_service.py` and `GET /dashboard` implementing section 11 of [05-api-blueprint.md](05-api-blueprint.md): all-time summary, zero-filled UTC trend, exception distribution, recent jobs, recent activity; parameter validation.
- Worker maintenance task: delete expired `revoked_tokens` and rate-limit windows older than 24 hours, on a configurable cadence, with safe logging.

**Frontend deliverables.**

- P10 Exception Management: inbox with all filters/search/sort/pagination; case detail with evidence table, Comments/History tabs, composer, workflow panel (assignee async picker, allowed transitions, adaptive note rule, combined PATCH), conflict refresh, read-only Viewer experience.
- P03 Dashboard: period/scenario controls, all-time KPI cards and classification ledger, three Chart.js visualizations with accessible data tables, recent jobs, recent activity, methodology disclosure, empty/loading/error states.
- Authenticated default route becomes `#/dashboard`. Dashboard links to exceptions use valid filters (`job_id`, categories) and respect role visibility.

**Tests and verification.**

- Exception creation already covered in Phase 8 counts; explicit test that every non-matched classification category maps correctly and matched creates none.
- Full transition matrix including every invalid pair and same→same; note required for resolved/closed/reopened (missing, whitespace-only, too long rejected; stored trimmed), optional for in_progress; combined assignment+status applies in history order; timestamps set/cleared exactly; available transitions match; concurrent PATCH race locks row so one transition succeeds and the other gets `409 invalid_status_transition`.
- Assignee eligibility (active administrator/analyst only; viewer, inactive, non-member, foreign-org user, nonexistent user all `422 invalid_assignee`); unassign; no-op assignment; comment create/history/audit and immutability.
- Notification tests: SMTP disabled → `skipped`; mocked SMTP success → `sent` with provider message ID and `sent_at`; mock failure → `failed`, assignment still committed; template payload safe and link uses `APP_PUBLIC_URL`; assignment log created; job completion/failure logs created once per terminal job (retries do not duplicate logs).
- Dashboard formula tests on seeded multi-org data: all-time summary unaffected by `days`/`scenario`; only completed jobs in totals; zero-filled trend with exact date count; day-boundary UTC; scenario filter applies only to trend/distribution/recent jobs; recent activity unfiltered and window-limited; open/resolved status groupings; success rate null vs `0.00`; validation of `days` 7–365; cross-org isolation.
- Worker cleanup tests for expired rows.
- Browser acceptance: dashboard KPI/chart/table equivalence, filter changes, empty state, theme chart relabel/rebuild, recent links; exception inbox filters, case workflow, comments, history, conflicts, error messages, 360 px and keyboard/screen-reader pass.
- Regression: full suite and earlier browser flows.

### 2.11 Phase 10 — Reports & Audit Logs

**Goal.** Complete the evidence loop with downloadable reports generated only from stored results, and finish the audit explorer.

**Backend deliverables.**

- Report endpoints: `POST /reports` (rate-limited), `GET /reports`, `GET /reports/{id}`, `GET /reports/{id}/download`.
- `report_service.py` data gathering from job snapshots/results/details/exceptions/comments; deterministic ordering; never calls the engine or reads dataset files; report file naming; atomic storage; failed report row handling; audit actions.
- `app/reporting/`: `sanitization.py` (formula-leading cells prefixed with `'`), `excel.py` (openpyxl; sheets Summary, Results, Details, Exceptions, Configuration), `csv_export.py` (flattened row-per-detail with summary columns; one row for results without details; UTF-8 with safe text), `pdf.py` (ReportLab; summary, configuration overview, exception detail table capped at `REPORT_PDF_MAX_DETAIL_ROWS` with explicit truncation notice and stored `row_limit_applied`), `generator.py` dispatch.
- Audit query endpoint `GET /audit-logs` with role/scope rules, filters, sort allowlist, pagination, metadata and actor/organization resolution; verify every catalog action is emitted somewhere in the test suite.

**Frontend deliverables.**

- P11 Report Management: filterable library, report details dialog, truncation/failed-state messaging, generate dialog with completed-job picker and format cards, download helper, error handling.
- P13 Audit Logs: organization/platform scope controls for permitted roles, full filter bar, expandable row details/metadata, pagination and empty/error states.
- Add the “Generate report” dropdown and generated-report banner/link to P09 job detail; wire report links on Dashboard? Dashboard recent activity stays read-only; report library linked from job detail and navigation only.
- All 14 pages and every route in [05-ui-blueprint.md](05-ui-blueprint.md) are now reachable through role-appropriate navigation.

**Tests and verification.**

- Report generation from a completed job after deleting/renaming source dataset files on disk (job completed already) to prove no source dependency and no re-run of reconciliation; structure checks with openpyxl/CSV parsing/PDF text extraction for all required metadata, counts, configuration, exception rows, and comments/history where specified.
- XLSX sheet names and contents; CSV flattened header/row rules including no-detail results; PDF cap: a job exceeding the cap produces exactly the cap of detail lines plus an explicit truncation notice and `row_limit_applied = cap`; a smaller job has `row_limit_applied = null` and no notice.
- Formula-injection tests for values beginning with `=`, `+`, `-`, `@`, tab, carriage return in every untrusted text field across XLSX and CSV exports, including names, keys, values, and descriptions.
- Failure injection in generator/storage asserts `failed` report row, safe error, audit `report.generation_failed`, no leftover file, API `500 report_generation_failed`.
- Download tests: headers, exact bytes/sha, audit `report.downloaded`, Viewer allowed, foreign org `404`, failed row `409`, missing file `410` plus `report.download_failed`, all roles org-scoped for Super Admin.
- Report library filters (including job status, format, status, date, job), sorting, pagination, audit; `409 report_requires_completed_job` for non-completed job.
- Audit tests: every catalog action emitted at least once by the scenarios; non-admin roles `403`; Administrator never sees other org or platform rows (`scope=all`/`organization_id` → `403 forbidden_query_parameter`); Super Admin scope and org filter; filters, escaping, pagination; metadata never contains secrets/tokens/passwords.
- Browser acceptance: reports library/generate/download/failed/truncated states; audit explorer filters, scope switching, metadata expansion, RBAC-visible nav; job-detail generate banner/download; all 14 routes smoke-tested with all four effective roles as relevant.
- Regression: full automated suite and browser flows from earlier phases.

### 2.12 Phase 11 — Test Hardening, Security & Performance

**Goal.** Prove the whole system, find and fix defects, and produce measured evidence. No new product features; fixes only, with doc amendments if behavior must change.

**Deliverables.**

- Filled traceability verification report (every row in section 5 mapped to concrete passing tests or browser checks).
- Security verification checklist/report: authorization matrix across all endpoints and roles; cross-tenant matrix for every resource family and list/detail/mutation/download/assignment/filter; CSRF/cookie/token/revocation cases; rate-limit limits; CSP/header verification through Nginx; error/log redaction; upload abuse cases; XSS payload fixtures through all rendered fields; CSV formula injection; path traversal; direct file URL unreachability; OpenAPI disabled in production config; storage inspection for tokens in browser storage.
- Accessibility and responsive verification: keyboard-only passes, focus order, modal focus traps, screen-reader smoke checks, contrast of all token pairs both themes, 360 px layout and 200% zoom, reduced motion, charts with data tables.
- Cross-browser acceptance run on current Chrome, Edge, Firefox, and Safari (versions and any environment constraints recorded). Playwright is not required for v1; browser acceptance evidence is recorded as checklists and screenshots where useful.
- Performance measurements with reproducible scripts/data on a documented machine/container profile: engine and end-to-end durations for 10,000-row and 100,000-row datasets against the targets; standard API p95 at 50,000 stored results; dashboard response time with 200 jobs and 50,000 exceptions. Results are recorded; indexes/queries are tuned if targets are missed, and re-measured.
- Coverage report and defect log (open issues classified; no open Severity 1/2 defects at exit).

**Exit gate.**

- Single-command automated suite passes from a clean test database; coverage thresholds in section 4.3 met; engine tests and all traceability rows pass.
- Security checklist has no unresolved critical/high issue; accessibility checks pass for target flows; performance targets from NFR-PERF-02/03 are met or have a documented, user-approved remediation plan before Phase 12.
- Frontend static checks pass (syntax, no unsafe injection patterns, no third-party URLs, vendor licenses, no tokens in storage code).
- Regression run includes every previous phase and all 14 pages.

### 2.13 Phase 12 — Deployment, Documentation & Final Handoff

**Goal.** Make the system runnable by someone who has never seen the repository and deliver the final documentation.

**Deliverables.**

- `backend/Dockerfile` (API/migrate/worker share the image with different commands, non-root user where supported), `frontend/Dockerfile` (Nginx serving static files and proxying `/api`), `.dockerignore` files.
- `docker-compose.yml`: `db` (MySQL 8.4 LTS, UTC, healthcheck, named volume), `migrate` (one-shot `alembic upgrade head`; api/worker wait for successful completion), `api` (Uvicorn, internal only), `worker`, `web` (Nginx, published `WEB_PORT`), shared `datasync_files` volume, env wiring, restart policies, no auto-migrations from API/worker.
- `deploy/nginx/nginx.conf` and `default.conf`: static serving with no-cache HTML, proxy `/api/`, `/health`, `/ready`, body size for uploads, timeouts, security headers/CSP/HSTS notes, server tokens off, JSON errors for `/api/`.
- Final `.env.example`: every variable with placeholders/no real secrets, grouped comments, production guidance. No real `.env` committed.
- Root `README.md`: product overview, architecture diagrams (rendered from Mermaid), feature list mapped to pages, screenshots of real seeded demo data, prerequisites, quick start with Compose, local development setup (backend + static frontend), environment variable reference, initial Super Admin bootstrap, migrations, test commands, API overview and docs access, backup/restore procedures for MySQL and file volume, deployment/TLS/proxy notes, troubleshooting, security notes, limitations, future improvements, and links to `docs/phase-01/` and other docs.
- `docs/screenshots/`: real screenshots captured from the running application (authentication, dashboard, datasets, mapping editor, reconciliation results, exception detail, reports, audit logs, light/dark/mobile examples as appropriate). No mockups presented as screenshots.
- Backup/restore verification: `mysqldump --single-transaction` and file-volume backup steps exercised; restore checked against a fresh environment.

**Exit gate — clean-room verification.**

1. From a fresh checkout with only Docker and an `.env` created from `.env.example`, `docker compose up --build -d` builds and starts all services; `migrate` exits successfully; `api` and `db` become healthy; `web` serves the app.
2. Bootstrap a Super Admin, register an organization, upload the sample CSV and XLSX fixtures, create a mapping, run a reconciliation, confirm results/classification counts, resolve an exception with history, generate and download XLSX/CSV/PDF reports, and view audit logs.
3. Restart containers (`docker compose restart` or down/up without deleting volumes); data, files, and reports persist.
4. Automated test suite passes against the documented test database; Phase 11 reports remain accurate.
5. README quick-start steps are followed literally by a clean-room run; any missing step is fixed before handoff.
6. Final handoff reports verified scope, files, run instructions, test results, known limitations, and asks for final approval. No claim is made beyond what was executed.

---

## 3. Test strategy

### 3.1 Test layers and environments

| Layer | Tooling | Environment | What it proves |
|---|---|---|---|
| Documentation and static checks | Python validation scripts, JavaScript syntax check, grep/static rules | Repository only | Contracts are consistent; no CDN, inline script, unsafe DOM sink, or secret is present. |
| Pure unit tests | Pytest | No database, no network | Normalization, parsers, reconciliation engine, security primitives, rate-limit key derivation, formatting helpers. |
| Database integration tests | Pytest + SQLAlchemy + MySQL 8.4 | Dedicated MySQL test schema (`TEST_DATABASE_URL`) | Constraints, transactions, locking, indexes, cascade/delete rules, migrations, tenant filters, worker concurrency. |
| API tests | Pytest + FastAPI `TestClient` | Test app + MySQL test schema; SMTP mocked; fake clock where time matters | HTTP status, envelopes, RBAC, tenant isolation, CSRF/cookies/Bearer, uploads, downloads, audit rows, rate limits. |
| Worker tests | Pytest with real sessions and threads/processes | MySQL test schema, temporary storage root | Claiming, crash/stale recovery, attempt limits, ownership-guarded atomic finalization, cleanup tasks. |
| Browser acceptance | Manual checklist executed in real browsers; screenshots where useful | Running API + worker + static frontend (or Compose stack from Phase 12) | The 14 pages, role visibility, empty/loading/error/stale states, polling, downloads, themes, keyboard, responsive layouts. |
| Performance measurements | Repeatable scripts and fixed datasets | Documented container/machine profile | NFR-PERF-02 and NFR-PERF-03 targets; regression comparison between runs. |

**Isolation rules.**

- Every automated test uses the dedicated test database. A session-scoped fixture applies migrations once; each test runs inside a transaction or truncates tables in FK-safe order so tests are order-independent.
- File tests use a temporary storage root per test; no test writes to the real upload or report directories.
- Time-dependent tests inject a UTC clock into token, rate-limit, stale-job, and dashboard code. They do not sleep for minutes or depend on the host time zone.
- SMTP is never contacted by tests; it is dependency-injected and mocked. Tests assert that no `sent` row exists when the mock is disabled or raises.
- Randomized engine tests use fixed seeds recorded in failure output so failures are reproducible.
- A test that requires an unavailable optional tool (for example a non-installed browser) is reported as not executed with the reason; it is never counted as passed.

### 3.2 Test group catalog

Traceability in section 5 refers to these group codes. Each group is implemented in the phase shown and re-run in later regression passes.

| Code | Phase | Scope and key assertions |
|---|---|---|
| T2-SCHEMA | 2 | `alembic upgrade head`, downgrade, re-upgrade; no autogenerate drift; 19 tables, column types and nullability; CHECK constraints including job retry accounting/due-time and attempt lifecycle; unique keys including multiple `NULL` `record_key_hash` and `(job_id, attempt_number)`; FK delete rules; UTC `DATETIME(6)` round-trip; index presence. |
| T3-FOUND | 3 | `/health` and `/ready` success/failure; settings validation including production secret refusal and every limit bound; error envelope for app/validation/HTTP/500 with request ID; JSON log fields and redaction; JWT/CSRF/password/rate-limit primitives; vendor files/licenses and no CDN URLs. |
| T4-AUTH-REG | 4 | Registration transaction (user + organization + Administrator membership + audit); rollback on failure; role/system_role rejection; email trim/lowercase/unique including case variants; password policy and Argon2id hash; audit without secrets; `GET /auth/me` shape. |
| T4-AUTH-LOGIN | 4 | Login success/failure with generic `401 invalid_credentials`; dummy hash on unknown email; access/CSRF cookie names, flags and paths; `POST /auth/token` returns Bearer without cookies; Origin rejection; login/token rate limits and `Retry-After`; audit rows for login success/failure and rate-limit rejection. |
| T4-AUTH-SESSION | 4 | JWT claims, expiry, tampering, issuer/audience and algorithm checks; Bearer precedence over cookie; CSRF required for unsafe cookie requests and exempt for Bearer; logout revokes `jti` until expiry and is idempotent; logout clears cookies; profile update; password change verifies current password, increments `token_version`, invalidates cookie and Bearer sessions, clears cookies; inactive user rejection; per-user password-change rate limit. |
| T4-AUTH-CLI | 4 | Bootstrap CLI creates a Super Admin and promotes an existing user; validates password policy and email; interactive hidden prompt and non-interactive test path; password never echoed, logged, or written to shell history by the command itself. |
| T4-UI-AUTH | 4 | Browser P01, P02, P14: login/register flows and error mapping; policy checklist; expired/password-changed redirects; logout; profile save; password change and forced re-login; theme System/Light/Dark persistence and OS listener; 401 redirect; 360 px layout and keyboard pass; no tokens in storage. |
| T5-ORG | 5 | Organization list visibility (membership vs all for Super Admin); Super Admin or Administrator-in-at-least-one-org creates; creator becomes Administrator; slug generation and collisions; view/edit profile by role; foreign org `404`; org header missing/malformed/forbidden cases; audit rows; organization-scoped writes fail without transaction. |
| T5-MEMBER | 5 | Member directory visibility; add existing active user by email (success, unknown `404`, already member `409`, inactive rejected); role change; removal; last-Administrator protection on demote/remove; active assigned exceptions block removal and demotion to Viewer; removed member loses access on next request while history/audit remain; audit rows. |
| T5-USER | 5 | Super Admin-only user list; filter/sort/pagination; name/role/status updates; last active Super Admin protection; self-deactivation block; self-demotion allowed only when another active Super Admin exists; deactivation increments `token_version` and invalidates sessions; reactivation; audit rows; non-Super-Admin `403`. |
| T5-UI-WORKSPACE | 5 | Browser P04 and P12: organization list/create/detail/profile edit; member add/change/remove dialogs and all `409` messages; organization switcher selection, persistence, reload and role-aware navigation; Super Admin user management; Viewer/Analyst read-only states; focus/keyboard checks. |
| T6-INGEST | 6 | Valid CSV (UTF-8, BOM, quoted/multiline cells, leading zeros) and XLSX (first sheet, cached formula values, typed-cell canonical text) uploads; streamed byte count and SHA-256; stored filename is a UUID, not the client filename; dataset and column rows; limits at boundary; upload rate limit; audit `dataset.uploaded`. |
| T6-UPLOAD-REJECT | 6 | Reject bad extension, spoofed extension/magic bytes, invalid UTF-8, malformed CSV rows, zero data rows, blank/duplicate headers, invalid XLSX, macro-enabled workbook, zip-bomb/uncompressed limit, row/column/cell/size limits; each returns `422 dataset_validation_failed` or `413 payload_too_large`, leaves no row/file/temp file, and writes `dataset.upload_rejected`. |
| T6-PROFILE | 6 | Inferred types, empty/distinct counts, type profile and samples; mixed-type and empty-column warnings; exact duplicate groups/count/samples; raw preview pagination (default 25, max 100); dataset list filters/search/sort/pagination; detail metadata; search escaping; no `storage_key` in responses. |
| T6-DELETE | 6 | Rename/description by role and audit; delete unreferenced dataset removes file and row; referenced dataset returns `409 dataset_in_use` with no deletion; storage-key containment rejects traversal; missing file after delete logged safely; path never appears in API errors. |
| T6-UI-DATASETS | 6 | Browser P05 and P06: dropzone and file selection; XHR progress and validating state; validation-failure summary; detail metadata, validation summary, column profile, preview; rename dialog; delete confirm and in-use conflict; Viewer read-only; 360 px table scrolling. |
| T7-ENGINE-VECTORS | 7 | Every vector ENG-01..ENG-35; worked example exact counts, keys, hashes, row numbers, detail rows, descriptions, and success rate; composite keys; whitespace/case equivalence classes; numeric syntax/tolerance/precision boundaries; date formats, leap days, time zones, fractional seconds; booleans; required/empty matrix; all precedence conflicts; `unprocessed` injection; empty inputs; config errors. |
| T7-ENGINE-PROP | 7 | Seeded randomized properties for row accounting, unique valid key groups, classification precedence, invariants, deterministic repeated output, and input immutability; import test proves the engine imports no FastAPI, SQLAlchemy, pandas, filesystem, network, or settings. |
| T7-ENGINE-BENCH | 7 | Benchmarks for 10,000 and 100,000 generated rows recording engine duration and peak memory; not part of the default pass/fail test run unless explicitly invoked. |
| T8-MAPPING | 8 | Mapping create/list/detail/update/duplicate/delete; scenario defaults; name uniqueness per organization; 1–50 fields; key required/string/composite order; no duplicate A or B columns; blank columns; type-specific option rejection; tolerance bounds/decimals; date format count/length/directives; replacement rollback on validation failure; snapshot independence after edit/delete; audit rows. |
| T8-JOB | 8 | Job create role, same-org resources, identical datasets `422 dataset_pair_invalid`, missing columns `422 mapping_incompatible`; config/dataset snapshots complete and no `storage_key` in responses; queued row + audit in one transaction; `202` + `Location`; job list filters/sort/pagination; detail counts/rate; results `409 results_not_ready` before terminal completion; classification/search (literal `%`/`_`)/allowlisted sort/pagination; batched detail and exception fetch. |
| T8-WORKER | 8 | Two sessions/threads claim distinct due jobs with `SKIP LOCKED`; FIFO claim by `next_attempt_at` then ID; permanent failure is terminal immediately; transient failure schedules backoff retry while `retry_count < 3`, job returns to `queued`; retry delays follow base × 2^(n−1) (60/120/240 s defaults); exhaustion at 3 retries makes the job terminal; unknown errors are permanent; stale `running` lease recovered as `failed_transient`, attempt closed, and retry or terminal failure applied; every claim inserts one running attempt with a unique `(job_id, attempt_number)`; failure during finalization rolls back all result/detail/exception/attempt rows and applies retry/failure in a fresh guarded transaction; reclaimed owner finalize rejected by status + worker ID + attempt-number guard; no duplicate results on retry; audit rows (`started`, `retry_scheduled`, `failed`, `completed`) commit in the same transaction as their state transition; graceful shutdown leaves claims recoverable. |
| T8-E2E | 8 | API upload → mapping → job → worker → results for the worked example: 14 result groups, classification counts, success rate, row numbers, detail values/descriptions, 9 exceptions and 9 initial history rows; dataset files and stored raw values unchanged. |
| T8-UI-MAPPING | 8 | Browser P07: list, read-only detail, create/edit; conditional tolerance and date-format controls; reorder/remove; dirty guard; guidance datalists and `Suggest pairs` (no auto-save/auto-key); duplicate/delete; server error mapping; Viewer has no mutation controls. |
| T8-UI-RECON | 8 | Browser P08 and P09: async pickers; compatibility callout and blocking; review panel and ignored columns; queued redirect; job list and detail polling transitions; queued/running/failed/completed states; classification filters; expandable details with raw values; snapshot panels; Viewer read-only; no report control before Phase 10. |
| T9-EXC-TRANS | 9 | Full transition matrix including same→same and every forbidden case; required note for resolve/close/reopen (missing/whitespace/too long rejected, stored trimmed); optional in-progress note; combined assign+status PATCH and history order; `resolved_at`/`closed_at` set/clear rules; available transitions; concurrent PATCH row lock yields one success and one `409 invalid_status_transition`; audit and history rows in the same transaction. |
| T9-EXC-ASSIGN | 9 | Assignee eligibility (active administrator/analyst member only; viewer, inactive, non-member, foreign-org, unknown rejected `422 invalid_assignee`); unassign; no-op assignment; comments 1–4,000 trimmed/non-empty, chronological list, immutable, audited; exception list filters/search (including numeric ID and escaped key)/sort/pagination; detail shape; no delete endpoints; matched results never create exceptions. |
| T9-NOTIF | 9 | SMTP disabled → `skipped`; mocked SMTP success → `sent` with provider ID and `sent_at`; mocked failure → `failed` with safe error and business mutation still committed; no notification row is left `queued` after the dispatch call returns; assignment log per actual assignee change; job completion/failure logs once per terminal job (reclaim retries do not duplicate); templates escape content and link uses `APP_PUBLIC_URL`; no secrets in payload or logs. |
| T9-DASH | 9 | All-time summary unaffected by `days`/`scenario`; only completed jobs in totals; `total_records_processed = sum(rows_a + rows_b)`; union classification counts; null vs `0.00` success rate; open/resolved status grouping; zero-filled UTC trend with exact day count and scenario filter; exception distribution categories; recent jobs window/scenario; recent activity window/unfiltered; `days` 7–365 and enum validation; cross-org isolation; audit/service not used to fake stats. |
| T9-WORKER-MAINT | 9 | Worker maintenance deletes only expired `revoked_tokens` and rate-limit windows older than 24 hours, respects cadence, logs counts safely, and does not delete active rows. |
| T9-UI-EXC | 9 | Browser P10: inbox filters/search/sort/pagination; unassigned-only disables assignee picker; case detail evidence; Comments/History tabs with keyboard arrows; composer; assignee picker eligibility; adaptive note label/required validation; transitions; `409` auto-refresh; Viewer read-only; focus behavior. |
| T9-UI-DASH | 9 | Browser P03: period and scenario filters in URL; all-time KPI and classification ledger; three Chart.js cards, legends and “View data table” equivalence; theme rebuild; empty/loading/error/stale states; links to filtered exceptions and audit; methodology disclosure; dashboard becomes authenticated default route. |
| T10-REPORT-GEN | 10 | Report generated only from stored snapshots/results/details/exceptions; succeeds after source files are removed/renamed and after mapping edits; engine is not called; metadata, classification counts, success rate, configuration, datasets, exception evidence, and comments where required are present; atomic report row/file creation; rate-limit-before-work; audit rows. |
| T10-REPORT-FORMAT | 10 | XLSX opens with openpyxl and has Summary, Results, Details, Exceptions, Configuration; CSV parses with exact header and one row per detail plus one row for detail-less results; PDF text contains summary/configuration and cap; `row_limit_applied` and explicit truncation notice at cap, null/no notice below cap; formula-leading values across all untrusted text fields are prefixed with `'` in XLSX and CSV. |
| T10-REPORT-API | 10 | `POST /reports` role, completed-job check `409`, format validation, `201`; list filters/sort/pagination and no cross-org query; detail/download `404` outside active org even for Super Admin; failed download `409 report_not_available`; missing file `410 report_file_missing` plus `report.download_failed`; success headers, exact bytes/sha, audit `report.downloaded`; all roles including Viewer and Super Admin in active org; rate-limit; failure injection yields `500 report_generation_failed`, `failed` row, safe audit, no partial file. |
| T10-AUDIT | 10 | Every action in the audit catalog is emitted at least once; append-only with no update/delete endpoints; Administrator sees active organization only and gets `403 forbidden_query_parameter` for `scope=all`/`organization_id`; Super Admin scope and org filtering; filter/sort/pagination and search escaping; actor/organization resolution; metadata never contains passwords, tokens, CSRF values, or file contents; audit committed with mutations; auth failure/rate-limit rows written independently. |
| T10-UI-REPORT-AUDIT | 10 | Browser P11 and P13 plus P09 Generate report: library filters; generate dialog job picker/format cards; synchronous generation, success banner, failure inline error and failed row; no auto-download; download helper and 409/410 handling; truncation warning; details dialog; audit scope switch, filters, metadata disclosure; all 14 pages/route guards smoke-tested under relevant roles. |
| T11-SEC-MATRIX | 11 | Every endpoint × role × organization scope: unauthenticated, inactive, non-member, member role, Super Admin, foreign ID, body ID reference, list filter, mutation, download, assignment, and org-management path. Cross-tenant IDs never reveal existence or contents. Endpoint precedence and `X-Organization-Id` behavior verified. No unexpected shared-resource leakage. |
| T11-SEC-ABUSE | 11 | CSRF missing/mismatch/cross-session; Origin/host checks; cookie flags; JWT tamper/alg-none/expired/wrong aud/iss; XSS payloads through every rendered field; CSP/header verification through Nginx; raw SQL attempts via sort/filter/search; upload traversal/spoof/zip bomb; direct file URL probes; GraphQL not present; OpenAPI disabled in production; logs/errors/audit redaction; rate-limit matrix; browser storage inspection for tokens; `innerHTML`/`eval`/inline-handler static scan. |
| T11-A11Y | 11 | Keyboard-only pass for every workflow; skip link; heading order and landmarks; visible focus; modal focus trap and restoration; route focus; labelled forms and error association; live regions; status icons/text; chart data tables; contrast of both theme token sets; forced-colors smoke; 200% zoom; `prefers-reduced-motion`; screen-reader smoke (NVDA or VoiceOver). |
| T11-BROWSER | 11 | Current Chrome, Edge, Firefox, and Safari on the recorded OS versions; widths 360, 576, 768, 992, 1200, 1440, 1920 px; no document-level horizontal scroll; tables scroll in their region; touch targets; dialogs on narrow screens; all 14 pages and core flows; theme switching. |
| T11-PERF | 11 | Measured 10,000- and 100,000-row job timing on the documented profile against NFR-PERF-02; p95 list/detail at 50,000 results and dashboard p95 at 200 jobs/50,000 exceptions against NFR-PERF-03; EXPLAIN checks for hot queries and index use; rerun after any tuning. |
| T11-REGRESSION | 11 | Single-command full backend suite on a clean MySQL test schema; coverage thresholds; all engine tests; static frontend checks; traceability matrix filled with concrete passing test/browser references; no open Severity 1/2 defects. |
| T12-DEPLOY | 12 | Clean checkout + `.env` from example + `docker compose up --build -d`; build, `migrate` completion, health checks, Nginx routing and security headers, API docs disabled by production config, non-root where supported, pinned dependencies, `.dockerignore`, no secret committed, no auto-migrate in API/worker. |
| T12-PERSIST | 12 | Clean-room functional walkthrough from README; restart without deleting volumes preserves MySQL rows, uploads, reports; `mysqldump --single-transaction` and volume backup/restore verified into a fresh environment. |
| T12-DOCS | 12 | README instructions followed literally in clean room; real screenshots captured from the running app and linked; environment reference matches `.env.example` and `Settings`; diagrams render; test commands and API overview accurate; known limitations stated. |

### 3.3 Deterministic engine testing

- The worked example in [04-reconciliation-spec.md](04-reconciliation-spec.md#10-worked-example) is a golden test in Phase 7 and again through the API/worker in Phase 8. Assertions compare every result group, detail row, count, key display/hash, row number, and success rate — not just aggregate counts.
- Equivalence-class tests for normalization cover leading/trailing whitespace, internal whitespace runs, tabs/newlines treated per the spec, case folding, empty vs whitespace-only, and preservation of leading zeros.
- Numeric tests cover signs, decimals without integer/fraction digits, exponent notation, 64-character boundary, Decimal precision, inclusive tolerance boundaries, negative tolerance rejection, and no binary-float behavior.
- Date tests cover custom formats tried in order, ISO and built-in fallbacks, invalid dates, leap day, timezone offsets, fractional seconds, and comparison at the spec's defined granularity.
- Property tests use fixed seeds. On failure, the seed and minimal failing input description are printed.
- The import-isolation test uses AST or import inspection in a subprocess so accidental transitive imports of FastAPI, SQLAlchemy, pandas, filesystem, or settings fail Phase 7.

### 3.4 Concurrency and failure testing

- Claim tests use real MySQL connections. Two threads/sessions call the claim function; distinct jobs are returned, and neither blocks indefinitely on the other's lock.
- Stale recovery tests update `heartbeat_at`/`started_at` via a controlled clock; no multi-minute sleeps occur.
- Finalization tests inject failures after result inserts, before job status update, and on audit insert; assertions prove the whole transaction rolls back. A separate failure-marking transaction then sets `failed`.
- A reclaimed worker's late finalize uses the stale `worker_id`/attempt token and is rejected, leaving the winning worker's rows intact.
- Exception PATCH races run two transactions against the same row; the second observes the new status and returns `409 invalid_status_transition`.
- Report failure injection simulates a generator exception and a storage move failure; both result in a `failed` report row and no partial file.

### 3.5 API, authorization, and tenant tests

- An endpoint inventory test compares registered `/api/v1` routes with the endpoint matrix in [05-api-blueprint.md](05-api-blueprint.md); any undocumented route fails Phase 11 unless the blueprint is amended.
- Role tests are parameterized from the permission matrix. Viewer receives `403` on every mutating endpoint and never sees mutation controls in browser checks.
- Cross-tenant tests create two organizations with identical-looking IDs/data and try foreign IDs in paths, request bodies, filters, assignee fields, job creation dataset/mapping references, and report downloads. Responses are `404` or documented `403`/`422` without leaking existence or data.
- Rate-limit tests cover the boundary just below, at, and above each bucket, `Retry-After`, independence by bucket key, HMAC hashing (raw email/IP not stored), audit of rejections, and cleanup.
- Every success and failure response is validated against the error envelope and stable code catalog.

### 3.6 Reports verification

- XLSX: load with `openpyxl`, assert sheet names, headers, counts, frozen panes/filters if implemented, and cell values/types. Check that formula-leading strings are stored as text starting with `'`.
- CSV: parse with Python `csv.reader`, assert exact header, row counts, flattened summary values, no-detail result rows, UTF-8 handling, and apostrophe prefixing.
- PDF: extract text with the chosen PDF text library (added in Phase 10 with the pinned dependency) or inspect with `pypdf`; assert required labels, summary values, truncation notice presence/absence, and the cap. If text extraction proves unreliable with ReportLab output, a documented parser plugin is used; visual inspection is supplementary, not a substitute for assertions.
- Golden fixtures are generated in tests from stored database rows, not from source dataset files, so deleting source files before generation is a valid test.

### 3.7 Performance and capacity evidence

- Engine benchmark (Phase 7) and full-stack benchmark (Phase 11) use generated but realistic rows: mixed string/number/date/boolean fields, single and composite keys, duplicates, missing records, mismatches, and invalid values.
- Benchmark output records machine/container limits, row counts, wall time, peak memory (where measurable), and commit hash of the code tested.
- If a target is missed, indexes or batch sizes are tuned, tests re-run, and both before/after numbers are reported. A missed target is never described as met without a recorded rerun or an approved remediation plan.

---

## 4. Definition of done and coverage gates

### 4.1 Definition of done for every phase

A phase is complete only when all of the following are true:

1. **Scope delivered.** Every deliverable listed for the phase exists and works; no placeholder-only endpoint, fake data view, or TODO-backed behavior is counted.
2. **Contracts honored.** Implementation matches the requirement IDs, API/UI blueprint, data model, and reconciliation spec, or an approved amendment exists in `docs/decisions.md`.
3. **Automated checks executed.** New and affected tests were run in the reported environment. The hand-off gives exact commands and actual pass/fail counts.
4. **Regression evidence.** Earlier backend suites and affected browser flows were re-run; any failure is fixed or explicitly reported as blocking.
5. **Security and tenant impact checked.** New endpoints/entities have authorization, tenant scoping, audit, validation, and rate-limit behavior where applicable.
6. **Frontend quality.** New pages have all states (loading/empty/error/stale), keyboard/focus behavior, light/dark tokens, and no unsafe DOM injection; responsive check at 360 px and desktop.
7. **Migrations.** Any schema change has an Alembic migration that upgrades, downgrades, and matches models without drift.
8. **Documentation.** Files and purposes are listed; environment variables and commands are updated where changed; known limitations are stated honestly.
9. **No unexplained failures.** Warnings, skips, and non-executed checks are disclosed with reasons.

### 4.2 Hand-off format

Each phase hand-off uses this order:

1. What was developed (mapped to phase deliverables).
2. Files added/changed and purpose.
3. How to run or review it (exact commands, required services/env).
4. Test cases and actual results (groups from section 3.2, commands, counts).
5. Regression checks for earlier phases.
6. Known limitations, defects, or deviations.
7. Explicit request for user approval before the next phase.

### 4.3 Coverage and quality thresholds

- **Reconciliation engine (`app/engine/`):** at least 95% line coverage and 95% branch coverage; all ENG vectors, worked example, invariants, and property tests pass.
- **Security and core primitives (`app/core/security.py`, rate limiting, settings, error handling):** at least 90% line coverage with the invalid/expiry/tamper branches explicitly tested.
- **Backend overall:** at least 85% line coverage measured on `app/` excluding Alembic migration scripts and trivial module import boilerplate (exclusions listed explicitly in test config); no critical service or router below 80% line coverage without a recorded justification.
- **Database and worker:** real MySQL tests cover every constraint/transaction/locking behavior claimed in [03-data-model.md](03-data-model.md) and Phase 8; mocks are not accepted as proof of MySQL locking semantics.
- **Frontend:** no numeric coverage target because there is no build/unit-test framework. Gates are: JavaScript syntax check, static security/no-CDN scan, all pages present, role-based route guard checks, and browser acceptance of every page and required state on the T11 checklists.
- **Open defects:** zero open Severity 1 (security/data loss/tenant leak) or Severity 2 (core workflow broken) defects at Phase 11 exit; lower-severity issues are listed with impact and workaround.
- **Traceability:** every requirement ID in [01-requirements.md](01-requirements.md) has at least one mapped test group in section 5, and by Phase 11 each row names concrete test files/results.

## 5. Traceability matrix

Every requirement ID in [01-requirements.md](01-requirements.md) appears exactly once below, mapped to the planned test groups from section 3.2. “Phase” is the phase where the primary automated or browser checks are first executed; all later regression runs repeat them. Group codes cover the detailed assertions listed in section 3.2, including both success paths and documented error paths. Section 3.2 T11-REGRESSION converts this planned matrix into a result-by-result report naming passing tests before Phase 12.

### 5.1 Authentication and account

| ID | Planned verification groups | Phase |
|---|---|---:|
| AUTH-01 | T4-AUTH-REG, T4-UI-AUTH | 4 |
| AUTH-02 | T4-AUTH-REG | 4 |
| AUTH-03 | T4-AUTH-REG | 4 |
| AUTH-04 | T4-AUTH-REG, T3-FOUND | 4 |
| AUTH-05 | T4-AUTH-LOGIN | 4 |
| AUTH-06 | T4-AUTH-LOGIN | 4 |
| AUTH-07 | T4-AUTH-SESSION | 4 |
| AUTH-08 | T4-AUTH-LOGIN, T4-AUTH-SESSION | 4 |
| AUTH-09 | T4-AUTH-SESSION | 4 |
| AUTH-10 | T4-AUTH-SESSION, T4-AUTH-REG | 4 |
| AUTH-11 | T4-AUTH-SESSION, T4-UI-AUTH | 4 |
| AUTH-12 | T4-AUTH-SESSION, T4-UI-AUTH | 4 |
| AUTH-13 | T4-AUTH-LOGIN, T4-AUTH-SESSION | 4 |
| AUTH-14 | T4-AUTH-REG, T4-AUTH-LOGIN, T4-AUTH-SESSION, T10-AUDIT | 4 |

### 5.2 Organizations and memberships

| ID | Planned verification groups | Phase |
|---|---|---:|
| ORG-01 | T5-ORG | 5 |
| ORG-02 | T5-ORG, T5-UI-WORKSPACE | 5 |
| ORG-03 | T5-ORG | 5 |
| ORG-04 | T5-ORG, T5-MEMBER | 5 |
| ORG-05 | T5-MEMBER | 5 |
| ORG-06 | T5-MEMBER | 5 |
| ORG-07 | T5-MEMBER | 5 |
| ORG-08 | T5-MEMBER | 5 |
| ORG-09 | T5-USER, T5-UI-WORKSPACE | 5 |
| ORG-10 | T5-ORG, T11-SEC-MATRIX | 5 |
| ORG-11 | T5-ORG, T11-SEC-MATRIX | 5 |

### 5.3 Dataset management

| ID | Planned verification groups | Phase |
|---|---|---:|
| DATA-01 | T6-INGEST, T6-UI-DATASETS | 6 |
| DATA-02 | T6-INGEST, T6-UPLOAD-REJECT | 6 |
| DATA-03 | T6-INGEST, T6-UPLOAD-REJECT, T11-SEC-ABUSE | 6 |
| DATA-04 | T6-INGEST, T6-UPLOAD-REJECT | 6 |
| DATA-05 | T6-INGEST, T6-UPLOAD-REJECT | 6 |
| DATA-06 | T6-INGEST, T6-UPLOAD-REJECT, T6-UI-DATASETS | 6 |
| DATA-07 | T6-INGEST | 6 |
| DATA-08 | T6-PROFILE | 6 |
| DATA-09 | T6-PROFILE, T6-UI-DATASETS | 6 |
| DATA-10 | T6-PROFILE, T6-UI-DATASETS | 6 |
| DATA-11 | T6-DELETE, T6-UI-DATASETS | 6 |
| DATA-12 | T6-DELETE, T6-UI-DATASETS | 6 |
| DATA-13 | T6-UPLOAD-REJECT | 6 |
| DATA-14 | T8-UI-RECON, T8-UI-MAPPING | 8 |

### 5.4 Column mappings

| ID | Planned verification groups | Phase |
|---|---|---:|
| MAP-01 | T8-MAPPING | 8 |
| MAP-02 | T8-MAPPING | 8 |
| MAP-03 | T8-MAPPING, T7-ENGINE-VECTORS | 8 |
| MAP-04 | T8-MAPPING, T7-ENGINE-VECTORS | 8 |
| MAP-05 | T8-MAPPING | 8 |
| MAP-06 | T8-MAPPING | 8 |
| MAP-07 | T8-MAPPING, T8-UI-MAPPING | 8 |
| MAP-08 | T8-JOB | 8 |
| MAP-09 | T8-UI-MAPPING | 8 |

### 5.5 Reconciliation jobs and results

| ID | Planned verification groups | Phase |
|---|---|---:|
| REC-01 | T8-JOB | 8 |
| REC-02 | T8-JOB | 8 |
| REC-03 | T8-WORKER, T8-JOB | 8 |
| REC-04 | T8-WORKER | 8 |
| REC-05 | T7-ENGINE-VECTORS, T7-ENGINE-PROP, T8-E2E | 7 |
| REC-06 | T8-WORKER, T8-E2E | 8 |
| REC-07 | T8-WORKER | 8 |
| REC-08 | T8-JOB, T8-UI-RECON | 8 |
| REC-09 | T8-JOB, T8-UI-RECON | 8 |
| REC-10 | T8-JOB, T8-UI-RECON | 8 |
| REC-11 | T8-E2E, T7-ENGINE-VECTORS, T8-UI-RECON | 8 |
| REC-12 | T8-JOB, T8-E2E | 8 |
| REC-13 | T8-JOB, T8-UI-RECON | 8 |
| REC-14 | T7-ENGINE-VECTORS, T8-E2E | 7 |
| REC-15 | T6-DELETE, T8-JOB, T8-E2E | 8 |
| REC-16 | T2-SCHEMA, T8-WORKER, T10-AUDIT | 2 |

### 5.6 Exception management

| ID | Planned verification groups | Phase |
|---|---|---:|
| EXC-01 | T8-E2E, T9-EXC-TRANS | 9 |
| EXC-02 | T9-EXC-TRANS | 9 |
| EXC-03 | T9-EXC-ASSIGN | 9 |
| EXC-04 | T9-EXC-TRANS | 9 |
| EXC-05 | T9-EXC-ASSIGN | 9 |
| EXC-06 | T9-EXC-TRANS, T9-EXC-ASSIGN | 9 |
| EXC-07 | T9-EXC-ASSIGN, T9-UI-EXC | 9 |
| EXC-08 | T9-EXC-ASSIGN, T9-UI-EXC | 9 |
| EXC-09 | T9-EXC-TRANS | 9 |
| EXC-10 | T9-NOTIF | 9 |
| EXC-11 | T9-EXC-ASSIGN, T11-SEC-MATRIX | 9 |

### 5.7 Dashboard and analytics

| ID | Planned verification groups | Phase |
|---|---|---:|
| DASH-01 | T9-DASH | 9 |
| DASH-02 | T9-DASH | 9 |
| DASH-03 | T9-DASH | 9 |
| DASH-04 | T9-DASH | 9 |
| DASH-05 | T9-DASH | 9 |
| DASH-06 | T9-UI-DASH, T11-REGRESSION | 9 |
| DASH-07 | T9-UI-DASH, T11-A11Y | 9 |

### 5.8 Reports

| ID | Planned verification groups | Phase |
|---|---|---:|
| RPT-01 | T10-REPORT-API, T10-UI-REPORT-AUDIT | 10 |
| RPT-02 | T10-REPORT-GEN | 10 |
| RPT-03 | T10-REPORT-GEN, T10-REPORT-FORMAT | 10 |
| RPT-04 | T10-REPORT-FORMAT | 10 |
| RPT-05 | T10-REPORT-FORMAT, T10-UI-REPORT-AUDIT | 10 |
| RPT-06 | T10-REPORT-FORMAT, T11-SEC-ABUSE | 10 |
| RPT-07 | T10-REPORT-GEN, T10-REPORT-API | 10 |
| RPT-08 | T10-REPORT-API, T10-UI-REPORT-AUDIT | 10 |
| RPT-09 | T10-REPORT-API, T10-UI-REPORT-AUDIT | 10 |
| RPT-10 | T10-REPORT-GEN, T10-REPORT-API | 10 |

### 5.9 Audit logs and notifications

| ID | Planned verification groups | Phase |
|---|---|---:|
| AUD-01 | T10-AUDIT, T4-AUTH-LOGIN, T8-WORKER, T9-EXC-TRANS | 4 |
| AUD-02 | T10-AUDIT, T11-SEC-ABUSE | 10 |
| AUD-03 | T10-AUDIT, T11-SEC-MATRIX, T10-UI-REPORT-AUDIT | 10 |
| AUD-04 | T9-NOTIF | 9 |

### 5.10 Security requirements

| ID | Planned verification groups | Phase |
|---|---|---:|
| SEC-01 | T3-FOUND, T4-AUTH-REG, T11-SEC-ABUSE | 4 |
| SEC-02 | T11-SEC-MATRIX | 11 |
| SEC-03 | T8-JOB, T11-SEC-MATRIX, T11-SEC-ABUSE | 8 |
| SEC-04 | T6-INGEST, T6-UPLOAD-REJECT, T11-SEC-ABUSE | 6 |
| SEC-05 | T3-FOUND, T12-DEPLOY | 3 |
| SEC-06 | T4-AUTH-LOGIN, T4-AUTH-SESSION, T6-INGEST, T8-JOB, T10-REPORT-API, T11-SEC-ABUSE | 4 |
| SEC-07 | T3-FOUND, T11-SEC-ABUSE | 3 |
| SEC-08 | T4-AUTH-LOGIN, T4-AUTH-SESSION, T11-SEC-ABUSE | 4 |
| SEC-09 | T3-FOUND, T11-SEC-ABUSE, T12-DEPLOY | 12 |
| SEC-10 | T6-DELETE, T10-REPORT-API, T11-SEC-ABUSE, T12-DEPLOY | 11 |
| SEC-11 | T3-FOUND, T11-SEC-ABUSE, T12-DEPLOY | 11 |
| SEC-12 | T4-AUTH-SESSION, T5-USER | 4 |
| SEC-13 | T4-UI-AUTH, T11-SEC-ABUSE | 4 |
| SEC-14 | T11-SEC-ABUSE, T12-DEPLOY | 12 |

### 5.11 User interface requirements

| ID | Planned verification groups | Phase |
|---|---|---:|
| UI-01 | T4-UI-AUTH, T5-UI-WORKSPACE, T6-UI-DATASETS, T8-UI-MAPPING, T8-UI-RECON, T9-UI-EXC, T9-UI-DASH, T10-UI-REPORT-AUDIT | 4–10 |
| UI-02 | T5-UI-WORKSPACE, T11-A11Y | 11 |
| UI-03 | T5-UI-WORKSPACE, T11-SEC-MATRIX | 5 |
| UI-04 | T4-UI-AUTH, T9-UI-DASH, T11-A11Y | 4 |
| UI-05 | T4-UI-AUTH, T6-UI-DATASETS, T11-BROWSER | 11 |
| UI-06 | T4-UI-AUTH, T8-UI-MAPPING, T9-UI-EXC, T11-A11Y | 11 |
| UI-07 | T9-UI-DASH, T11-A11Y | 11 |
| UI-08 | T11-SEC-ABUSE, T10-UI-REPORT-AUDIT | 11 |
| UI-09 | T4-UI-AUTH, T5-UI-WORKSPACE, T6-UI-DATASETS, T8-UI-RECON, T9-UI-EXC, T10-UI-REPORT-AUDIT, T11-BROWSER | 11 |
| UI-10 | T6-UI-DATASETS, T8-UI-RECON, T10-UI-REPORT-AUDIT | 10 |

### 5.12 Operations and platform

| ID | Planned verification groups | Phase |
|---|---|---:|
| OPS-01 | T3-FOUND, T12-DEPLOY | 3 |
| OPS-02 | T3-FOUND, T11-SEC-ABUSE | 3 |
| OPS-03 | T3-FOUND, T12-DEPLOY | 3 |
| OPS-04 | T4-AUTH-CLI | 4 |
| OPS-05 | T9-WORKER-MAINT | 9 |
| OPS-06 | T2-SCHEMA, T12-DEPLOY | 2 |
| OPS-07 | T12-DEPLOY, T12-PERSIST | 12 |

### 5.13 Business rules

| ID | Planned verification groups | Phase |
|---|---|---:|
| BR-01 | T8-JOB, T11-SEC-MATRIX | 8 |
| BR-02 | T6-INGEST, T7-ENGINE-PROP, T8-E2E | 6 |
| BR-03 | T8-MAPPING, T8-JOB | 8 |
| BR-04 | T7-ENGINE-VECTORS, T7-ENGINE-PROP, T8-E2E | 7 |
| BR-05 | T7-ENGINE-VECTORS, T7-ENGINE-PROP | 7 |
| BR-06 | T8-E2E, T9-EXC-TRANS | 8 |
| BR-07 | T6-DELETE, T9-EXC-ASSIGN, T10-AUDIT, T11-SEC-MATRIX | 11 |
| BR-08 | T3-FOUND, T11-SEC-ABUSE | 11 |
| BR-09 | T4-AUTH-LOGIN, T6-INGEST, T10-REPORT-API, T11-SEC-ABUSE | 11 |
| BR-10 | T7-ENGINE-VECTORS, T9-DASH, T9-UI-DASH | 9 |

### 5.14 Non-functional requirements

| ID | Planned verification groups | Phase |
|---|---|---:|
| NFR-SEC-01 | T11-SEC-MATRIX | 11 |
| NFR-SEC-02 | T5-ORG, T6-DELETE, T8-JOB, T9-EXC-ASSIGN, T10-REPORT-API, T11-SEC-MATRIX | 11 |
| NFR-SEC-03 | T11-SEC-MATRIX, T11-SEC-ABUSE | 11 |
| NFR-SEC-04 | T3-FOUND, T10-AUDIT, T11-SEC-ABUSE | 11 |
| NFR-SEC-05 | T6-DELETE, T10-REPORT-API, T11-SEC-ABUSE, T12-DEPLOY | 11 |
| NFR-PERF-01 | T3-FOUND, T6-INGEST, T11-PERF | 6 |
| NFR-PERF-02 | T7-ENGINE-BENCH, T11-PERF | 11 |
| NFR-PERF-03 | T8-JOB, T9-DASH, T11-PERF | 11 |
| NFR-PERF-04 | T3-FOUND, T6-PROFILE, T8-JOB, T11-PERF | 8 |
| NFR-PERF-05 | T2-SCHEMA, T11-PERF | 11 |
| NFR-REL-01 | T4-AUTH-REG, T5-ORG, T8-JOB, T8-WORKER, T9-EXC-TRANS | 8 |
| NFR-REL-02 | T6-UPLOAD-REJECT, T6-DELETE, T10-REPORT-GEN | 10 |
| NFR-REL-03 | T8-WORKER | 8 |
| NFR-REL-04 | T12-PERSIST | 12 |
| NFR-REL-05 | T2-SCHEMA, T3-FOUND, T8-JOB | 8 |
| NFR-UX-01 | T4-UI-AUTH, T11-A11Y, T11-BROWSER | 11 |
| NFR-UX-02 | T11-A11Y | 11 |
| NFR-UX-03 | T8-UI-RECON, T9-UI-DASH, T10-UI-REPORT-AUDIT, T11-BROWSER | 11 |
| NFR-UX-04 | T11-BROWSER | 11 |
| NFR-MAIN-01 | T7-ENGINE-PROP, T11-REGRESSION | 11 |
| NFR-MAIN-02 | T3-FOUND, T8-MAPPING | 8 |
| NFR-MAIN-03 | T3-FOUND, T11-SEC-MATRIX | 11 |
| NFR-MAIN-04 | T11-REGRESSION | 11 |
| NFR-MAIN-05 | T11-REGRESSION | 11 |
| NFR-OBS-01 | T3-FOUND, T11-SEC-ABUSE | 11 |
| NFR-OBS-02 | T8-WORKER, T10-AUDIT | 8 |
| NFR-OBS-03 | T3-FOUND, T12-DEPLOY | 12 |

## 6. Phase 1 documentation verification

Phase 1 contains documentation only. The checks below validate the contract itself, not application behavior. They were executed with repository-local scripts using Python 3.12 and, for Mermaid parsing, a Node.js parser in a temporary tool directory.

### 6.1 Checks

1. **Relative links and anchors** — every Markdown link to a local file resolves relative to the containing document; links with `#anchor` match a heading slug in the target document.
2. **Requirement IDs** — every requirement ID row in [01-requirements.md](01-requirements.md) is unique; every one appears in section 5 of this document; no unknown IDs appear in section 5; each matrix row references only test group codes defined in section 3.2.
3. **Required tables** — all 14 tables named in the brief appear as table dictionary sections and in the declared 19-table schema; table count matches the stated total. The D6 amendment adds `reconciliation_attempts` as a supporting table.
4. **Required API groups** — endpoints exist for auth (register/login/me plus token/logout/profile/password), organizations, datasets (upload/list/detail), reconciliation (create/list/detail/results), exceptions (list/get/patch/comments), and reports (generate/list/detail/download), plus mappings, dashboard, users, and audit logs.
5. **Required pages** — all 14 pages from the brief have specifications P01–P14 and routes in [05-ui-blueprint.md](05-ui-blueprint.md).
6. **Markdown integrity** — fenced code blocks are balanced; Markdown tables have consistent column counts within each table; no leftover placeholder markers or merge-conflict markers remain; UTF-8 replacement characters are absent.
7. **Mermaid** — every Mermaid block is extracted and parsed with the Mermaid parser. Rendering to images is additionally attempted when headless Chromium is available; if rendering is unavailable, the parser result is reported and rendering is explicitly listed as untested.
8. **Cross-document consistency review** — manual review of report scoping, Super Admin active-organization behavior, exception transitions, audit transaction timing, snapshot fields, success-rate formula, table count, and environment variable names across documents.

### 6.2 Results

Executed on 2026-12-24 against the final amended document set (including D6 amendment [AMD-001](../decisions.md); Python 3.12 validation script and local Mermaid 11.4.1 checks):

| Check | Result | Evidence |
|---|---|---|
| Relative links and anchors | Pass | 77 links checked (including 12 anchor links); 0 missing files or anchors. |
| Requirement definitions | Pass | 164 definitions, 164 unique IDs across all requirement families. |
| Traceability matrix | Pass | 164 rows, 164 unique IDs, 0 missing, 0 extra; 46 test groups defined and all referenced group codes exist. |
| Required tables | Pass | 19 tables total: all 14 required tables plus 5 supporting tables (`column_mapping_fields`, `reconciliation_attempts`, `reports`, `revoked_tokens`, `rate_limit_counters`), all present in the table dictionary. |
| Required pages | Pass | 14 page specifications (P01–P14) and 14 matching page-table rows. |
| API quick reference | Pass | 45 numbered endpoint rows; all required endpoint groups present. |
| Markdown integrity | Pass | 41 balanced code fences; 151 tables with consistent column counts; no leftover construction placeholders, conflict markers, or replacement characters. |
| Mermaid parse | Pass | 13 of 13 diagram blocks parsed successfully by Mermaid 11.4.1 (`flowchart`, `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`). |
| Mermaid render | Pass | 13 of 13 diagrams rendered to SVG by `@mermaid-js/mermaid-cli` 12.2.0 using local Chrome. |
| Cross-document consistency review | Pass | Manual review completed for report scoping, Super Admin active-organization behavior, exception transitions, audit timing, snapshots, success-rate formula, table count, D6 retry semantics, and environment variables. |

These results cover documentation and diagram integrity only. No application code exists yet, so no application, API, database, or browser test is reported as executed or passing.


### 6.3 What is not verified in Phase 1

- No application code, database migration, dependency installation, or server exists yet, so application/unit/API/browser tests are **not applicable** and are not claimed.
- Contrast measurements, browser rendering, accessibility audits, and performance targets are planned gates for Phases 3–12 and are not claimed here.
- Mermaid parse success confirms syntax, not visual layout; visual review happens when the documents are opened in a Mermaid-capable viewer.

---

## 7. Risks and mitigations

| Risk | Impact | Mitigation | Verification / trigger |
|---|---|---|---|
| Worker crashes mid-job or during finalization | Partial or duplicated results; lost work | Single finalization transaction; progress happens only in memory until commit; stale claim recovery; attempt limit; ownership/status guard; batched inserts | T8-WORKER with injected crashes, concurrent claims, and stale finalize; monitor failed/stale jobs |
| Large CSV/XLSX files exhaust memory or CPU | API outage or slow uploads | Streaming byte limit and SHA-256; `pandas` string reading for CSV; `openpyxl` read-only for XLSX; uncompressed-size/row/column/cell limits; upload rate limit; worker isolation | T6-UPLOAD-REJECT, T11-PERF; 100,000-row benchmark |
| Complex or hostile XLSX archives (zip bomb, malformed XML) | Resource exhaustion or parser exception | Extension + magic bytes + zip inspection before parse; uncompressed limit; reject macros; catch parser errors as safe `422`; temp cleanup | T6-UPLOAD-REJECT; security abuse checklist |
| Cross-tenant data leak through IDs, filters, or assignee fields | Severe confidentiality breach | Central organization-context dependency; service-level `organization_id` filters; foreign resources return `404`; membership re-check per request; Super Admin must select active org | T11-SEC-MATRIX, T5-ORG; any leak is Severity 1 release blocker |
| Stored XSS or unsafe rendering of file/API text | Account compromise | API returns JSON only; frontend DOM builders/textContent; no `innerHTML`; strict CSP with no inline scripts; previews and metadata rendered as text | T11-SEC-ABUSE, static scan, payload fixtures on every rendered field |
| Spreadsheet formula injection in exports | Code execution when report opened in Excel | Prefix `=`, `+`, `-`, `@`, tab, CR-leading untrusted cells with `'`; test every text column family | T10-REPORT-FORMAT, T11-SEC-ABUSE |
| Synchronous report generation blocks a request | Slow response/timeouts on large jobs | Bounded by job/detail limits and PDF detail cap; synchronous generation is intentional for v1; Nginx timeout documented; errors return safe `500` and leave failed row | T10-REPORT-API, T11-PERF; future async report queue listed in section 8 |
| PDF report unusable for large mismatch jobs | Huge files or timeouts | PDF cap default 500 detail lines with explicit notice; XLSX/CSV remain complete; stored `row_limit_applied` | T10-REPORT-FORMAT; cap configurable via env |
| Email marked sent when not delivered | False operational claims | `sent` only after SMTP server acceptance; `skipped` when disabled; `failed` with safe error; recipient copy never blocks business commit; one log per terminal event | T9-NOTIF with mock success/failure/disabled |
| MySQL queue contention or duplicate claim | Duplicate processing or slow pickup | `FOR UPDATE SKIP LOCKED`, short claim transactions, no external work while holding claim lock; claim index; unique guard on job finalization | T8-WORKER concurrent claims; queue query EXPLAIN in T11-PERF |
| Report/source storage mismatch after commit | Dangling rows or orphan files | Atomic temp-to-final move before DB commit where possible; compensating cleanup and safe logging; report failure row; orphan scan in backup/ops notes | T6-DELETE, T10-REPORT-GEN; clean-room walkthrough |
| Rate limits block legitimate shared-IP users | Usability friction | Buckets separate per IP+email from per IP; configurable limits; `Retry-After` countdown; HMAC-hashed keys avoid storing PII in clear | T4-AUTH-LOGIN, T11-SEC-ABUSE; tune in T11-PERF |
| Schema/migration drift | Data corruption or deploy failure | Alembic is the single source; upgrade/downgrade/upgrade and autogenerate drift checks; models reviewed against data model | T2-SCHEMA, T12-DEPLOY |
| Dependency or CDN unavailability / unpinned supply chain | Broken UI or vulnerable build | All frontend libraries/fonts vendored and pinned with licenses; Python dependencies pinned; no CDN; `.env.example` only | T3-FOUND, T11-SEC-ABUSE, T12-DEPLOY |
| Scope growth delays a usable system | Never reaches deployment | 12 gated phases; explicit out-of-scope list; change control via `docs/decisions.md`; each phase waits for approval | Phase exit gates, section 4.1 |
| Specification drift during implementation | Contradictory behavior or tests | Phase documents are the baseline; amendments record old/new rule + affected IDs; traceability matrix ties IDs to tests | Review checklist, T11-REGRESSION |

---

## 8. Future improvements (explicitly beyond v1)

These are not commitments and must not be partially implemented in v1 without a scope amendment. They are listed so current design choices can keep a clean path open.

### 8.1 Product capabilities

- **Scheduled and incremental reconciliation** with job schedules, retries, and alert thresholds. v1 creates jobs manually.
- **Source connectors** for ERP, HR, payroll, and bank feeds, replacing manual exports. v1 stays file-based.
- **Optional fuzzy/probabilistic matching and survivorship rules**, offered as an explicit, separately reported strategy. v1 remains exact normalized keys only.
- **Write-back / correction workflows** with approvals. v1 never modifies source systems.
- **Richer exception workflows:** custom statuses, SLA due dates, priority, file attachments, mentions, and email reply ingestion. v1 has a fixed status graph and comments.
- **Custom report builder, scheduled reports, subscriptions, and report branding**. v1 has three fixed formats generated on demand.
- **Saved views and shareable filters** for lists and dashboards.
- **Additional formats:** JSON/XML/Parquet ingestion, PDF/OCR extraction, and multi-sheet XLSX import with sheet selection.
- **Localization, RTL support, timezone display preferences, and configurable date/number display**. v1 is English with browser-local display of UTC timestamps.

### 8.2 Identity and access

- **Email verification, password reset, invitation tokens, MFA/TOTP or WebAuthn, SSO/OIDC/SAML**, and SCIM provisioning. v1 relies on administrators adding existing accounts by email and a CLI-bootstrapped Super Admin.
- **Refresh-token rotation** or sliding sessions with device management. v1 uses short-lived access cookies/tokens and re-login.
- **Fine-grained dataset/report ACLs and custom roles**. v1 uses organization roles plus the platform Super Admin.
- **API keys/service accounts** with scoped permissions. v1 issues user-bound Bearer tokens.

### 8.3 Scale and architecture

- **Object storage adapter (S3-compatible)** behind the existing storage abstraction for uploads, reports, and backups.
- **Async report generation** on a dedicated queue for very large exports, with progress and download-ready notifications, if synchronous generation stops meeting targets.
- **Read replicas, table partitioning (for example large audit/result tables), and horizontal API/worker scaling**. v1 targets a single-host Compose deployment.
- **Kubernetes/Helm manifests, autoscaling, and high-availability MySQL**. v1 ships Docker Compose.
- **WebSocket/SSE progress updates** for jobs instead of polling. v1 polls at bounded intervals.
- **Audit export to SIEM/object WORM storage** and configurable retention policies. v1 exposes filtered audit logs only.

### 8.4 Operations and quality

- **OpenTelemetry traces and Prometheus metrics** for API/worker latency, queue depth, and job failure rates; v1 has structured logs, health checks, audit rows, and job timestamps.
- **Automated browser suite in CI** (Playwright or similar) once a stable runner environment exists; v1 uses documented browser checklists and is scriptable later.
- **Automated backup orchestration and restore drills** beyond documented `mysqldump`/volume procedures.
- **Dependency vulnerability scanning and signed images** in CI.
- **Configurable data retention and archival** for old jobs/results/exceptions, with explicit legal-hold behavior.

---

## 9. Phase 1 completion statement

Phase 1 is complete when the user has reviewed the documents, the verification results in section 6.2 show no failing contract checks, and the user explicitly approves Phase 1 and confirms or amends D1–D10 in [README.md](README.md#3-decisions-that-need-your-confirmation). Phase 2 work begins only after that approval.
