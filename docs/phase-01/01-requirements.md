# 01 — Product Requirements

> **Phase 1 deliverable** · Normative for all later phases  
> Requirement IDs are stable and are used by the test traceability matrix in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md).

---

## 1. Product vision

**DataSync Enterprise** is a reconciliation control room for organizations that keep the same business facts in more than one system.

Two systems rarely fail loudly. Payroll still runs with yesterday's salary; inventory shows stock that finance has already written off; a customer's address changes in the CRM but not in billing. The data is present in both systems and quietly disagrees. Spreadsheet comparisons do not scale, cannot prove what was checked, and leave no accountable investigation trail.

DataSync Enterprise closes that gap:

1. **Capture** two datasets exactly as exported from source systems.
2. **Map** the columns and decide what "equal" means for each field.
3. **Reconcile** every record deterministically and classify every row.
4. **Investigate** each difference as an owned, auditable exception.
5. **Report** the outcome to auditors and managers, with complete evidence.

The product never writes back to source systems. A reconciliation result is evidence, not an automatic correction.

### Supported business scenarios

| Scenario | Example Dataset A | Example Dataset B | Typical key |
|---|---|---|---|
| Employee | HR management system | Payroll system | `employee_id` |
| Financial transactions | General ledger | Bank statement | `transaction_ref` or composite `account_no + posting_date + sequence` |
| Inventory | Warehouse system | Finance / ERP stock ledger | `sku + location_code` |
| Customer | CRM | Billing system | `customer_id` |
| Custom | Any tabular export | Any tabular export | User-defined |

Scenarios are presets for labels and default guidance only. The engine is generic and does not hardcode scenario-specific columns.

---

## 2. Business problem and success criteria

### 2.1 Problem statement

| Problem | Consequence | How DataSync addresses it |
|---|---|---|
| Manual spreadsheet comparison | Slow, error-prone, not repeatable | Deterministic engine with explicit rules |
| Different column names and formats | Comparisons fail or are done inconsistently | Reusable mapping profiles with per-field rules |
| "Close enough" numbers and date formats | False mismatches hide real ones | Numeric tolerance and explicit date formats |
| Duplicate business keys | Wrong records get paired | Duplicate detection before matching |
| Differences lost in inboxes | No ownership or resolution history | Exception workflow with assignment, comments, history |
| No audit evidence | Auditors cannot reconstruct what happened | Immutable source files, snapshots, audit logs, reports |

### 2.2 Product success criteria

- A first-time Administrator can register, upload two datasets, create a mapping, run a reconciliation, and reach a classified result without external help.
- Every input row from both datasets appears in exactly one result group (or is part of a duplicate group) after a completed job.
- Every non-matched result group has exactly one exception.
- No reconciliation run modifies an uploaded dataset file.
- An organization's users can never read or change another organization's data through the application, including by guessing IDs.
- Every report downloadable from the platform can be traced to a specific job, configuration snapshot, and generator.
- All automated tests described in Phase 11 pass against MySQL 8 when the project is complete.

---

## 3. Personas and roles

| Persona | Role | Primary goals |
|---|---|---|
| Platform operator | **Super Admin** | Operate the platform, manage all organizations and users, resolve escalated access problems. |
| Data governance lead / finance controller | **Administrator** (organization) | Set up the workspace, manage members and reconciliation standards, review audit logs and outcomes. |
| Reconciliation analyst | **Analyst** (organization) | Upload data, build mappings, run reconciliations, investigate and resolve exceptions, produce reports. |
| Auditor / business reviewer | **Viewer** (organization) | See dashboards, results, exceptions, and reports without changing anything. |

### 3.1 Role model

- `Super Admin` is a **platform role** stored in `users.system_role`. It is never stored as an organization membership role.
- `Administrator`, `Analyst`, and `Viewer` are **organization roles** stored in `organization_members.role`. A user may hold different roles in different organizations.
- A user has exactly one `system_role` (`super_admin` or `user`) and zero or more memberships.
- Registration always creates `system_role = user` and membership role `administrator` in the newly created organization.
- The first Super Admin is created with the bootstrap CLI. Further Super Admins are promoted only by an existing Super Admin.

### 3.2 Permission matrix

“Org context” means the organization selected by the `X-Organization-Id` header. A non-Super-Admin must be a member of that organization. A Super Admin may enter any organization's context.

| Capability | Super Admin | Administrator | Analyst | Viewer |
|---|:---:|:---:|:---:|:---:|
| View own account and change own password | ✓ | ✓ | ✓ | ✓ |
| View organizations they belong to | ✓ (all) | ✓ | ✓ | ✓ |
| Create a new organization | ✓ | ✓ | — | — |
| Edit organization profile (name, description) | ✓ | ✓ (own orgs) | — | — |
| View organization member directory | ✓ | ✓ | ✓ | ✓ |
| Add / change role / remove organization members | ✓ | ✓ | — | — |
| View platform-wide user directory / change `system_role` / deactivate users | ✓ | — | — | — |
| View dashboard | ✓ | ✓ | ✓ | ✓ |
| View datasets, previews, profiles | ✓ | ✓ | ✓ | ✓ |
| Upload, rename, delete unused datasets | ✓ | ✓ | ✓ | — |
| View saved column mappings | ✓ | ✓ | ✓ | ✓ |
| Create, edit, delete column mappings | ✓ | ✓ | ✓ | — |
| Create and run reconciliation jobs | ✓ | ✓ | ✓ | — |
| View reconciliation jobs, results, details | ✓ | ✓ | ✓ | ✓ |
| View exceptions and their history/comments | ✓ | ✓ | ✓ | ✓ |
| Assign exceptions, change status, add comments | ✓ | ✓ | ✓ | — |
| View reports | ✓ | ✓ | ✓ | ✓ |
| Download reports | ✓ | ✓ | ✓ | ✓ |
| Generate reports | ✓ | ✓ | ✓ | — |
| View audit logs | ✓ | ✓ (org) | — | — |
| Manage own profile and password | ✓ | ✓ | ✓ | ✓ |

