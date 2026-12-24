# DataSync Enterprise — Phase 1: Requirements & System Architecture

> **Status:** Approved with D6 amendment (2026-12-24); Phase 2 follows this contract  
> **Phase:** 1 of 12  
> **Application code:** Not part of Phase 1 — started in Phase 2 as approved

DataSync Enterprise is a multi-tenant reconciliation platform. It compares two independently maintained datasets, classifies every record, creates an auditable exception for every difference, and reports on the outcome without ever modifying the source files.

This folder is the complete output of Phase 1. It is the contract that Phases 2–12 will implement. If a later implementation decision would contradict a document here, the document must be updated first.

---

## 1. Phase 1 deliverables

| # | Document | Purpose |
|---|---|---|
| 1 | [01-requirements.md](01-requirements.md) | Business problem, personas, scope, numbered functional requirements, business rules, non-functional requirements, glossary. |
| 2 | [02-system-architecture.md](02-system-architecture.md) | System context and container diagrams, module boundaries, runtime flows, security architecture, deployment topology, technology stack, planned repository layout, architecture decisions. |
| 3 | [03-data-model.md](03-data-model.md) | ER diagrams, complete table dictionary, enumerations, keys and indexes, delete rules, tenant-isolation rules, transaction boundaries, migration strategy. |
| 4 | [04-reconciliation-spec.md](04-reconciliation-spec.md) | Deterministic reconciliation algorithm: precedence, normalization, type parsers, numeric tolerance, dates, duplicates, results schema, worked examples, invariants, acceptance vectors. |
| 5a | [05-api-ui-blueprint.md](05-api-ui-blueprint.md) | Index for the split API/UI blueprint, with links to both parts. |
| 5b | [05-api-blueprint.md](05-api-blueprint.md) | REST conventions, complete endpoint catalog, RBAC matrix, error format, audit events (Part A — normative for Phases 4–9). |
| 5c | [05-ui-blueprint.md](05-ui-blueprint.md) | UI design direction, tokens, components, all 14 page specifications P01–P14, frontend module plan, accessibility and browser verification (Part B — normative for Phase 10). |
| 6 | [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md) | Phase-by-phase plan, exit gates, definition of done, full test strategy and traceability matrix, risks, future improvements. |

Each document is self-contained but cross-references the others.

---

## 2. Key decisions at a glance

