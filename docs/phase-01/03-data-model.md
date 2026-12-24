# 03 — Data Model and Database Design

> **Phase 1 deliverable** · Target database: MySQL 8.4 LTS (8.0+ compatible), InnoDB, `utf8mb4`  
> This document is the authoritative schema contract for Phase 2 and all Alembic migrations.

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Engine / charset | InnoDB; `utf8mb4`; collation `utf8mb4_0900_ai_ci` for general text. Hash and token columns that are compared exactly use `CHARACTER SET ascii COLLATE ascii_bin`. |
| Primary keys | `BIGINT` auto-increment, signed, named `id`. |
| Foreign keys | Same type as the referenced primary key; named `fk_<table>_<column>`. |
| Timestamps | `DATETIME(6)` stored in UTC. `created_at` defaults to `CURRENT_TIMESTAMP(6)`; `updated_at` defaults to `CURRENT_TIMESTAMP(6)` and is set by the ORM on update. Immutable tables have only `created_at` (or `revoked_at`/`sent_at`). The application supplies UTC values explicitly so tests never depend on server time zone. |
| Booleans | `TINYINT(1)` mapped as SQL `BOOLEAN`. |
| Enumerations | `VARCHAR(n)` + named `CHECK` constraint, not MySQL `ENUM`. Easier to evolve with Alembic and portable to other SQL backends. Allowed values are listed in [section 3](#3-enumerations). |
| JSON | Used only for bounded configuration, metadata, summaries, row-number lists, and notification payloads. Never for dataset rows, result sets, or report contents. |
| Money / tolerance | `DECIMAL`; Python `Decimal` end-to-end. `numeric_tolerance` is `DECIMAL(21,6)`. |
| Long cell values | `MEDIUMTEXT` for result detail values because a 32,767-character cell can exceed the 65,535-byte `TEXT` limit in `utf8mb4`. |
| Naming | Tables snake_case plural. Constraints: `pk_`, `fk_`, `uq_`, `ix_`, `ck_`. SQLAlchemy naming convention enforces this in Phase 2. |
| Deletion | No soft-delete columns. Audit and evidence tables are append-only and have no delete API. Where deletion is allowed, `ON DELETE` rules are stated explicitly. |
| Search | Case-insensitive `LIKE` on MySQL `utf8mb4_0900_ai_ci`; search inputs are escaped for `%` and `_` before use. |

**Tenant-owned tables** carry a non-null `organization_id`: `datasets`, `column_mappings`, `reconciliation_jobs`, `reconciliation_attempts`, `reconciliation_results`, `reconciliation_details`, `exceptions`, `exception_comments`, `exception_history`, `reports`. `audit_logs` and `notification_logs` carry a nullable `organization_id` because platform-level events (for example, a failed login for an unknown email) may not belong to an organization.

---

## 2. Entity-relationship diagrams

The model is split into three diagrams for readability. Together they contain all 19 tables.

### 2.1 Identity, tenancy, and datasets

```mermaid
erDiagram
    USERS ||--o{ ORGANIZATIONS : creates
    USERS ||--o{ ORGANIZATION_MEMBERS : joins
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    ORGANIZATIONS ||--o{ DATASETS : owns
    USERS ||--o{ DATASETS : uploads
    DATASETS ||--|{ DATASET_COLUMNS : describes
    ORGANIZATIONS ||--o{ COLUMN_MAPPINGS : owns
    USERS ||--o{ COLUMN_MAPPINGS : creates
    COLUMN_MAPPINGS ||--|{ COLUMN_MAPPING_FIELDS : contains

    USERS {
        bigint id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        varchar system_role
        boolean is_active
        int token_version
    }
    ORGANIZATIONS {
        bigint id PK
        varchar name
        varchar slug UK
        bigint created_by_id FK
    }
    ORGANIZATION_MEMBERS {
        bigint id PK
        bigint organization_id FK
        bigint user_id FK
        varchar role
    }
    DATASETS {
        bigint id PK
        bigint organization_id FK
        varchar name
        varchar storage_key UK
        varchar file_format
        char file_sha256
        int row_count
        int column_count
        bigint uploaded_by_id FK
    }
    DATASET_COLUMNS {
        bigint id PK
        bigint dataset_id FK
        varchar name
        int position
        varchar inferred_type
        int empty_count
        int distinct_count
        json type_counts
    }
    COLUMN_MAPPINGS {
        bigint id PK
        bigint organization_id FK
        varchar name
        varchar scenario
        bigint created_by_id FK
    }
    COLUMN_MAPPING_FIELDS {
        bigint id PK
        bigint mapping_id FK
        varchar dataset_a_column
        varchar dataset_b_column
        boolean is_key
        varchar comparison_type
        boolean normalize_case
        boolean normalize_whitespace
        boolean is_required
        decimal numeric_tolerance
        json date_formats
        int position
    }
```

### 2.2 Reconciliation, exceptions, and reports

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ RECONCILIATION_JOBS : runs
    USERS ||--o{ RECONCILIATION_JOBS : creates
    DATASETS ||--o{ RECONCILIATION_JOBS : "dataset A"
    DATASETS ||--o{ RECONCILIATION_JOBS : "dataset B"
    COLUMN_MAPPINGS |o--o{ RECONCILIATION_JOBS : "snapshotted by"
    RECONCILIATION_JOBS ||--o{ RECONCILIATION_ATTEMPTS : "attempted as"
    ORGANIZATIONS ||--o{ RECONCILIATION_ATTEMPTS : scopes
    RECONCILIATION_JOBS ||--o{ RECONCILIATION_RESULTS : produces
    RECONCILIATION_RESULTS ||--o{ RECONCILIATION_DETAILS : explains
    RECONCILIATION_JOBS ||--o{ EXCEPTIONS : generates
    RECONCILIATION_RESULTS ||--o| EXCEPTIONS : "one if non-matched"
    USERS |o--o{ EXCEPTIONS : "assigned to"
    EXCEPTIONS ||--o{ EXCEPTION_COMMENTS : has
    EXCEPTIONS ||--o{ EXCEPTION_HISTORY : tracks
    USERS |o--o{ EXCEPTION_COMMENTS : authors
    USERS |o--o{ EXCEPTION_HISTORY : acts
    RECONCILIATION_JOBS ||--o{ REPORTS : "reported in"
    USERS ||--o{ REPORTS : generates
    ORGANIZATIONS ||--o{ REPORTS : owns
    ORGANIZATIONS ||--o{ RECONCILIATION_RESULTS : scopes
    ORGANIZATIONS ||--o{ EXCEPTIONS : scopes

    RECONCILIATION_JOBS {
        bigint id PK
        bigint organization_id FK
        bigint dataset_a_id FK
        bigint dataset_b_id FK
        bigint mapping_id FK
        bigint created_by_id FK
        varchar status
        json config_snapshot
        json dataset_a_snapshot
        json dataset_b_snapshot
        int attempt_count
        int retry_count
        datetime next_attempt_at
        int matched_count
        int mismatched_count
        decimal success_rate
    }
    RECONCILIATION_ATTEMPTS {
        bigint id PK
        bigint organization_id FK
        bigint job_id FK
        tinyint attempt_number
        varchar worker_id
        varchar status
        datetime started_at
        datetime finished_at
        varchar failure_reason_code
        int retry_delay_seconds
        datetime next_attempt_at
    }
    RECONCILIATION_RESULTS {
        bigint id PK
        bigint organization_id FK
        bigint job_id FK
        text record_key
        char record_key_hash UK
        varchar classification
        int difference_count
        json row_numbers_a
        json row_numbers_b
    }
    RECONCILIATION_DETAILS {
        bigint id PK
        bigint organization_id FK
        bigint result_id FK
        varchar field_name
        varchar detail_type
        mediumtext dataset_a_value
        mediumtext dataset_b_value
        varchar difference_description
    }
    EXCEPTIONS {
        bigint id PK
        bigint organization_id FK
        bigint job_id FK
        bigint result_id FK
        varchar category
        varchar status
        varchar title
        bigint assignee_id FK
        datetime resolved_at
        datetime closed_at
    }
    EXCEPTION_COMMENTS {
        bigint id PK
        bigint organization_id FK
        bigint exception_id FK
        bigint author_id FK
        text body
    }
    EXCEPTION_HISTORY {
        bigint id PK
        bigint organization_id FK
        bigint exception_id FK
        bigint actor_id FK
        varchar action
        varchar from_value
        varchar to_value
        text note
    }
    REPORTS {
        bigint id PK
        bigint organization_id FK
        bigint job_id FK
        varchar format
        varchar status
        varchar storage_key UK
        varchar download_filename
        bigint file_size_bytes
        bigint generated_by_id FK
    }
```

### 2.3 Governance, notifications, and operational tables

```mermaid
erDiagram
    ORGANIZATIONS |o--o{ AUDIT_LOGS : scopes
    USERS |o--o{ AUDIT_LOGS : acts
    ORGANIZATIONS |o--o{ NOTIFICATION_LOGS : scopes
    USERS |o--o{ NOTIFICATION_LOGS : receives
    USERS ||--o{ REVOKED_TOKENS : revokes

    AUDIT_LOGS {
        bigint id PK
        bigint organization_id FK
        bigint actor_user_id FK
        varchar action
        varchar entity_type
        varchar entity_id
        varchar summary
        json metadata
        varchar request_id
    }
    NOTIFICATION_LOGS {
        bigint id PK
        bigint organization_id FK
        bigint user_id FK
        varchar channel
        varchar event_type
        varchar recipient_email
        varchar status
        datetime sent_at
    }
    REVOKED_TOKENS {
        char jti PK
        bigint user_id FK
        datetime expires_at
        datetime revoked_at
    }
    RATE_LIMIT_COUNTERS {
        bigint id PK
        char key_hash
        varchar bucket
        datetime window_start
        int attempt_count
    }
```

`rate_limit_counters` has no foreign keys and therefore no relationship edges.

---

## 3. Enumerations

| Enum name | Allowed values | Used by |
|---|---|---|
| `system_role` | `super_admin`, `user` | `users.system_role` |
| `member_role` | `administrator`, `analyst`, `viewer` | `organization_members.role` |
| `file_format` | `csv`, `xlsx` | `datasets.file_format` |
| `inferred_type` | `integer`, `decimal`, `boolean`, `date`, `string`, `empty` | `dataset_columns.inferred_type` |
| `scenario` | `employee`, `financial`, `inventory`, `customer`, `custom` | `column_mappings.scenario`, `reconciliation_jobs.scenario` |
| `comparison_type` | `string`, `number`, `date`, `boolean` | `column_mapping_fields.comparison_type` |
| `job_status` | `queued`, `running`, `completed`, `failed` | `reconciliation_jobs.status` |
| `attempt_status` | `running`, `completed`, `failed_transient`, `failed_permanent` | `reconciliation_attempts.status` |
| `classification` | `matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, `unprocessed` | `reconciliation_results.classification` |
| `detail_type` | `value_mismatch`, `invalid_value`, `duplicate_key`, `record_error`, `unprocessed` | `reconciliation_details.detail_type` |
| `exception_category` | `field_mismatch`, `missing_in_a`, `missing_in_b`, `duplicate_key`, `invalid_data`, `unprocessed` | `exceptions.category` |
| `exception_status` | `open`, `in_progress`, `resolved`, `reopened`, `closed` | `exceptions.status` |
| `exception_history_action` | `created`, `assigned`, `unassigned`, `status_changed`, `commented` | `exception_history.action` |
| `report_format` | `xlsx`, `csv`, `pdf` | `reports.format` |
| `report_status` | `ready`, `failed` | `reports.status` |
| `notification_channel` | `email` | `notification_logs.channel` |
| `notification_status` | `queued`, `sent`, `failed`, `skipped` | `notification_logs.status` |

### 3.1 Classification-to-exception mapping

| `reconciliation_results.classification` | `exceptions.category` | Exception created? |
|---|---|---|
| `matched` | — | No |
| `mismatched` | `field_mismatch` | Yes |
| `missing_in_a` | `missing_in_a` | Yes |
| `missing_in_b` | `missing_in_b` | Yes |
| `duplicate` | `duplicate_key` | Yes |
| `invalid` | `invalid_data` | Yes |
| `unprocessed` | `unprocessed` | Yes |

---

## 4. Table dictionary

### 4.1 `users`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_users`. |
| `email` | VARCHAR(255) | No | — | Stored trimmed and lowercased. Unique `uq_users_email`. |
| `password_hash` | VARCHAR(255) | No | — | Argon2id encoded hash. Never returned by any schema. |
| `full_name` | VARCHAR(150) | No | — | Trimmed. |
| `system_role` | VARCHAR(20) | No | `'user'` | `ck_users_system_role`. |
| `is_active` | BOOLEAN | No | `TRUE` | Deactivated users cannot authenticate. |
| `token_version` | INT | No | `0` | `ck_users_token_version` (`>= 0`). Incremented on password change and deactivation. |
| `last_login_at` | DATETIME(6) | Yes | `NULL` | Updated on successful login/token issuance. |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes: `uq_users_email (email)`, `ix_users_system_role_active (system_role, is_active)`.

Delete behavior: users are never hard-deleted by the application. Historical FKs use `ON DELETE RESTRICT` or `ON DELETE SET NULL` as noted per table so manual administrative deletion cannot silently destroy evidence.

### 4.2 `organizations`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_organizations`. |
| `name` | VARCHAR(150) | No | — | Trimmed; not globally unique. |
| `slug` | VARCHAR(120) | No | — | Lowercase URL-safe slug generated at creation; unique `uq_organizations_slug`; immutable. |
| `description` | VARCHAR(500) | Yes | `NULL` | |
| `created_by_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes: `uq_organizations_slug (slug)`, `ix_organizations_created_by (created_by_id)`.

Delete behavior: no delete API. Child memberships cascade if an organization is removed manually; all business tables restrict deletion.

### 4.3 `organization_members`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_organization_members`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE CASCADE`. |
| `user_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE CASCADE`. |
| `role` | VARCHAR(20) | No | — | `ck_org_members_role`. Never `super_admin`. |
| `created_at` | DATETIME(6) | No | current timestamp | Membership start. |
| `updated_at` | DATETIME(6) | No | current timestamp | Role change timestamp. |

Indexes: `uq_org_members_org_user (organization_id, user_id)`, `ix_org_members_user (user_id)`, `ix_org_members_org_role (organization_id, role)`.

### 4.4 `datasets`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_datasets`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `name` | VARCHAR(150) | No | — | User-facing name; defaults to the original filename stem. |
| `description` | VARCHAR(500) | Yes | `NULL` | |
| `original_filename` | VARCHAR(255) | No | — | Client filename sanitized of path components, retained for display only. |
| `storage_key` | VARCHAR(255) | No | — | Relative path under `DATA_DIR`, e.g. `uploads/org_12/<uuid>.csv`. Unique `uq_datasets_storage_key`. |
| `file_format` | VARCHAR(10) | No | — | `ck_datasets_file_format` (`csv`, `xlsx`). |
| `mime_type` | VARCHAR(100) | No | — | Server-detected: `text/csv` or `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`. |
| `file_size_bytes` | BIGINT | No | — | `ck_datasets_file_size` (`> 0`). |
| `file_sha256` | CHAR(64) ASCII | No | — | Hex SHA-256 of stored bytes. |
| `sheet_name` | VARCHAR(100) | Yes | `NULL` | First worksheet name for XLSX; null for CSV. |
| `row_count` | INT | No | — | Data rows excluding header; `ck_datasets_row_count` (`>= 0`). |
| `column_count` | INT | No | — | `ck_datasets_column_count` (`> 0`). |
| `exact_duplicate_group_count` | INT | No | `0` | Number of groups of identical full rows with more than one member; `ck_datasets_duplicate_counts` (`>= 0`). |
| `exact_duplicate_row_count` | INT | No | `0` | Extra rows beyond the first in those groups; same check `>= 0`. |
| `validation_summary` | JSON | Yes | `NULL` | Warnings, empty cell total, duplicate sample row numbers, format notes. Never contains full data. |
| `uploaded_by_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `created_at` | DATETIME(6) | No | current timestamp | Upload timestamp. |
| `updated_at` | DATETIME(6) | No | current timestamp | Metadata edits only. |

Indexes: `uq_datasets_storage_key (storage_key)`, `ix_datasets_org_created (organization_id, created_at)`, `ix_datasets_org_sha (organization_id, file_sha256)`, `ix_datasets_uploaded_by (uploaded_by_id)`.

Delete behavior: `dataset_columns` cascade with dataset deletion; `reconciliation_jobs.dataset_a_id` / `dataset_b_id` are `ON DELETE RESTRICT`, enforced by the service as `409 dataset_in_use`. The stored file is deleted after the DB commit; if file deletion fails, the orphan is logged for maintenance (no database row points to a missing file).

### 4.5 `dataset_columns`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_dataset_columns`. |
| `dataset_id` | BIGINT | No | — | FK → `datasets.id`, `ON DELETE CASCADE`. |
| `name` | VARCHAR(200) | No | — | Trimmed header name, original casing. |
| `position` | INT | No | — | 1-based column order; `ck_dataset_columns_position` (`> 0`). |
| `inferred_type` | VARCHAR(20) | No | — | `ck_dataset_columns_inferred_type`. |
| `empty_count` | INT | No | — | Empty cells; `ck_dataset_columns_empty_count` (`>= 0`). |
| `distinct_count` | INT | No | — | Distinct non-empty raw values; `ck_dataset_columns_distinct_count` (`>= 0`). |
| `type_counts` | JSON | No | — | Counts of values classified as integer/decimal/date/boolean/string under the profiling rules in [04-reconciliation-spec.md](04-reconciliation-spec.md). |
| `sample_values` | JSON | No | — | Up to five distinct non-empty sample values (each truncated to 200 characters). |
| `created_at` | DATETIME(6) | No | current timestamp | |

Indexes: `uq_dataset_columns_dataset_name (dataset_id, name)`, `uq_dataset_columns_dataset_position (dataset_id, position)`.

### 4.6 `column_mappings`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_column_mappings`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `name` | VARCHAR(150) | No | — | Unique per organization. |
| `description` | VARCHAR(500) | Yes | `NULL` | |
| `scenario` | VARCHAR(30) | No | `'custom'` | `ck_column_mappings_scenario`. |
| `created_by_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes: `uq_column_mappings_org_name (organization_id, name)`, `ix_column_mappings_org_updated (organization_id, updated_at)`, `ix_column_mappings_created_by (created_by_id)`.

Delete behavior: mapping fields cascade; `reconciliation_jobs.mapping_id` becomes `NULL` (`ON DELETE SET NULL`) while the job keeps its configuration snapshot.

### 4.7 `column_mapping_fields`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_column_mapping_fields`. |
| `mapping_id` | BIGINT | No | — | FK → `column_mappings.id`, `ON DELETE CASCADE`. |
| `dataset_a_column` | VARCHAR(200) | No | — | Exact Dataset A column name. |
| `dataset_b_column` | VARCHAR(200) | No | — | Exact Dataset B column name. |
| `is_key` | BOOLEAN | No | `FALSE` | Part of the composite business key. |
| `comparison_type` | VARCHAR(20) | No | — | `ck_mapping_fields_type` (`string`, `number`, `date`, `boolean`). |
| `normalize_case` | BOOLEAN | No | `FALSE` | Casefold before comparison (string/key fields). |
| `normalize_whitespace` | BOOLEAN | No | `TRUE` | Trim and collapse whitespace runs. |
| `is_required` | BOOLEAN | No | `FALSE` | Empty value in a non-missing paired record becomes `invalid`. |
| `numeric_tolerance` | DECIMAL(21,6) | Yes | `NULL` | Only for `number`. Non-negative. |
| `date_formats` | JSON | Yes | `NULL` | Only for `date`. Array of 1–10 `strptime` patterns from the supported directive set. |
| `position` | INT | No | — | 1-based order; key fields are ordered by `position`. `ck_mapping_fields_position` (`> 0`). |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes and constraints:

- `uq_mapping_fields_a (mapping_id, dataset_a_column)`
- `uq_mapping_fields_b (mapping_id, dataset_b_column)`
- `uq_mapping_fields_position (mapping_id, position)`
- `ck_mapping_fields_tolerance`: `(numeric_tolerance IS NULL) OR (comparison_type = 'number' AND numeric_tolerance >= 0)`
- `ck_mapping_fields_dates`: `(date_formats IS NULL) OR (comparison_type = 'date')`
- `ck_mapping_fields_key_string`: `(is_key = FALSE) OR (comparison_type = 'string')`

Cross-row rules (at least one key field, 1–50 fields, scenario/option compatibility) are enforced by the mapping service because SQL `CHECK` constraints cannot reference other rows.

### 4.8 `reconciliation_jobs`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_reconciliation_jobs`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `name` | VARCHAR(150) | No | — | Job name. |
| `scenario` | VARCHAR(30) | No | — | Copied from the mapping at creation; `ck_reconciliation_jobs_scenario`. |
| `dataset_a_id` | BIGINT | No | — | FK → `datasets.id`, `ON DELETE RESTRICT`. |
| `dataset_b_id` | BIGINT | No | — | FK → `datasets.id`, `ON DELETE RESTRICT`. |
| `mapping_id` | BIGINT | Yes | `NULL` | FK → `column_mappings.id`, `ON DELETE SET NULL`. Informational link only; snapshot is authoritative. |
| `created_by_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `status` | VARCHAR(20) | No | `'queued'` | `ck_reconciliation_jobs_status`. |
| `config_snapshot` | JSON | No | — | Full mapping configuration at creation ([section 6.1](#61-config_snapshot)). |
| `dataset_a_snapshot` | JSON | No | — | Dataset A metadata at creation ([section 6.2](#62-dataset_a_snapshot-and-dataset_b_snapshot)). |
| `dataset_b_snapshot` | JSON | No | — | Dataset B metadata at creation. |
| `attempt_count` | TINYINT | No | `0` | Total worker claims started; range 0–4; `ck_reconciliation_jobs_attempt_count`. |
| `retry_count` | TINYINT | No | `0` | Automatic retries scheduled; range 0–3; `ck_reconciliation_jobs_retry_count`. While queued for a retry, `attempt_count = retry_count`; after a claim, `attempt_count = retry_count + 1`. |
| `next_attempt_at` | DATETIME(6) | Yes | `NULL` | Earliest time a queued job may be claimed (creation time initially, failure/recovery time + backoff for a retry). Required when `status = 'queued'`; null otherwise (`ck_jobs_next_attempt`). |
| `worker_id` | VARCHAR(100) | Yes | `NULL` | Identifier of the worker currently owning a running job; cleared when a retry is scheduled. |
| `heartbeat_at` | DATETIME(6) | Yes | `NULL` | Set at claim and updated during processing/completion/failure; used for stale recovery. Cleared when a retry is scheduled. |
| `started_at` | DATETIME(6) | Yes | `NULL` | Last claim time; cleared when a retry is scheduled. Attempt-level start times remain in `reconciliation_attempts`. |
| `completed_at` | DATETIME(6) | Yes | `NULL` | Set when status becomes `completed`. |
| `failed_at` | DATETIME(6) | Yes | `NULL` | Set only when status becomes terminal `failed`; null during scheduled retries. |
| `error_message` | VARCHAR(1000) | Yes | `NULL` | Safe, user-readable terminal failure reason; no stack traces or paths. Cleared on claim/requeue. |
| `rows_a` | INT | Yes | `NULL` | Dataset A data row count read by the engine; set on completion. |
| `rows_b` | INT | Yes | `NULL` | Dataset B data row count; set on completion. |
| `result_count` | INT | Yes | `NULL` | Total result groups; set on completion. |
| `matched_count` | INT | No | `0` | `ck_jobs_counts` requires all seven classification counts `>= 0`; `rows_a`, `rows_b`, `result_count` are null or `>= 0`. |
| `mismatched_count` | INT | No | `0` | |
| `missing_in_a_count` | INT | No | `0` | |
| `missing_in_b_count` | INT | No | `0` | |
| `duplicate_count` | INT | No | `0` | |
| `invalid_count` | INT | No | `0` | |
| `unprocessed_count` | INT | No | `0` | |
| `success_rate` | DECIMAL(5,2) | Yes | `NULL` | 0.00–100.00; set on completion (`ck_jobs_success_rate`). |
| `created_at` | DATETIME(6) | No | current timestamp | Queue creation time. |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes and constraints:

- `ck_reconciliation_jobs_scenario`: `scenario IN ('employee', 'financial', 'inventory', 'customer', 'custom')`.
- `ck_reconciliation_jobs_status`: `status IN ('queued', 'running', 'completed', 'failed')`.
- `ck_jobs_distinct_datasets`: `dataset_a_id <> dataset_b_id`.
- `ck_reconciliation_jobs_attempt_count`: `attempt_count BETWEEN 0 AND 4` (initial attempt + at most 3 retries).
- `ck_reconciliation_jobs_retry_count`: `retry_count BETWEEN 0 AND 3`.
- `ck_jobs_retry_accounting`: `(attempt_count = retry_count) OR (attempt_count = retry_count + 1)`.
- `ck_jobs_next_attempt`: `(status = 'queued' AND next_attempt_at IS NOT NULL) OR (status <> 'queued' AND next_attempt_at IS NULL)`.
- `ck_jobs_counts`: all seven classification counts `>= 0`; `rows_a`, `rows_b`, and `result_count` are null or `>= 0`.
- `ck_jobs_success_rate`: `success_rate IS NULL OR (success_rate >= 0 AND success_rate <= 100)`.
- `ix_jobs_org_created (organization_id, created_at, id)` — job list.
- `ix_jobs_org_status (organization_id, status)` — status filters.
- `ix_jobs_org_scenario_completed (organization_id, scenario, completed_at)` — dashboard trend.
- `ix_jobs_queue (status, next_attempt_at, id)` — worker claims due queued jobs in order.
- `ix_jobs_stale (status, heartbeat_at)` — stale-job recovery.
- `ix_jobs_dataset_a (dataset_a_id)`, `ix_jobs_dataset_b (dataset_b_id)`, `ix_jobs_mapping (mapping_id)`, `ix_jobs_created_by (created_by_id)`.

Delete behavior: no delete API. Results and attempts cascade on manual deletion; exceptions and reports reference jobs with `ON DELETE RESTRICT`. Jobs are retained evidence.

### 4.9 `reconciliation_attempts`

One row per processing attempt, tenant-scoped and retained as retry history. A row is inserted in the claim transaction as `running`; finalization or failure closes it in the same transaction as the job and audit update. Stale recovery closes an abandoned `running` row as `failed_transient` with reason code `worker_stale`. Rows have no update or delete API; only `running → completed|failed_transient|failed_permanent` is allowed.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_reconciliation_attempts`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. Tenant scope for audit queries. |
| `job_id` | BIGINT | No | — | FK → `reconciliation_jobs.id`, `ON DELETE CASCADE`. |
| `attempt_number` | TINYINT | No | — | 1-based attempt number matching the job's `attempt_count` at claim; range 1–4 (`ck_attempts_number`). |
| `worker_id` | VARCHAR(100) | No | — | Worker that claimed the attempt. |
| `status` | VARCHAR(20) | No | `'running'` | `ck_attempts_status`: `running`, `completed`, `failed_transient`, `failed_permanent`. |
| `started_at` | DATETIME(6) | No | — | Claim time (UTC). |
| `heartbeat_at` | DATETIME(6) | No | — | Last heartbeat while running; equals `started_at` at claim. |
| `finished_at` | DATETIME(6) | Yes | `NULL` | Set when the attempt reaches a terminal attempt outcome; null while `running`. |
| `failure_reason_code` | VARCHAR(60) | Yes | `NULL` | Stable machine-readable reason for a failed attempt (for example `worker_stale`, `db_operational_error`, `invalid_config`, `dataset_parse_error`). Required for failed statuses; null for `running`/`completed`. |
| `failure_message` | VARCHAR(1000) | Yes | `NULL` | Safe user-readable description; no stack traces, SQL, secrets, or file paths. Required for failed statuses; null for `running`/`completed`. |
| `retry_delay_seconds` | INT | Yes | `NULL` | Backoff delay applied when a retry was scheduled; positive and paired with `next_attempt_at`. Null for completed, permanent, and exhausted attempts. |
| `next_attempt_at` | DATETIME(6) | Yes | `NULL` | Scheduled retry claim time when a retry was scheduled; null otherwise. |
| `created_at` | DATETIME(6) | No | current timestamp | Row insertion time. |
| `updated_at` | DATETIME(6) | No | current timestamp | Last lifecycle transition time. |

Constraints:

- `ck_attempts_number`: `attempt_number BETWEEN 1 AND 4`.
- `ck_attempts_status`: `status IN ('running', 'completed', 'failed_transient', 'failed_permanent')`.
- `ck_attempts_heartbeat`: `heartbeat_at >= started_at`.
- `ck_attempts_running_consistency`: `status <> 'running' OR (finished_at IS NULL AND failure_reason_code IS NULL AND failure_message IS NULL AND retry_delay_seconds IS NULL AND next_attempt_at IS NULL)`.
- `ck_attempts_completed_consistency`: `status <> 'completed' OR (finished_at IS NOT NULL AND finished_at >= started_at AND failure_reason_code IS NULL AND failure_message IS NULL AND retry_delay_seconds IS NULL AND next_attempt_at IS NULL)`.
- `ck_attempts_transient_consistency`: `status <> 'failed_transient' OR (finished_at IS NOT NULL AND finished_at >= started_at AND failure_reason_code IS NOT NULL AND failure_message IS NOT NULL AND ((retry_delay_seconds IS NULL AND next_attempt_at IS NULL) OR (retry_delay_seconds IS NOT NULL AND retry_delay_seconds > 0 AND next_attempt_at IS NOT NULL AND next_attempt_at >= finished_at)))`.
- `ck_attempts_permanent_consistency`: `status <> 'failed_permanent' OR (finished_at IS NOT NULL AND finished_at >= started_at AND failure_reason_code IS NOT NULL AND failure_message IS NOT NULL AND retry_delay_seconds IS NULL AND next_attempt_at IS NULL)`.
- `ck_attempts_failure_text`: `(failure_reason_code IS NULL OR CHAR_LENGTH(TRIM(failure_reason_code)) > 0) AND (failure_message IS NULL OR CHAR_LENGTH(TRIM(failure_message)) > 0)`.

Indexes: `uq_attempts_job_number (job_id, attempt_number)` (one row per job attempt), `ix_attempts_org_started (organization_id, started_at, id)` for organization-scoped audit/history reads.

Failure classification is applied by the worker before closing a row: transient failures may schedule a retry with exponential backoff; permanent failures never do. Unknown/unclassified errors are treated as permanent.

### 4.10 `reconciliation_results`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_reconciliation_results`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. Denormalized from the job for scoped queries and indexes. |
| `job_id` | BIGINT | No | — | FK → `reconciliation_jobs.id`, `ON DELETE CASCADE`. |
| `record_key` | TEXT | Yes | `NULL` | Canonical display key: normalized key components joined by `" \| "`. `NULL` only for an invalid-key row with no usable key. |
| `record_key_hash` | CHAR(64) ASCII | Yes | `NULL` | SHA-256 of canonical key JSON; `NULL` for invalid-key rows. |
| `classification` | VARCHAR(20) | No | — | `ck_results_classification`. |
| `difference_count` | INT | No | `0` | Number of detail rows attached; `ck_results_difference_count` (`>= 0`). |
| `row_numbers_a` | JSON | Yes | `NULL` | Array of 1-based data row numbers in Dataset A for this result group. |
| `row_numbers_b` | JSON | Yes | `NULL` | Array of 1-based data row numbers in Dataset B. |
| `created_at` | DATETIME(6) | No | current timestamp | |

Indexes:

- `uq_results_job_key_hash (job_id, record_key_hash)` — one group per valid key; MySQL allows multiple `NULL` values for invalid-key rows.
- `ix_results_job_class (job_id, classification, id)` — filtered, ordered result paging.
- `ix_results_org_class (organization_id, classification)` — dashboard aggregations.
- `ix_results_job_id (job_id)` is covered by the unique index prefix.

`record_key` is not indexed directly; search uses `LIKE` within a job, which is bounded by the row limit.

### 4.11 `reconciliation_details`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_reconciliation_details`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `result_id` | BIGINT | No | — | FK → `reconciliation_results.id`, `ON DELETE CASCADE`. |
| `field_name` | VARCHAR(200) | Yes | `NULL` | Mismatched/invalid field name (Dataset A column name); null for record-level details. |
| `detail_type` | VARCHAR(30) | No | — | `ck_details_type`: `value_mismatch`, `invalid_value`, `duplicate_key`, `record_error`, `unprocessed`. |
| `dataset_a_value` | MEDIUMTEXT | Yes | `NULL` | Original Dataset A value for the field/occurrence; never a normalized value. |
| `dataset_b_value` | MEDIUMTEXT | Yes | `NULL` | Original Dataset B value. |
| `difference_description` | VARCHAR(1000) | No | — | Human-readable explanation (for example `B - A = 500.00; tolerance 0.01`). |
| `created_at` | DATETIME(6) | No | current timestamp | |

Indexes: `ix_details_result (result_id, id)`, `ix_details_org_type (organization_id, detail_type)`.

### 4.12 `exceptions`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_exceptions`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `job_id` | BIGINT | No | — | FK → `reconciliation_jobs.id`, `ON DELETE RESTRICT`. |
| `result_id` | BIGINT | No | — | FK → `reconciliation_results.id`, `ON DELETE CASCADE`. Unique `uq_exceptions_result`. |
| `category` | VARCHAR(30) | No | — | `ck_exceptions_category`. |
| `status` | VARCHAR(20) | No | `'open'` | `ck_exceptions_status`. |
| `title` | VARCHAR(255) | No | — | Generated, human-readable summary; truncated with ellipsis if needed. |
| `assignee_id` | BIGINT | Yes | `NULL` | FK → `users.id`, `ON DELETE SET NULL`. Must be an org admin/analyst member while assigned; enforced in service. |
| `resolved_at` | DATETIME(6) | Yes | `NULL` | Set when resolved; cleared on reopen. |
| `closed_at` | DATETIME(6) | Yes | `NULL` | Set when closed; cleared on reopen. |
| `created_at` | DATETIME(6) | No | current timestamp | Job completion time. |
| `updated_at` | DATETIME(6) | No | current timestamp | Last assignment/status change (not changed by comments). |

Indexes: `uq_exceptions_result (result_id)`, `ix_exceptions_org_status (organization_id, status, updated_at)`, `ix_exceptions_org_assignee (organization_id, assignee_id, status)`, `ix_exceptions_org_category (organization_id, category)`, `ix_exceptions_org_created (organization_id, created_at)`, `ix_exceptions_job (job_id)`.

Delete behavior: no delete API; comments and history cascade only on manual database deletion.

### 4.13 `exception_comments`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_exception_comments`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `exception_id` | BIGINT | No | — | FK → `exceptions.id`, `ON DELETE CASCADE`. |
| `author_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `body` | TEXT | No | — | Trimmed, 1–4,000 characters after trimming. |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | No edit API in v1; equals `created_at`. |

Index: `ix_exception_comments_exception (exception_id, created_at, id)`.

### 4.14 `exception_history`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_exception_history`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `exception_id` | BIGINT | No | — | FK → `exceptions.id`, `ON DELETE CASCADE`. |
| `actor_id` | BIGINT | Yes | `NULL` | FK → `users.id`, `ON DELETE SET NULL`. `NULL` means system (initial creation). |
| `action` | VARCHAR(30) | No | — | `ck_exception_history_action`. |
| `from_value` | VARCHAR(255) | Yes | `NULL` | Previous status or assignee user ID as a decimal string; `NULL` when not applicable or previously unassigned. |
| `to_value` | VARCHAR(255) | Yes | `NULL` | New status or assignee user ID as a decimal string; `NULL` when not applicable or unassigned. |
| `note` | TEXT | Yes | `NULL` | Required for resolve/close/reopen status changes; comment body for `commented`. |
| `created_at` | DATETIME(6) | No | current timestamp | |

Indexes: `ix_exception_history_exception (exception_id, created_at, id)`, `ix_exception_history_org (organization_id, created_at)`.

History value conventions:

| Action | `from_value` | `to_value` | `note` |
|---|---|---|---|
| `created` | `NULL` | `'open'` | `NULL` |
| `assigned` | previous assignee user ID, or `NULL` when previously unassigned | new assignee user ID | `NULL` |
| `unassigned` | previous assignee user ID | `NULL` | `NULL` |
| `status_changed` | previous status | new status | Actor-supplied note; required for `resolved`, `closed`, `reopened`; optional for `in_progress` |
| `commented` | `NULL` | `NULL` | Comment body |

Using user IDs (as decimal strings) for assignment history avoids stale email text; the API resolves them to `from_label`/`to_label` values (`Unassigned`, current full name, or `Unknown user`) when returning history, matching the history examples in section 9.2 of [05-api-blueprint.md](05-api-blueprint.md).

### 4.15 `reports`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_reports`. |
| `organization_id` | BIGINT | No | — | FK → `organizations.id`, `ON DELETE RESTRICT`. |
| `job_id` | BIGINT | No | — | FK → `reconciliation_jobs.id`, `ON DELETE RESTRICT`. |
| `format` | VARCHAR(10) | No | — | `ck_reports_format` (`xlsx`, `csv`, `pdf`). |
| `status` | VARCHAR(20) | No | `'ready'` | `ck_reports_status` (`ready`, `failed`). |
| `storage_key` | VARCHAR(255) | Yes | `NULL` | Required for `ready`; null for `failed`. Unique `uq_reports_storage_key`. |
| `download_filename` | VARCHAR(255) | No | — | Server-generated safe filename, e.g. `datasync-job-42-20261224T101500Z.pdf`. |
| `file_size_bytes` | BIGINT | Yes | `NULL` | Required for `ready`; `ck_reports_file_size` (`>= 0`). |
| `file_sha256` | CHAR(64) ASCII | Yes | `NULL` | Required for `ready`. |
| `row_limit_applied` | INT | Yes | `NULL` | Set to the PDF detail cap when truncation occurred; null otherwise. |
| `error_message` | VARCHAR(1000) | Yes | `NULL` | Required for `failed`; null otherwise. |
| `generated_by_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE RESTRICT`. |
| `created_at` | DATETIME(6) | No | current timestamp | Also the report generation timestamp. |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Constraints:

- `ck_reports_ready_consistency`: `(status = 'ready' AND storage_key IS NOT NULL AND file_size_bytes IS NOT NULL AND file_sha256 IS NOT NULL AND error_message IS NULL) OR (status = 'failed' AND storage_key IS NULL AND file_size_bytes IS NULL AND file_sha256 IS NULL AND row_limit_applied IS NULL AND error_message IS NOT NULL)`.
- `ck_reports_row_limit`: `row_limit_applied IS NULL OR row_limit_applied > 0`.

Indexes: `uq_reports_storage_key (storage_key)`, `ix_reports_org_created (organization_id, created_at, id)`, `ix_reports_job (job_id, created_at)`, `ix_reports_generator (generated_by_id)`.

### 4.16 `audit_logs`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_audit_logs`. |
| `organization_id` | BIGINT | Yes | `NULL` | FK → `organizations.id`, `ON DELETE SET NULL`. Null for platform-level events. |
| `actor_user_id` | BIGINT | Yes | `NULL` | FK → `users.id`, `ON DELETE SET NULL`. Null for anonymous/system/worker events. |
| `action` | VARCHAR(80) | No | — | Dot-namespaced action from the catalog below. |
| `entity_type` | VARCHAR(50) | Yes | `NULL` | e.g. `dataset`, `reconciliation_job`, `exception`, `report`, `user`. |
| `entity_id` | VARCHAR(64) | Yes | `NULL` | String form of the entity identifier. |
| `summary` | VARCHAR(255) | No | — | Human-readable, already-safe summary (no secrets). |
| `metadata` | JSON | Yes | `NULL` | Structured extra context (safe fields only). |
| `ip_address` | VARCHAR(45) | Yes | `NULL` | Client IP (IPv4/IPv6), null for system events. |
| `user_agent` | VARCHAR(255) | Yes | `NULL` | Truncated user agent, null for system events. |
| `request_id` | VARCHAR(36) | Yes | `NULL` | Correlates with access logs. |
| `created_at` | DATETIME(6) | No | current timestamp | |

Indexes: `ix_audit_org_created (organization_id, created_at, id)`, `ix_audit_actor_created (actor_user_id, created_at, id)`, `ix_audit_action_created (action, created_at)`, `ix_audit_entity (entity_type, entity_id)`.

Append-only: no update or delete endpoint. Metadata is constructed by services from known keys; raw request bodies are never copied wholesale.

### 4.17 `notification_logs`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_notification_logs`. |
| `organization_id` | BIGINT | Yes | `NULL` | FK → `organizations.id`, `ON DELETE SET NULL`. |
| `user_id` | BIGINT | Yes | `NULL` | FK → `users.id`, `ON DELETE SET NULL`. Intended recipient. |
| `channel` | VARCHAR(20) | No | `'email'` | `ck_notifications_channel` (`email`). |
| `event_type` | VARCHAR(50) | No | — | `exception_assigned`, `reconciliation_completed`, `reconciliation_failed`. |
| `recipient_email` | VARCHAR(255) | No | — | Address the message was addressed to. |
| `subject` | VARCHAR(255) | No | — | Rendered subject. |
| `template` | VARCHAR(80) | No | — | Template identifier, e.g. `exception_assigned`. |
| `payload` | JSON | Yes | `NULL` | Bounded template context (IDs, names, links); no file contents. |
| `status` | VARCHAR(20) | No | `'queued'` | `ck_notifications_status` (`queued`, `sent`, `failed`, `skipped`). |
| `provider_message_id` | VARCHAR(255) | Yes | `NULL` | SMTP/relay message ID when accepted. |
| `error_message` | VARCHAR(1000) | Yes | `NULL` | Safe failure or skip reason. |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `sent_at` | DATETIME(6) | Yes | `NULL` | Set only when the SMTP server accepted the message. |

Indexes: `ix_notifications_org_created (organization_id, created_at)`, `ix_notifications_status_created (status, created_at)`, `ix_notifications_user (user_id)`.

Lifecycle: the notification service inserts a `queued` row; when SMTP is disabled it updates to `skipped`; when enabled it attempts delivery and updates to `sent` or `failed` with timestamps/error. Failures never roll back the business action that triggered the notification. No resend queue exists in v1.

### 4.18 `revoked_tokens`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `jti` | CHAR(36) ASCII | No | — | PK `pk_revoked_tokens`. JWT ID from the revoked access token. |
| `user_id` | BIGINT | No | — | FK → `users.id`, `ON DELETE CASCADE`. |
| `expires_at` | DATETIME(6) | No | — | Token expiry; row is unnecessary after this time. |
| `revoked_at` | DATETIME(6) | No | current timestamp | Logout time. |

Indexes: `ix_revoked_tokens_user (user_id)` for user-scoped revocation lookups/cleanup and `ix_revoked_tokens_expires (expires_at)` for worker cleanup.

### 4.19 `rate_limit_counters`

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | BIGINT | No | auto-increment | PK `pk_rate_limit_counters`. |
| `key_hash` | CHAR(64) ASCII | No | — | HMAC-SHA256 hex of the limit key (IP, user, or IP+email), never the raw value. |
| `bucket` | VARCHAR(40) | No | — | Limit name, e.g. `login_email`, `login_ip`, `register_ip`, `upload_user`. |
| `window_start` | DATETIME(6) | No | — | Fixed window start (UTC), aligned to the window size. |
| `attempt_count` | INT | No | `0` | `ck_rate_limits_attempt_count` (`>= 0`). |
| `created_at` | DATETIME(6) | No | current timestamp | |
| `updated_at` | DATETIME(6) | No | current timestamp | |

Indexes: `uq_rate_limits_key (key_hash, bucket, window_start)`, `ix_rate_limits_window (window_start)` for cleanup.

The limiter uses an atomic upsert on the unique key. Counting requests rather than only failures keeps the logic simple and resistant to credential-stuffing bursts. Old windows (older than 24 hours) are deleted by the worker.

---

## 5. Relationship and delete-rule summary

| Parent | Child | Cardinality | FK column(s) | On delete |
|---|---|---|---|---|
| `users` | `organizations` | 1 → 0..* | `created_by_id` | RESTRICT |
| `users` | `organization_members` | 1 → 0..* | `user_id` | CASCADE |
| `organizations` | `organization_members` | 1 → 0..* | `organization_id` | CASCADE |
| `organizations` | `datasets` | 1 → 0..* | `organization_id` | RESTRICT |
| `datasets` | `dataset_columns` | 1 → 1..* | `dataset_id` | CASCADE |
| `organizations` | `column_mappings` | 1 → 0..* | `organization_id` | RESTRICT |
| `column_mappings` | `column_mapping_fields` | 1 → 1..* | `mapping_id` | CASCADE |
| `organizations` | `reconciliation_jobs` | 1 → 0..* | `organization_id` | RESTRICT |
| `datasets` | `reconciliation_jobs` | 1 → 0..* | `dataset_a_id`, `dataset_b_id` | RESTRICT |
| `column_mappings` | `reconciliation_jobs` | 0..1 → 0..* | `mapping_id` | SET NULL |
| `organizations` | `reconciliation_attempts` | 1 → 0..* | `organization_id` | RESTRICT |
| `reconciliation_jobs` | `reconciliation_attempts` | 1 → 0..* | `job_id` | CASCADE |
| `reconciliation_jobs` | `reconciliation_results` | 1 → 0..* | `job_id` | CASCADE |
| `reconciliation_results` | `reconciliation_details` | 1 → 0..* | `result_id` | CASCADE |
| `reconciliation_jobs` | `exceptions` | 1 → 0..* | `job_id` | RESTRICT |
| `reconciliation_results` | `exceptions` | 1 → 0..1 | `result_id` | CASCADE |
| `users` | `exceptions` (assignee) | 0..1 → 0..* | `assignee_id` | SET NULL |
| `exceptions` | `exception_comments` | 1 → 0..* | `exception_id` | CASCADE |
| `exceptions` | `exception_history` | 1 → 0..* | `exception_id` | CASCADE |
| `reconciliation_jobs` | `reports` | 1 → 0..* | `job_id` | RESTRICT |
| `users` | `reports` | 1 → 0..* | `generated_by_id` | RESTRICT |
| `organizations` | `audit_logs` | 0..1 → 0..* | `organization_id` | SET NULL |
| `users` | `audit_logs` | 0..1 → 0..* | `actor_user_id` | SET NULL |
| `organizations` | `notification_logs` | 0..1 → 0..* | `organization_id` | SET NULL |
| `users` | `notification_logs` | 0..1 → 0..* | `user_id` | SET NULL |
| `users` | `revoked_tokens` | 1 → 0..* | `user_id` | CASCADE |

The application never exposes endpoints that hard-delete users, organizations, jobs, results, exceptions, audit logs, or reports.

---

## 6. Job snapshot formats

Snapshots are authoritative for execution and reporting. `schema_version` allows future evolution.

### 6.1 `config_snapshot`

```json
{
  "schema_version": 1,
  "mapping": {
    "id": 4,
    "name": "Employee HR to payroll",
    "scenario": "employee"
  },
  "key_fields": ["employee_id"],
  "fields": [
    {
      "position": 1,
      "dataset_a_column": "employee_id",
      "dataset_b_column": "emp_id",
      "is_key": true,
      "comparison_type": "string",
      "normalize_case": false,
      "normalize_whitespace": true,
      "is_required": false,
      "numeric_tolerance": null,
      "date_formats": null
    },
    {
      "position": 4,
      "dataset_a_column": "salary",
      "dataset_b_column": "monthly_salary",
      "is_key": false,
      "comparison_type": "number",
      "normalize_case": false,
      "normalize_whitespace": true,
      "is_required": true,
      "numeric_tolerance": "0.010000",
      "date_formats": null
    }
  ],
  "ignored_columns": {
    "a": ["cost_center"],
    "b": ["cost_centre"]
  }
}
```

- `mapping.id` is the mapping ID at creation time, even if `reconciliation_jobs.mapping_id` later becomes null.
- `key_fields` lists the Dataset A column names of key fields in mapping position order.
- `fields` is ordered by `position` and contains every rule to execute; the worker never reads the live `column_mappings` tables.
- `numeric_tolerance` is stored as a normalized decimal string or null.
- `ignored_columns` lists columns present in each dataset snapshot that are not referenced by any mapped field.

### 6.2 `dataset_a_snapshot` and `dataset_b_snapshot`

```json
{
  "id": 12,
  "name": "HR export - January",
  "original_filename": "hr_employees.csv",
  "file_format": "csv",
  "mime_type": "text/csv",
  "sheet_name": null,
  "file_size_bytes": 48213,
  "row_count": 1200,
  "column_count": 6,
  "file_sha256": "4c0a…64 hex characters…",
  "uploaded_by_id": 3,
  "created_at": "2026-12-20T09:15:00.000000Z",
  "storage_key": "uploads/org_1/8a0f0f0e-....csv",
  "columns": ["employee_id", "employee_name", "department", "salary", "cost_center", "hire_date"]
}
```

- `storage_key` is used by the worker to locate the immutable file and is **excluded from all API responses**.
- `columns` preserves column order at snapshot time.

---

## 7. Tenant isolation at the data layer

| Layer | Mechanism |
|---|---|
| Schema | `organization_id NOT NULL` on all tenant-owned tables; child rows reachable through indexed parent FKs. Denormalized `organization_id` on results, details, exceptions, comments, and history avoids deep joins for scoping and dashboard aggregation. |
| Context resolution | `get_org_context` validates header, membership, or Super Admin role before any service call. |
| Service queries | Every list/get/update/delete filters by `organization_id`. Parent/child references are loaded with both IDs (for example `WHERE id = :result_id AND job_id = :job_id AND organization_id = :org_id`). |
| Writes | Services copy `organization_id` from the authorized context or parent entity; it is never accepted from request bodies. |
| Integrity | Because MySQL cannot express “all referenced rows share the same organization” with simple FKs, service validation and integration tests enforce same-organization references for datasets, mappings, jobs, assignees, and reports. |
| Tests | Cross-tenant test matrix in Phase 11 covers every resource: GET by ID, PATCH, comments, download, assignment, and filter parameters. |

---

## 8. Transaction boundaries and consistency

| Operation | Single transaction | File coordination | Failure outcome |
|---|---|---|---|
| Register | Insert user + organization + administrator membership + audit | — | Nothing created; `409` for duplicate email. |
| Upload dataset | Insert dataset + columns + audit after file is final | Stream to `tmp`, validate, atomic move to `uploads/org_N/uuid.ext` | Temp/final file removed if DB transaction fails; no row. |
| Update/delete mapping | Update header + replace fields + audit | — | Rollback leaves old mapping intact. |
| Delete dataset | Verify no jobs + delete row (columns cascade) + audit | Delete file after commit | DB failure leaves file and row intact; file-delete failure leaves an orphan logged for maintenance, never a dangling row. |
| Create job | Insert job with snapshots + audit | — | No job on failure. |
| Worker claim | Lock due queued job, increment `attempt_count`, insert running `reconciliation_attempts` row + `reconciliation.started` audit | Reads only | No job claimed; skipped lock is retried on the next poll. |
| Worker stale recovery / retry / failure | Close running attempt, update job status/retry state, append `reconciliation.retry_scheduled` or `reconciliation.failed` audit | Reads only | Complete rollback; job stays running and is recovered again after the stale threshold. |
| Worker finalize | Guarded job update (status, worker ID, attempt number) + insert results, details, exceptions, initial history + close attempt as completed + audit | Reads only | Complete rollback on any error; job then closed/failed/requeued in a fresh guarded transaction according to failure classification. |
| Exception PATCH | Lock exception row, evaluate invariants, apply assignment/status changes, insert history rows + audit | — | Nothing changes; notifications only dispatched after commit. |
| Add comment | Lock exception (ensures it still exists in org), insert comment + history + audit | — | Nothing changes. |
| Add/change/remove member | Lock relevant organization member rows, verify last-admin/assignee invariants, mutate + audit | — | Nothing changes. |
| Deactivate user / change role | Lock user row, verify invariants, update, increment token version if needed + audit | — | Nothing changes. |
| Generate report | Generate file first, atomic move, then insert `reports` row + audit | Temp file cleanup on failure | Failure recorded as a `failed` report row with no file; API returns 500. |
| Logout | Insert revoked token (idempotent) + audit | — | If DB is unavailable, cookies are still cleared client-side only on successful response; the endpoint returns 503 and the client retries. |

**Isolation notes (MySQL default REPEATABLE READ):** services use short transactions and explicit row locks (`SELECT … FOR UPDATE`) for worker claims, exception updates, last-admin checks, and member role changes. Dashboard and list reads use plain consistent reads. Lock ordering is fixed (job before results; exception before history/comments; organization membership rows ordered by user ID) to avoid deadlocks.

---

## 9. Index and query strategy

| Access pattern | Index used |
|---|---|
| Worker claims next due queued job ordered by due time then ID | `ix_jobs_queue (status, next_attempt_at, id)` |
| Worker recovers stale running jobs | `ix_jobs_stale (status, heartbeat_at)` |
| Attempt history for a job | `uq_attempts_job_number (job_id, attempt_number)` |
| Organization attempt history ordered by start | `ix_attempts_org_started (organization_id, started_at, id)` |
| Organization job list newest first | `ix_jobs_org_created (organization_id, created_at, id)` |
| Results of a job filtered by classification, ordered by ID | `ix_results_job_class (job_id, classification, id)` |
| Unique key group per job | `uq_results_job_key_hash (job_id, record_key_hash)` |
| Details of listed results | `ix_details_result (result_id, id)` with details fetched in one batched `IN` query |
| Exception inbox by status, newest updated | `ix_exceptions_org_status (organization_id, status, updated_at)` |
| Exceptions assigned to a member, by status | `ix_exceptions_org_assignee (organization_id, assignee_id, status)` |
| Exception history and comments chronological | `ix_exception_history_exception`, `ix_exception_comments_exception` |
| Report library by organization and date | `ix_reports_org_created (organization_id, created_at, id)` |
| Audit log inbox | `ix_audit_org_created (organization_id, created_at, id)` |
| Dashboard completed-job trend | `ix_jobs_org_scenario_completed (organization_id, scenario, completed_at)` |
| Dataset list | `ix_datasets_org_created (organization_id, created_at)` |
| Membership checks | `uq_org_members_org_user (organization_id, user_id)` |

Sorting by `record_key` or other non-indexed columns on a filtered result set is allowed only for bounded job results (≤ 200,000 result groups under default limits) and is executed as a filesort. All sortable columns are allowlisted in the API layer.

---

## 10. Migrations and schema management

- Alembic environment reads `DATABASE_URL` from settings; `compare_type=True` and `compare_server_default=True` are enabled.
- The initial migration in Phase 2 creates all 19 tables, constraints, and indexes in dependency order; downgrade drops them in reverse order.
- Every model uses the shared `DeclarativeBase` with `MetaData(naming_convention=...)` so autogenerate produces deterministic constraint names.
- MySQL-specific table options (`mysql_engine='InnoDB'`, `mysql_charset='utf8mb4'`, `mysql_collate='utf8mb4_0900_ai_ci'`) are declared in `__table_args__`.
- Check constraint expressions are written with SQLAlchemy `CheckConstraint` and verified against MySQL 8, which enforces `CHECK` constraints from 8.0.16 onward.
- Later phases add migrations only; they never edit an applied migration. Migration verification in Phase 2 includes `alembic upgrade head` on an empty MySQL schema, inspecting the resulting DDL, and constraint tests.
- `alembic downgrade base` is tested in development for completeness; production rollback guidance prefers forward fixes for destructive changes.
- Seed data is not part of migrations. The first Super Admin is created by the CLI; test fixtures create their own organizations and users.

### 10.1 Schema-level test checklist (Phase 2)

1. All 19 tables exist after `alembic upgrade head` with expected column types and nullability.
2. Unique constraints reject duplicate emails, slugs, membership pairs, mapping names per organization, A/B columns and positions per mapping, dataset column name/position pairs, job/key-hash duplicates, one exception per result, storage keys, rate-limit window keys, and duplicate `(job_id, attempt_number)` attempt rows.
3. Check constraints reject invalid roles, statuses, classifications, formats, failure classifications, negative or out-of-range counts, invalid tolerance combinations, non-string keys, identical datasets in a job, inconsistent report rows, invalid job retry accounting/due-time combinations, and inconsistent attempt lifecycle/retry fields.
4. Foreign key rules behave as specified: required parent missing → error; dataset delete blocked by job; mapping delete nulls `mapping_id` while cascading fields; deleting a job cascades attempts, results, and details and is blocked by exceptions/reports; deleting a result cascades details; deleting an organization is blocked by jobs, attempts, and business evidence.
5. `record_key_hash` uniqueness allows multiple `NULL` invalid-key rows in one job.
6. Cascade delete of a dataset removes its `dataset_columns`.
7. MySQL full-text not required; `LIKE` search on `record_key`/titles works with escaped wildcards.
8. Datetime columns store microseconds and round-trip UTC values.
9. Job retry columns accept the initial-attempt and 1–3 retry states (up to 4 attempts) and the attempts table preserves completed, transient-failed, permanent-failed, and retry-scheduled history without allowing duplicate attempt numbers.