**Additional constraints**

- A Super Admin acting inside an organization is still bound to that organization's data for that request. There is no unscoped “all tenants” data endpoint.
- Creating an organization is allowed for a Super Admin or a user who holds the `administrator` role in at least one existing organization. The creator becomes an `administrator` of the new organization (including a Super Admin creator). A user with no membership and no Super Admin role cannot create an organization.
- Super Admin mutations and report downloads are written to audit logs with the targeted `organization_id`.
- An exception can be assigned only to an active member of that organization whose membership role is `administrator` or `analyst`.
- The last `administrator` of an organization cannot be removed or demoted.
- The last active Super Admin cannot be deactivated or demoted, and a Super Admin cannot deactivate their own account.

---

## 4. Scope

### 4.1 In scope for the v1 release

- Authentication, JWT access tokens, revocable logout, account settings, CSRF protection, rate limiting.
- Organizations, membership management with roles, tenant isolation.
- CSV and XLSX dataset upload with streaming validation, profiling, preview, history, deletion when unused.
- Reusable column mapping profiles with per-field comparison rules and composite keys.
- Deterministic reconciliation engine covering exact matching, missing records, field mismatches, duplicates, invalid data, type validation, normalization, tolerance, dates, configurable rules, and an `unprocessed` outcome.
- Durable asynchronous job processing with a worker, progress-safe atomic finalization, and stale-job recovery.
- Result browsing with filtering, searching, sorting, pagination, and field-level detail.
- Exception workflow: statuses, assignment, comments, resolution, reopening, closing, full history.
- Analytics dashboard built entirely from database records, with Chart.js visualizations.
- XLSX, CSV, and PDF reports; report library with filters and download.
- Audit logs and notification logs.
- All 14 required UI pages, responsive layout, light/dark themes, accessible forms.
- MySQL 8 schema with Alembic migrations, Docker/Compose/Nginx deployment, automated tests, documentation.

### 4.2 Explicitly out of scope for v1

| Out of scope | Reason / future path |
|---|---|
| Direct connectors to HR/payroll/ERP APIs and scheduled syncs | File-based reconciliation first; connectors are a later integration module. |
| Writing corrections back to source systems | Product principle: never auto-overwrite source records. |
| Fuzzy / probabilistic record linkage | Exact normalized business keys only in v1; planned as an optional matching strategy. |
| Email verification, password reset by email, invitation tokens, SSO/OIDC, MFA | Not required for v1; SMTP-dependent identity flows are deferred. Administrators add already-registered users by email. |
| Fine-grained per-dataset ACLs | Role plus organization scope is the v1 authorization model. |
| OCR or PDF ingestion, JSON/XML datasets | CSV and XLSX only. |
| Multi-organization (cross-tenant) reconciliation | Both datasets in one job must belong to the same organization. |
| Custom report builder, scheduling, report subscriptions | Fixed, complete report set. |
| High-availability database clustering, Kubernetes manifests | Single-host Compose reference deployment; stateless services can scale horizontally. |
| Object storage (S3) | Local shared volume behind a storage abstraction. |
| Localization and RTL layouts | English UI in v1. |
| Real-time collaborative editing | Standard optimistic UI refresh and concurrency checks. |

### 4.3 Assumptions

- Exports are tabular, have a single header row in the first row of the first worksheet, and are UTF-8 encoded CSV or non-macro XLSX.
- Business keys are present for every record that should participate in matching. Rows without a usable key are reported as `invalid`, not silently ignored.
- The person uploading a dataset has the right to process its contents.
- Timestamps are stored and transmitted in UTC; the UI formats them in the browser's local time.
- SMTP is optional. Without it, no email is sent and notification log rows are marked `skipped`.

---

## 5. Functional requirements

Priority is **Must** for v1 unless marked otherwise. Each requirement is testable and maps to one or more test groups in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md).

### 5.1 Authentication and account (AUTH)