| Area | Decision |
|---|---|
| Architecture | Modular monolith: FastAPI API plus a separate worker process using the same codebase, MySQL 8, and a shared file volume. No Redis, no message broker. |
| Job queue | MySQL-backed durable queue. Jobs are claimed with `SELECT … FOR UPDATE SKIP LOCKED` only when due, results are committed atomically, and stale jobs are reclaimed after a configurable timeout. Transient failures are retried automatically with exponential backoff; permanent failures are terminal. Every attempt is preserved in retry history. |
| Tenancy | `organization_id` on every tenant-owned table. Every org-scoped request must carry `X-Organization-Id`; membership is verified on every request. Even Super Admin data access is explicitly scoped to an organization. |
| Roles | `Super Admin` is a platform-level system role (`users.system_role`). `Administrator`, `Analyst`, and `Viewer` are organization membership roles (`organization_members.role`). |
| Registration | Public registration creates a regular user plus a new organization in which they are `Administrator`. Super Admin is never self-selectable; it is granted only by an existing Super Admin or the bootstrap CLI. |
| Auth in browsers | Short-lived JWT access token in an `HttpOnly`, `SameSite=Lax` cookie, protected by a double-submit CSRF token for unsafe methods. Bearer tokens are available through `POST /api/v1/auth/token` for API clients. Tokens are revocable through a `jti` denylist and a per-user `token_version`. |
| Passwords | Argon2id. Minimum 12 characters with mixed character classes, maximum 128. Password change invalidates all sessions. |
| Source data | Uploaded CSV/XLSX files are immutable evidence. Original cell values are stored in result details for every difference. Normalization happens only in memory during comparison. Reconciled data is never written back to a dataset file or to a third-party system. |
| Matching | Exact match on a configurable business key (single or composite), after explicit key normalization (whitespace/case). No fuzzy matching, no hash-based record linkage in v1. |
| Field comparison | Per mapped field: `string`, `number`, `date`, or `boolean`, with configurable case/whitespace normalization, required flag, numeric tolerance, and date formats. |
| Classification | Every input row lands in exactly one result group: `matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, `unprocessed`. Precedence is fixed and specified in [04-reconciliation-spec.md](04-reconciliation-spec.md). |
| Exceptions | One exception is created per non-matched result group. Statuses: `open`, `in_progress`, `resolved`, `reopened`, `closed`. Assignment, comments, and every change are recorded in history and audit logs. |
| Reports | Generated from stored results (never by re-running reconciliation) in XLSX, CSV, and PDF. PDF detail tables are capped with an explicit truncation notice; XLSX and CSV are complete. Export cells are protected against spreadsheet formula injection. |
| File limits (defaults) | 25 MB per upload, 100,000 rows, 100 columns, 50 mapped fields. All configurable through environment variables. |
| Frontend | Server-less static SPA-style application: plain HTML5/CSS3/ES modules, Bootstrap 5 and Chart.js vendored locally, hash-based routing, light and dark themes, no build step. |
| Deployment | Docker Compose: `db` (MySQL 8.4 LTS), `migrate` (Alembic one-shot), `api` (Uvicorn), `worker`, `web` (Nginx serving the UI and reverse-proxying `/api`). |

---

## 3. Decisions that need your confirmation

The defaults below are used throughout the documents. Say **"approved"** to accept all of them, or list the numbers you want changed before Phase 2 starts.

| # | Default | Why |
|---|---|---|
| D1 | Public registration creates a new organization and makes the registrant its `Administrator`. Existing users are added to other organizations by email. | Gives a usable product immediately without an invitation/email-verification subsystem, and avoids privilege escalation through a role field. |
| D2 | `Super Admin` is a global role; it is bootstrapped by CLI and can only be granted by another Super Admin. | Tenant membership roles never include `super_admin`, so an organization administrator cannot create a platform administrator. |
| D3 | Exact business-key matching only (with configurable normalization). No fuzzy matching in v1. | Deterministic, explainable results. Fuzzy matching is listed under future improvements. |
| D4 | Composite business keys are supported by marking multiple mapped fields as key fields. Key comparison is always string-based so leading zeros are preserved. | Handles real-world multi-column keys safely. |
| D5 | Reconciliation is asynchronous: `POST /reconciliation` returns `202 Accepted` and a worker processes the job. | Keeps API latency low and avoids lost work when a request ends. |
| D6 (amended) | Permanent failures are terminal; transient failures are retried automatically at most 3 times (initial attempt + up to 3 retries), with deterministic exponential backoff (default 60 s, 120 s, 240 s). Retry history and failure reasons are stored in `reconciliation_attempts`, and finalization is idempotent and guarded by worker plus attempt number. | Separates deterministic errors from recoverable infrastructure failures without duplicating result groups. See `docs/decisions.md` AMD-001. |
| D7 | PDF reports include at most 500 detail lines (configurable) and state the truncation explicitly; XLSX/CSV are complete. | A 100,000-record mismatch job would otherwise produce an unusable PDF. |
| D8 | Email notifications are optional (`SMTP_ENABLED=false` by default). When disabled, notification log rows are recorded as `skipped`, never as `sent`. | Avoids pretending an email was delivered when no mail server is configured. |
| D9 | MySQL 8.4 LTS and Python 3.12 are the reference versions. | Current LTS versions; MySQL 8.0+ and Python 3.11+ remain supported. |
| D10 | Data is stored on a shared local volume through a storage abstraction; S3-compatible storage is a future adapter. | Required stack has no object store; the abstraction keeps that migration open. |

---

## 4. How to review Phase 1

No server or database exists yet, so there is nothing to install or run in this phase. To review:

1. Read this file, then [01-requirements.md](01-requirements.md).
2. Read [02-system-architecture.md](02-system-architecture.md) and check that the architecture matches your expectations.
3. Skim [03-data-model.md](03-data-model.md) and [04-reconciliation-spec.md](04-reconciliation-spec.md); these two documents remove most implementation ambiguity.
4. Check the API and UI blueprints, indexed by [05-api-ui-blueprint.md](05-api-ui-blueprint.md), against the 14 required pages and API groups.
5. Confirm the phase plan in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md) and the defaults in section 3 above.
6. Open the Markdown files in GitHub or VS Code with a Mermaid preview extension to render the diagrams. All diagrams are inline Mermaid; there are no external diagram assets.

### Verification performed for Phase 1

| Check | Result |
|---|---|
| Relative links and anchors between Phase 1 documents resolve | Pass — 0 missing files or anchors (counts in `06-delivery-and-test-plan.md` §6.2) |
| Every required page from the brief has a specification | Pass — 14 page specs P01–P14 and 14 matching page-table rows in `05-ui-blueprint.md` |
| Every required API group from the brief has endpoints | Pass — 45 quick-reference endpoint rows covering Auth, Organizations, Datasets, Reconciliation, Exceptions, Reports, plus Mappings, Dashboard, Users, and Audit Logs |
| Every table named in the brief exists in the data model | Pass — 19-table schema: all 14 required tables plus 5 supporting tables |
| Functional requirement IDs are unique and referenced by the traceability matrix | Pass — 164 unique definitions and 164 matrix rows, 0 missing or extra; 46 test groups |
| Markdown structure | Pass — balanced fences, consistent table columns, no leftover construction markers or replacement characters |
| Mermaid diagrams parse | Pass — 13 of 13 parsed with Mermaid 11.4.1 |
| Mermaid diagrams render to SVG | Pass — 13 of 13 rendered with `@mermaid-js/mermaid-cli` 12.2.0 using local Chrome |
| Cross-document consistency review | Pass — manual review of scoping, roles, transitions, transactions, formulas, and configuration names |
| Application tests | Not applicable — no application code, database, or runtime exists in Phase 1 |

Only documentation and diagram checks were executed. Application, API, database, and browser tests are planned for later phases and are not claimed here. Full validation evidence is recorded in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md) §6.2.

---

## 5. What Phase 2 will contain (after approval)

Phase 2 is **Database Schema and Relationships** only:

- SQLAlchemy 2 declarative models and naming conventions for all 19 tables in [03-data-model.md](03-data-model.md), including `ReconciliationAttempt` for retry history.
- Database engine/session configuration and settings skeleton required to connect (`DATABASE_URL` and `TEST_DATABASE_URL`).
- Alembic environment and the initial migration that creates every table, constraint, and index, including job retry state and attempt history.
- Model/migration consistency checks against MySQL 8.
- Schema-level tests (constraints, unique keys, FK delete behavior, check constraints, tenant columns).
- Updated ER documentation if any implementation detail differs from the plan.

No authentication endpoints, upload processing, or frontend work will begin in Phase 2.