| ID | Requirement |
|---|---|
| AUTH-01 | A visitor can register with full name, email, password, and organization name. Registration atomically creates the user, the organization, and an `administrator` membership, then signs the user in. |
| AUTH-02 | Registration never accepts a role or `system_role` from the client. Public registration always creates `system_role = user`. |
| AUTH-03 | Email addresses are trimmed, lowercased, validated, and unique case-insensitively. Duplicate registration returns `409 email_already_registered`. |
| AUTH-04 | Passwords are 12–128 characters and contain uppercase, lowercase, digit, and special characters. Passwords are stored only as Argon2id hashes. |
| AUTH-05 | Login accepts email and password, returns a generic `401 invalid_credentials` on any failure, and sets access and CSRF cookies. A dummy hash verification is performed for unknown emails to reduce timing leakage. |
| AUTH-06 | `POST /api/v1/auth/token` returns a Bearer JWT access token for non-browser API clients without setting cookies. |
| AUTH-07 | JWT access tokens contain `sub`, `jti`, `tv` (token version), `iat`, `exp`, `iss`, and `aud`; expire after the configured lifetime (default 30 minutes); and are rejected after expiry, logout revocation, password change, or deactivation. |
| AUTH-08 | A browser session is stored in an `HttpOnly`, `SameSite=Lax` cookie; `Secure` is enabled in production. Unsafe cookie-authenticated requests require a matching `X-CSRF-Token` header (double-submit cookie). Bearer-authenticated requests are exempt from CSRF checks. |
| AUTH-09 | Logout revokes the presented token's `jti` until its natural expiry and clears cookies. Repeating logout with the same token still returns success. |
| AUTH-10 | `GET /api/v1/auth/me` returns the current user and all organization memberships. |
| AUTH-11 | A user can update their full name. Email address changes are not supported in v1. |
| AUTH-12 | A user can change their password by supplying the current password. On success, `token_version` is incremented, all sessions are invalidated, cookies are cleared, and the user must sign in again. |
| AUTH-13 | Login, token, registration, and password-change endpoints are rate-limited (see SEC-06). |
| AUTH-14 | Authentication failures, registrations, logins, logouts, profile changes, and password changes are audit-logged without ever recording passwords or tokens. |

### 5.2 Organizations and memberships (ORG)

| ID | Requirement |
|---|---|
| ORG-01 | Every user can list organizations they belong to; a Super Admin can list all organizations. |
| ORG-02 | A Super Admin or a user who holds `administrator` in at least one existing organization can create an organization. The creator becomes an `administrator` member of the new organization (a Super Admin creator also receives this membership). Names are required; a unique URL-safe slug is generated automatically. |
| ORG-03 | Organization members and Super Admins can view the organization profile. An Administrator of that organization or a Super Admin can edit its name and description. |
| ORG-04 | An organization's member directory is visible to its members and Super Admins, with email, full name, role, and active status. |
| ORG-05 | An Administrator of the organization or a Super Admin can add an existing active user to the organization by email with role `administrator`, `analyst`, or `viewer`. Adding an existing member returns `409 member_already_exists`; an unknown email returns `404 user_not_found`. |
| ORG-06 | An Administrator of the organization or a Super Admin can change a member's role, subject to the last-Administrator and active-assignment constraints. |
| ORG-07 | An Administrator of the organization or a Super Admin can remove a member, subject to the last-Administrator and active-assignment constraints. Removed members lose access on their next request; their historical comments and audit entries remain. |
| ORG-08 | A member with active assigned exceptions (`open`, `in_progress`, or `reopened`) cannot be removed or demoted to `viewer` until those exceptions are reassigned or no longer active. |
| ORG-09 | Super Admin can list all users and update a user's full name, `system_role`, or `is_active` status, subject to last-Super-Admin and self-deactivation constraints. Deactivation immediately invalidates the user's sessions. |
| ORG-10 | Every org-scoped request must include `X-Organization-Id`. Missing header → `400 organization_required`; non-membership → `403 organization_access_denied`. |
| ORG-11 | Users can never read or mutate records belonging to an organization they are not a member of (Super Admin excepted), including through direct ID references in URLs or request bodies. |

### 5.3 Dataset management (DATA)

| ID | Requirement |
|---|---|
| DATA-01 | An Administrator, Analyst, or Super Admin can upload a CSV or XLSX file of at most the configured size (default 25 MB) with an optional name and description. |
| DATA-02 | Uploads are streamed to a temporary file while counting bytes and computing SHA-256; files over the limit are rejected without being fully stored. |
| DATA-03 | Only `.csv` (UTF-8 or UTF-8 with BOM, comma-delimited) and `.xlsx` (non-macro Office Open XML) are accepted. Validation uses extension, content decoding, and magic bytes; the client-provided MIME type is never trusted. |
| DATA-04 | CSV parsing rejects invalid UTF-8, malformed rows, empty files, files with zero data rows, missing headers, blank header names, and duplicate header names. Header names are trimmed of surrounding whitespace; data values are preserved as raw text. |
| DATA-05 | XLSX parsing reads the first worksheet with cached values only (`data_only=True`), rejects macro-enabled files, oversized uncompressed archives, empty workbooks, sheets with zero data rows, blank/duplicate headers, and enforces row/column/cell limits. |
| DATA-06 | Row count (default 100,000), column count (default 100), cell length (32,767 characters), and XLSX uncompressed size (default 200 MB) limits are enforced and violations return `422 dataset_validation_failed` with specific messages. |
| DATA-07 | A successful upload creates an immutable stored file named from a server-generated UUID, a `datasets` row, and `dataset_columns` metadata including position, inferred type, empty count, distinct count, type profile, and sample values. |
| DATA-08 | Upload profiling reports: per-column inferred type, empty cells, mixed-type indicators, completely empty columns, exact duplicate row groups/counts, and total empty cells. Warnings are stored in `validation_summary` and shown in the UI. |
| DATA-09 | Upload history lists datasets for the active organization with name, format, size, rows, columns, uploader, and upload timestamp, with search, filter, sort, and pagination. |
| DATA-10 | Dataset detail shows metadata, validation profile, column metadata, row/column counts, and a paginated preview (default 25 rows, maximum 100) read from the stored file. Preview values are the original stored values. |
| DATA-11 | A dataset can be renamed/described by an Administrator, Analyst, or Super Admin. |
| DATA-12 | A dataset can be deleted only if it is not referenced by any reconciliation job. If referenced, the API returns `409 dataset_in_use`. Deletion removes the stored file and database row; the action is audit-logged. |
| DATA-13 | Rejected uploads do not create dataset rows or leave stored files behind; the rejection is audit-logged with a safe reason. |
| DATA-14 | Important caveat surfaced in the UI: missing columns are detected when a mapping is applied to datasets, because a dataset has no fixed expected schema at upload time. |

### 5.4 Column mappings (MAP)

| ID | Requirement |
|---|---|
| MAP-01 | An Administrator, Analyst, or Super Admin can create a named mapping profile in the active organization with an optional description and a scenario (`employee`, `financial`, `inventory`, `customer`, `custom`). Names are unique per organization. |
| MAP-02 | A mapping contains an ordered list of 1–50 field mappings. Each maps a Dataset A column name to a Dataset B column name. |
| MAP-03 | Each field mapping has `is_key`, `comparison_type` (`string`, `number`, `date`, `boolean`), `normalize_case`, `normalize_whitespace` (default `true`), `is_required`, optional `numeric_tolerance` (number fields only, 0 to 999,999,999,999,999.999999), and optional `date_formats` (date fields only, up to 10 patterns). |
| MAP-04 | At least one field must be a key field. Key fields must use `comparison_type = string`; key normalization uses only whitespace and case options. Multiple key fields form a composite key in mapping order. |
| MAP-05 | Within a mapping, no Dataset A column and no Dataset B column may be used more than once. |
| MAP-06 | Mapping validation rejects: no key field, non-string key, duplicate A/B columns, duplicate or blank column names, invalid tolerance, invalid date patterns, unknown comparison type, fields count outside 1–50, and option values that do not apply to the selected type. |
| MAP-07 | A mapping can be retrieved, listed, updated (full replacement of header and fields), duplicated under a new name, and deleted. Jobs store their own configuration snapshot, so editing or deleting a mapping never alters historical jobs. |
| MAP-08 | When creating a reconciliation job, every A column and B column named in the mapping must exist in the selected datasets. Missing columns return `422 mapping_incompatible` listing each missing side and column. |
| MAP-09 | Mapping options are presented in the UI with plain-language explanations and sensible defaults; a helper can suggest (not auto-save) pairs when normalized column names match. |

### 5.5 Reconciliation jobs and results (REC)

| ID | Requirement |
|---|---|
| REC-01 | An Administrator, Analyst, or Super Admin can create a job with name, Dataset A, Dataset B, and mapping, all in the active organization. Datasets must differ (`422 dataset_pair_invalid`). |
| REC-02 | Job creation validates mapping compatibility, snapshots the full job configuration and both dataset metadata, inserts a `queued` job, and returns `202 Accepted`. |
| REC-03 | Jobs progress through `queued → running → completed` or `failed`. `attempt_count` (total attempts started), `retry_count` (automatic retries scheduled, 0–3), `next_attempt_at`, `worker_id`, `started_at`, `heartbeat_at`, `completed_at`, `failed_at`, and a safe `error_message` are tracked. Each processing attempt is recorded in `reconciliation_attempts`. |
| REC-04 | A worker claims queued jobs using `SELECT … FOR UPDATE SKIP LOCKED`, so multiple worker processes do not run the same job simultaneously. |
| REC-05 | The reconciliation engine implements the full algorithm in [04-reconciliation-spec.md](04-reconciliation-spec.md), including exact key matching, missing records both ways, field comparison, duplicate detection, type validation, normalization, numeric tolerance, date parsing, required fields, and `unprocessed` handling. |
| REC-06 | A completed job atomically stores all result groups, details, exceptions, summary counts, success rate, and the `completed` status in one database transaction. A failed or interrupted attempt never exposes partial results. |
| REC-07 | Worker failures are classified as permanent (non-retryable) or transient (retryable). Permanent failures mark the job `failed` immediately. Eligible transient failures and stale-worker loss are retried automatically at most 3 times after the initial attempt, with exponential backoff from `WORKER_RETRY_BACKOFF_BASE_SECONDS` (default 60 s: retries wait 60 s, 120 s, 240 s) while the job stays `queued` with `next_attempt_at` set. A transient failure with no retries remaining is terminal. Unknown errors are treated as permanent. No partial results exist for any failed attempt. |
| REC-08 | Jobs are listed for the active organization with search, filters (status, scenario, dataset, date range), sorting, and pagination. |
| REC-09 | Job detail shows status, timestamps, duration, dataset snapshots, configuration snapshot (key fields, all mapped rules, ignored columns), counts for every classification, total result groups, and success rate. |
| REC-10 | Results for a job are listed with filtering by classification, search by record key, sorting, and pagination. API sorting is restricted to an allowlist of columns. |
| REC-11 | Each mismatched result exposes detail rows with field name, Dataset A original value, Dataset B original value, and difference description. Invalid, duplicate, and unprocessed results expose their corresponding detail rows. |
| REC-12 | Result rows include record key display value, classification, difference count, and the 1-based data row numbers in each dataset. |
| REC-13 | A queued or running job's status is polled by the UI until completion or failure; non-terminal jobs return zero result rows and `409 results_not_ready` for the results listing. |
| REC-14 | Success rate for a job is `round(matched_count / total_result_groups × 100, 2)`, or `null` when there are no result groups. |
| REC-15 | Datasets cannot be deleted while referenced by any job. Reconciliation never modifies dataset files or original stored values. |
| REC-16 | Retry history is maintained for audit: every attempt stores its worker, start/heartbeat/finish timestamps, outcome, failure type/reason code, safe failure message, and any scheduled retry delay and next attempt time in `reconciliation_attempts`. Each scheduled retry and terminal failure is also audit-logged. Retries recompute from immutable files and snapshots, and finalization is idempotent with an ownership-plus-attempt guard so a stale worker cannot commit twice. |

### 5.6 Exception management (EXC)

| ID | Requirement |
|---|---|
| EXC-01 | Completing a job creates exactly one exception for every non-matched result group, with category derived from classification: `mismatched → field_mismatch`, `missing_in_a → missing_in_a`, `missing_in_b → missing_in_b`, `duplicate → duplicate_key`, `invalid → invalid_data`, `unprocessed → unprocessed`. |
| EXC-02 | Exceptions start with status `open`. Allowed transitions are: `open → in_progress`, `open → resolved`, `in_progress → resolved`, `resolved → closed`, `resolved → reopened`, `closed → reopened`, `reopened → in_progress`, `reopened → resolved`. Any other transition returns `409 invalid_status_transition`. |
| EXC-03 | An Administrator, Analyst, or Super Admin can assign or unassign an exception to/from an active organization member with role `administrator` or `analyst`. Assigning to any other user returns `422 invalid_assignee`. |
| EXC-04 | An Administrator, Analyst, or Super Admin can transition status. A non-empty note is required when resolving, closing, or reopening. |
| EXC-05 | An Administrator, Analyst, or Super Admin can add a non-empty comment (1–4,000 characters) to an exception. Comments are never edited or deleted in v1. |
| EXC-06 | Every creation, assignment change, unassignment, status change, and comment writes an `exception_history` row with actor, timestamps, before/after values, and note where applicable. |
| EXC-07 | Exception detail shows the exception header, related job and record, original field-level differences, comments in chronological order, and complete history in chronological order. |
| EXC-08 | Exceptions are listed for the active organization with filters (status, category, job, assignee, unassigned, created date range), search (record key/title/id), sorting, and pagination. |
| EXC-09 | `resolved_at` is set when transitioning to `resolved`; `closed_at` is set when transitioning to `closed`; both are cleared when reopening. History rows preserve the earlier timestamps. |
| EXC-10 | Assigning an exception to a new assignee creates a notification log entry and, only when SMTP is enabled, sends an email. Notification failure never rolls back the assignment. |
| EXC-11 | Exceptions and their history are immutable evidence of a job run; they cannot be deleted through the API. Re-running reconciliation creates a new job with new exceptions. |

### 5.7 Dashboard and analytics (DASH)

| ID | Requirement |
|---|---|
| DASH-01 | The dashboard returns organization-scoped summary metrics computed from database rows: total jobs, completed jobs, records processed, matched records, mismatched records, missing records (split by side), duplicate records, invalid records, unprocessed records, open exceptions, resolved exceptions, and overall success rate. |
| DASH-02 | Records processed and classification totals use completed jobs only. Records processed is `sum(rows_a + rows_b)`; each classification total is the sum of that classification's count; result groups is `sum(result_count)`. Overall success rate is `sum(matched_count) / sum(result_count) × 100`, or `null` when there are no result groups. |
| DASH-03 | Open exceptions count statuses `open`, `in_progress`, `reopened`. Resolved exceptions count `resolved` and `closed`. |
| DASH-04 | The dashboard returns a zero-filled daily trend for the last `days` (7–365, default 30) with optional scenario filter: completed jobs, records processed, matched, mismatched, missing, duplicate, and success rate. |
| DASH-05 | The dashboard returns exception distribution by category for exceptions created in the selected window, recent jobs, and a recent activity feed from audit logs. |
| DASH-06 | Every KPI card and chart is populated exclusively from API data. No production statistic, chart series, or placeholder count is hardcoded in the frontend. |
| DASH-07 | Empty states are shown when there are no jobs, results, or exceptions. Chart canvases expose accessible text summaries or equivalent data tables. |

### 5.8 Reports (RPT)

| ID | Requirement |
|---|---|
| RPT-01 | An Administrator, Analyst, or Super Admin can request a report for a `completed` job in `xlsx`, `csv`, or `pdf` format. Non-completed jobs return `409 report_requires_completed_job`. |
| RPT-02 | Reports are generated synchronously from stored job snapshots, results, details, and exceptions. Generation never re-runs reconciliation or reads source files. |
| RPT-03 | Every report includes: report ID, reconciliation job ID, job name, scenario, execution date, generation timestamp and generator, organization, dataset A and B metadata (name, original filename, format, rows, columns, SHA-256), total records processed, every classification count, total result groups, success rate, configuration snapshot, exception details, and a summary. |
| RPT-04 | XLSX reports contain Summary, Results, Details, Exceptions, and Configuration sheets. CSV reports contain a flattened row-per-detail export with summary columns repeated and one row per result that has no details (for example missing records). |
| RPT-05 | PDF reports contain the summary, configuration overview, and an exception detail table capped at the configured limit (default 500 lines) with an explicit truncation notice when applied; `row_limit_applied` records the cap. |
| RPT-06 | All untrusted text exported to XLSX or CSV is protected against spreadsheet formula injection by prefixing dangerous leading characters (`=`, `+`, `-`, `@`, tab, carriage return) with an apostrophe. |
| RPT-07 | Generated files are stored with server-generated names outside the web root; the database stores metadata and a storage key. Downloads stream the file with the correct content type and `Content-Disposition` filename. |
| RPT-08 | The report library lists reports in the active organization with filters for creation date range, job status, format, report status, and job; supports sorting and pagination. A Super Admin views another organization's reports by selecting that organization as the active scope; there is no cross-organization report query parameter. |
| RPT-09 | Reports can be downloaded by any member of the report's organization (including Viewer) and by a Super Admin after selecting that organization as the active scope. Download is audit-logged. A `failed` report row has no file and returns `409 report_not_available`. |
| RPT-10 | Report generation failures are recorded as a `failed` report row with a safe error message and audit log entry, and return `500 report_generation_failed` with a request ID. No partial file remains. |

### 5.9 Audit logs and notifications (AUD)

| ID | Requirement |
|---|---|
| AUD-01 | Security-relevant and business-relevant actions listed in [05-api-blueprint.md](05-api-blueprint.md) produce an `audit_logs` row in the same database transaction as the mutation, except for authentication failures and rate-limit rejections which are logged independently. |
| AUD-02 | Audit entries include organization where applicable, actor (nullable for system/anonymous), action, entity type/id, human-readable summary, JSON metadata, IP address, user agent, request ID, and UTC timestamp. They never include passwords, password hashes, JWTs, CSRF tokens, or file contents. |
| AUD-03 | Audit logs are append-only and are viewable by Super Admin (platform or selected org) and by Administrators for their organization, with filters and pagination. No update or delete endpoint exists. |
| AUD-04 | Notification delivery attempts are recorded in `notification_logs` with event type, recipient, subject, payload, status (`queued` while an attempt is in progress, then terminal `sent`, `failed`, or `skipped`), provider message ID when available, safe error text, and timestamps. No record is left `queued` after the dispatch call finishes, and no record is marked `sent` unless the SMTP server accepted it. |

### 5.10 Security requirements (SEC)

| ID | Requirement |
|---|---|
| SEC-01 | Passwords are hashed with Argon2id and never logged or returned by any endpoint. |
| SEC-02 | All tenant-owned queries filter by the authorized `organization_id`; cross-tenant IDs are treated as not found or forbidden and never leak record contents. |
| SEC-03 | All database access uses SQLAlchemy parameter binding. Dynamic sort/filter columns come from explicit allowlists. |
| SEC-04 | File uploads are validated for size (while streaming), type, structure, and limits; filenames are never used as storage paths. |
| SEC-05 | Secrets and credentials come from environment variables; no real secret is committed. The application refuses to start in production with a missing or short `SECRET_KEY`. |
| SEC-06 | Sensitive endpoints are rate-limited using a database-backed fixed-window counter keyed by HMAC-hashed identifiers: login/token 5 per minute per IP+email and 30 per minute per IP; registration 5 per hour per IP; password change 5 per 15 minutes per user; dataset upload 30 per hour per user; reconciliation creation 30 per hour per user; report creation 60 per hour per user. Exceeding a limit returns `429 rate_limited` with `Retry-After`. |
| SEC-07 | Error responses use a consistent envelope and never expose stack traces, SQL, filesystem paths, or internal exception messages in production. |
| SEC-08 | CSRF protection is enforced for cookie-authenticated unsafe requests; CORS allows only configured origins and credentials. |
| SEC-09 | The web tier sends security headers: strict CSP (no inline scripts), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, frame-ancestors denial, and HSTS when TLS is enabled. |
| SEC-10 | Uploaded and generated files are not directly reachable by URL; all downloads go through authenticated API endpoints. |
| SEC-11 | The OpenAPI documentation endpoints can be disabled with configuration in production. |
| SEC-12 | Tokens are revoked on logout (`jti` denylist) and all sessions are invalidated on password change or deactivation (`token_version`). |
| SEC-13 | Access tokens are never stored in `localStorage` or `sessionStorage` by the frontend. |
| SEC-14 | Dependencies are pinned to fixed versions for reproducible builds; `.env` is git-ignored and `.env.example` contains placeholders only. |

### 5.11 User interface requirements (UI)

| ID | Requirement |
|---|---|
| UI-01 | The application provides the 14 pages specified in [05-ui-blueprint.md](05-ui-blueprint.md): Login, Registration, Dashboard, Organization Management, Dataset Management, Dataset Upload, Column Mapping, Reconciliation Configuration, Reconciliation Results, Exception Management, Report Management, User Management, Audit Logs, Account Settings. |
| UI-02 | A persistent sidebar navigates the authenticated workspace; navigation items and action buttons are hidden or disabled when the current role lacks permission. Backend authorization remains the source of truth. |
| UI-03 | An organization switcher in the top bar lists accessible organizations and stores the selected organization ID. Every org-scoped API request sends `X-Organization-Id`. |
| UI-04 | Light and dark themes are supported, persisted in `localStorage`, default to the operating-system preference, and switch charts, tables, badges, and forms consistently. |
| UI-05 | Layouts are usable from 360 px-wide mobile screens through wide desktop monitors. Tables scroll horizontally; the sidebar becomes an off-canvas drawer on small screens. |
| UI-06 | Forms use visible labels, inline validation messages, focus states, keyboard-operable dialogs, and disabled/loading button states during submission. |
| UI-07 | Statuses are communicated by icon/text as well as color. Charts expose accessible labels and data summaries. Target conformance: WCAG 2.1 AA for contrast, focus, and semantics. |
| UI-08 | All API-derived content is rendered with text-safe DOM APIs or escaping; untrusted values are never interpolated into `innerHTML`. |
| UI-09 | Empty, loading, and error states exist for every data view; 401 responses redirect to Login; 403/404/409 errors show actionable messages. |
| UI-10 | The UI shows clear notices that reconciliation never modifies source data, that a job is processing asynchronously, and when a PDF report has truncated detail lines. |

### 5.12 Operations and platform (OPS)

| ID | Requirement |
|---|---|
| OPS-01 | `GET /health` (liveness) and `GET /ready` (database connectivity) are available without authentication, outside `/api/v1`. |
| OPS-02 | Requests carry or receive an `X-Request-ID`; structured JSON logs include request ID, method, path, status, duration, and user/organization IDs when known. Secrets and tokens are redacted. |
| OPS-03 | Configuration is loaded from environment variables with validation at startup. Upload size, row/column/cell limits, rate limits, token lifetime, worker timing, SMTP, and PDF cap are configurable. |
| OPS-04 | A CLI bootstrap command creates or promotes a Super Admin by email, prompting for a password if not supplied, without storing the password in shell history by default. |
| OPS-05 | Expired revoked-token rows and old rate-limit windows are cleaned up by the worker. |
| OPS-06 | Alembic migrations run as a dedicated deployment step; API and worker do not auto-migrate concurrently. |
| OPS-07 | A production-style Docker Compose deployment runs MySQL, migrations, API, worker, and Nginx, with persistent volumes for database, uploads, and reports. |

---

## 6. Business rules

| ID | Rule |
|---|---|
| BR-01 | A job, its results, and its exceptions always belong to exactly one organization; both datasets and the mapping used must belong to that same organization. |
| BR-02 | Uploaded files are immutable. All normalization and parsing for comparison happens in memory. |
| BR-03 | A job's configuration is snapshotted at creation. Later edits to mappings or datasets never affect an existing job. |
| BR-04 | A completed job stores exactly one result group per distinct valid key, plus one invalid result per row whose key is unusable. Every input row appears in exactly one result group. |
| BR-05 | Classification precedence is fixed: invalid key → duplicate → missing side → invalid field → mismatched → matched. |
| BR-06 | Only `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, and `unprocessed` results create exceptions. `matched` results never do. |
| BR-07 | Datasets referenced by any job cannot be deleted. Jobs, results, exceptions, comments, history, audit logs, and reports cannot be deleted through the API. |
| BR-08 | Errors and logs never expose raw SQL, stack traces, filesystem paths, secrets, or uploaded file contents. |
| BR-09 | Rate limits apply before expensive work (password hashing, file processing, report generation). |
| BR-10 | `success_rate = null` is distinct from `0.00%`; the UI shows “— ” when no evaluated results exist. |

---

## 7. Non-functional requirements

### 7.1 Security and privacy

| ID | Requirement |
|---|---|
| NFR-SEC-01 | Authorization is enforced server-side on every endpoint; UI hiding is never relied upon. |
| NFR-SEC-02 | Tenant isolation is enforced both in service queries and by tests that attempt cross-organization access for every resource type. |
| NFR-SEC-03 | The application is designed against the OWASP ASVS Level 1 baseline for authentication, session management, access control, input validation, and error handling. |
| NFR-SEC-04 | No sensitive value (password, hash, JWT, CSRF token, SMTP password, database URL credentials) appears in logs, audit metadata, API responses, or error envelopes. |
| NFR-SEC-05 | Uploaded and generated files live outside the static web root and are served only through authorized streaming endpoints. |

### 7.2 Performance and capacity

| ID | Requirement |
|---|---|
| NFR-PERF-01 | Default limits: 25 MB per upload, 100,000 rows per dataset, 100 columns, 32,767 characters per cell, 50 mapped fields, 200 MB XLSX uncompressed size, 200-character search terms, and 100 items per page (default 20). |
| NFR-PERF-02 | Reference target on a small deployment (2 vCPU API, 2 vCPU worker, 4 GB RAM database): a 10,000-row job completes in under 60 seconds; a 100,000-row job completes in under 5 minutes, excluding worker queue delay. |
| NFR-PERF-03 | Standard paginated list/detail API endpoints target p95 under 500 ms at 50,000 stored results for a job and moderate concurrency; dashboard target p95 under 1 second with 200 jobs and 50,000 exceptions. These targets exclude upload, preview parsing, report generation, and job execution. |
| NFR-PERF-04 | List endpoints are paginated (default 20, maximum 100 items). Result detail rows are fetched in batches (no N+1 queries per result). |
| NFR-PERF-05 | Database indexes cover tenant scoping, job/classification filtering, exception workflow filters, audit timeline queries, and worker queue claiming. |

### 7.3 Reliability and data integrity

| ID | Requirement |
|---|---|
| NFR-REL-01 | Multi-step mutations (registration, job creation snapshot, job finalization, exception updates) execute in a single database transaction. |
| NFR-REL-02 | Filesystem and database consistency is preserved: temp files are cleaned up on failure; report and upload rows are not committed unless the associated file exists. |
| NFR-REL-03 | Job processing and finalization are idempotent and ownership-checked: retries recompute from immutable inputs and snapshots, and finalization verifies status, worker ID, and attempt number so a stale worker cannot overwrite or duplicate results committed by another attempt. |
| NFR-REL-04 | Database backups and volume backups can be taken consistently; restore steps are documented in Phase 12. |
| NFR-REL-05 | UTC is used for all stored and transmitted timestamps; the API emits ISO 8601 timestamps with `Z`. |

### 7.4 Usability, accessibility, and design

| ID | Requirement |
|---|---|
| NFR-UX-01 | The UI follows the design direction in [05-ui-blueprint.md](05-ui-blueprint.md), with consistent tokens, spacing scale, typography, status language, and feedback patterns. |
| NFR-UX-02 | Accessibility target is WCAG 2.1 AA: keyboard navigation, visible focus, semantic landmarks, labelled controls, 4.5:1 text contrast, non-color status cues, reduced-motion respect. |
| NFR-UX-03 | Primary workflows (upload → map → reconcile → investigate → report) are reachable with clear next actions and no dead ends. |
| NFR-UX-04 | The interface supports current evergreen Chrome, Edge, Firefox, and Safari at widths from 360 px to 1920 px. |

### 7.5 Maintainability and quality

| ID | Requirement |
|---|---|
| NFR-MAIN-01 | Layered modules: routers (HTTP) → services (business/transactions) → models (persistence); the reconciliation engine and comparison parsers are pure modules with no FastAPI, SQLAlchemy, or filesystem imports. |
| NFR-MAIN-02 | Schemas are Pydantic v2 models with explicit field validation; configuration is a validated settings object, not scattered environment reads. |
| NFR-MAIN-03 | All API errors use the standard envelope and stable machine-readable codes. |
| NFR-MAIN-04 | Automated tests are executable with a single command and include unit tests for the reconciliation engine, service/security tests, and MySQL-backed integration tests. |
| NFR-MAIN-05 | Tests in the final state meet the coverage targets in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md). A requirement is not “done” unless its tests have actually been executed successfully. |

### 7.6 Observability

| ID | Requirement |
|---|---|
| NFR-OBS-01 | API and worker emit structured logs to stdout with correlation identifiers and no sensitive payloads. |
| NFR-OBS-02 | Job lifecycle events are visible in audit logs and job timestamps; every attempt and retry is preserved with a safe failure type, reason code, message, and attempt count. |
| NFR-OBS-03 | `/health` and `/ready` support container orchestration checks. |

---

## 8. Glossary

| Term | Meaning |
|---|---|
| **Active organization** | The organization selected by `X-Organization-Id` for the current request. |
| **Business key** | One or more mapped fields whose normalized combination identifies a record across datasets. |
| **Classification** | One of `matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, `unprocessed`. |
| **Dataset A / Dataset B** | The two uploaded datasets in a reconciliation; A is the left/source side, B is the right/target side. “Missing in A” means present only in B. |
| **Detail row** | A field-level or record-level explanation attached to a result group. |
| **Exception** | The investigable workflow item created for each non-matched result group. |
| **Ignored column** | A column present in a dataset but not referenced by the applied mapping. |
| **Mapping profile** | A reusable set of field pairs and comparison rules. |
| **Result group** | One classification outcome for a single distinct normalized key (or one invalid-key row). Duplicate keys produce one group containing multiple rows. |
| **Snapshot** | A JSON copy of configuration or dataset metadata stored on a job so history is reproducible. |
| **Success rate** | Matched result groups divided by all result groups of completed jobs, as a percentage. |
| **UOM** | Unit of measure; not used as an abbreviation in this project. |

---

## 9. Requirement coverage summary

| Area | Requirement IDs | Count |
|---|---|---:|
| Authentication and account | AUTH-01 … AUTH-14 | 14 |
| Organizations and memberships | ORG-01 … ORG-11 | 11 |
| Dataset management | DATA-01 … DATA-14 | 14 |
| Column mappings | MAP-01 … MAP-09 | 9 |
| Reconciliation | REC-01 … REC-16 | 16 |
| Exceptions | EXC-01 … EXC-11 | 11 |
| Dashboard | DASH-01 … DASH-07 | 7 |
| Reports | RPT-01 … RPT-10 | 10 |
| Audit and notifications | AUD-01 … AUD-04 | 4 |
| Security | SEC-01 … SEC-14 | 14 |
| User interface | UI-01 … UI-10 | 10 |
| Operations | OPS-01 … OPS-07 | 7 |
| Business rules | BR-01 … BR-10 | 10 |
| Non-functional | NFR-* | 27 |

Every requirement above is traced to a planned test group or gate in [06-delivery-and-test-plan.md](06-delivery-and-test-plan.md).
