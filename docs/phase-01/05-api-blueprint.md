# 05A — REST API Blueprint

> Part A of [05-api-ui-blueprint.md](05-api-ui-blueprint.md). Normative for Phases 4–10.  
> All paths are relative to `/api/v1` unless stated otherwise.

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Health endpoints are `GET /health` and `GET /ready` outside the prefix. |
| Format | JSON UTF-8 for all endpoints except multipart upload and binary downloads. |
| IDs | Positive integers. |
| Timestamps | ISO 8601 UTC with `Z`; omit fractional seconds when zero, otherwise up to microseconds (for example `2026-12-24T10:15:00Z`, `2026-12-24T10:15:00.123456Z`). Date-only filters use `YYYY-MM-DD` in UTC; `date_from` starts at `00:00:00Z`, `date_to` includes through `23:59:59.999999Z`. |
| Decimals | Tolerance values are JSON strings (`"0.010000"`) to avoid floating-point loss. |
| Success rate | JSON number with two decimals (for example `35.71`) or `null`. |
| Empty values | `null` in JSON; empty dataset cells in preview are `null`. |
| Pagination | Query params `page` (default 1, min 1) and `page_size` (default 20, 1–100). Response envelope: `{"items": [...], "page": 1, "page_size": 20, "total": 123, "pages": 7}`. `pages` is `0` when `total` is `0`. |
| Sorting | `sort_by` + `sort_order` (`asc` or `desc`). Every endpoint maps `sort_by` through an allowlist; unknown values return `422 validation_error`. Defaults are listed per endpoint. Null values sort first in ascending order and last in descending order (MySQL behavior). |
| Search | `q` is trimmed, max 200 characters; blank is treated as absent; `%` and `_` are escaped before `LIKE`. |
| Unknown query params | Rejected with `422 validation_error` for strictness (`extra="forbid"` on query models). |
| Request bodies | JSON unless multipart. Unknown fields are rejected (`extra="forbid"`) with `422 validation_error`. Malformed JSON is also `422 validation_error`. |
| Response models | Explicit Pydantic response models; password hashes, storage keys, SMTP credentials, and internal worker IDs never appear. |
| Request ID | Every response includes `X-Request-ID` (incoming valid UUID reused, otherwise generated). Error bodies repeat it. |
| Rate-limit headers | Limited endpoints return `Retry-After` (seconds) on `429`. |
| Idempotency | Not implemented generically in v1. Duplicate-prone creates have natural guards: registration email unique, member unique per org, mapping name unique per org, one exception per result, one result key per job. |

### 1.1 Organization context

- **Org-context endpoints** (datasets, mappings, reconciliation, exceptions, reports, dashboard, audit logs) require `X-Organization-Id: <positive integer>`.
  - Missing or non-integer header → `400 organization_required`.
  - Non-member → `403 organization_access_denied`.
  - Existing member → effective role is the membership role (`administrator`, `analyst`, `viewer`).
  - Super Admin → allowed for any existing organization; effective role is `super_admin`; nonexistent organization → `404 not_found`.
- **Organization-management endpoints** (`/organizations`, `/organizations/{id}`, `/organizations/{id}/members...`) identify the organization by path and authorize by membership in that organization (or Super Admin). They do not require `X-Organization-Id`.
- **Account endpoints** (`/auth/me`, `/auth/token`, etc.) and `/users` are not org-scoped.
- A request body or query parameter can never select an organization for tenant business data. The active organization always comes from `X-Organization-Id` (or the path for organization-management endpoints). The only cross-organization audit read is `GET /audit-logs?scope=all`, which is Super Admin-only and contains no tenant business records. The platform directories (`GET /organizations` for Super Admin and `GET /users` for Super Admin) are separate, identity-level listings and never return datasets, jobs, results, exceptions, or reports.

### 1.2 Authentication transport

| Transport | How | Used for |
|---|---|---|
| Browser cookies | `datasync_access_token` (`HttpOnly`, `SameSite=Lax`, `Secure` in production) + `datasync_csrf` (readable). Unsafe methods require `X-CSRF-Token` equal to the CSRF cookie. | All browser UI requests. |
| Bearer token | `Authorization: Bearer <jwt>` obtained from `POST /auth/token`. No CSRF requirement. | API clients, curl, Swagger "Authorize", tests. |

If both are present, `Authorization` wins. Auth failures use `401` with error codes `authentication_required`, `token_invalid`, `token_expired`, or `token_revoked`. A CSRF failure returns `403 csrf_failed`. Membership failures after successful authentication return `403 organization_access_denied` or `403 forbidden`.

`POST /auth/logout` is intentionally idempotent and never returns `401`: it clears cookies, revokes a still-valid presented token (if any), and returns `204`. A valid cookie-authenticated logout still requires `X-CSRF-Token`.

---

## 2. Error envelope and catalog

```json
{
  "error": {
    "code": "mapping_incompatible",
    "message": "Mapping columns do not exist in the selected datasets.",
    "details": [
      {"field": "dataset_a", "message": "Missing column 'salary'."},
      {"field": "dataset_b", "message": "Missing column 'monthly_salary'."}
    ],
    "request_id": "7f0c6c1e-7cc9-4d6d-9a8b-0e2f9f0d6a11"
  }
}
```

`details` is always an array (possibly empty). Pydantic validation errors are converted to details entries with `field` (dotted path) and `message`. Production `500` responses never include exception text, SQL, or file paths.

| HTTP | `code` | When |
|---:|---|---|
| 400 | `organization_required` | Missing/invalid `X-Organization-Id` on an org-context endpoint. |
| 400 | `current_password_invalid` | Password change current-password verification failed. |
| 401 | `authentication_required` | No valid credentials supplied. |
| 401 | `invalid_credentials` | Login/token email or password incorrect (generic, never reveals which). |
| 401 | `token_invalid` | Malformed/tampered token, wrong issuer/audience, or malformed claims. |
| 401 | `token_expired` | Valid signature but expired. |
| 401 | `token_revoked` | Token `jti` revoked (logout) or `tv` no longer matches. |
| 403 | `forbidden` | Authenticated but role lacks permission. |
| 403 | `organization_access_denied` | Not a member of the requested organization. |
| 403 | `csrf_failed` | Missing/mismatched CSRF cookie/header on unsafe cookie-auth request. |
| 403 | `origin_not_allowed` | `Origin` header on a browser auth endpoint is not in the allowlist. |
| 403 | `forbidden_query_parameter` | Non-Super-Admin sent a Super Admin-only parameter (for example `scope=all` on audit logs). |
| 404 | `not_found` | Resource does not exist in the authorized scope (foreign-tenant IDs are reported this way). |
| 404 | `user_not_found` | Adding a member by an email with no registered account. |
| 409 | `email_already_registered` | Registration email already exists. |
| 409 | `member_already_exists` | Target user is already a member of the organization. |
| 409 | `mapping_name_exists` | Mapping name already used in the organization. |
| 409 | `last_administrator` | Removing/demoting the only Administrator of an organization. |
| 409 | `last_super_admin` | Demoting/deactivating the only active Super Admin. |
| 409 | `cannot_deactivate_self` | Super Admin tries to deactivate their own account. |
| 409 | `assignee_has_active_exceptions` | Removing/demoting to Viewer a member who has active assigned exceptions. |
| 409 | `dataset_in_use` | Deleting a dataset referenced by any job. |
| 409 | `results_not_ready` | Requesting results for a queued, running, or failed job. |
| 409 | `invalid_status_transition` | Exception status change not allowed, including same→same. |
| 409 | `report_requires_completed_job` | Generating a report for a non-completed job. |
| 409 | `report_not_available` | Downloading a failed report, which has no file. |
| 410 | `report_file_missing` | Ready report row exists but its stored file is missing. |
| 413 | `payload_too_large` | Upload exceeds the configured size limit (also emitted by Nginx for `/api/`). |
| 422 | `validation_error` | Request schema, query, or content validation failed. |
| 422 | `dataset_validation_failed` | Uploaded file failed format, structure, or limit validation. |
| 422 | `mapping_invalid` | Cross-field mapping rules failed (for example, no key field, duplicate columns). |
| 422 | `mapping_incompatible` | Mapping columns are missing from the selected datasets. |
| 422 | `dataset_pair_invalid` | Dataset A and Dataset B are the same dataset. |
| 422 | `invalid_assignee` | Assignee is not an active organization member with role Administrator or Analyst. |
| 422 | `note_required` | Resolve, close, or reopen attempted without a non-empty note. |
| 429 | `rate_limited` | Rate limit exceeded; `Retry-After` header set. |
| 500 | `internal_error` | Unexpected server error. |
| 500 | `report_generation_failed` | Report file could not be generated; failed report row recorded. |
| 503 | `service_unavailable` | Dependency unavailable (for example, readiness probe reports DB failure). |

---

## 3. Permission summary by endpoint

Legend: **SA** Super Admin · **AD** organization Administrator · **AN** organization Analyst · **VW** organization Viewer. For org-context endpoints, SA may act in any organization. Admin/analyst/viewer must be a member with that role.

| Endpoint group | SA | AD | AN | VW |
|---|:---:|:---:|:---:|:---:|
| `POST /auth/register`, `POST /auth/login`, `POST /auth/token` | public | public | public | public |
| `POST /auth/logout`, `GET/PATCH /auth/me`, `POST /auth/change-password` | ✓ | ✓ | ✓ | ✓ |
| `GET /organizations` | all orgs | member orgs | member orgs | member orgs |
| `POST /organizations` | ✓ | ✓ (see note) | - | - |
| `GET /organizations/{id}`, `GET /organizations/{id}/members` | ✓ | ✓ | ✓ | ✓ |
| `PATCH /organizations/{id}` | ✓ | ✓ (member admin) | — | — |
| `POST/PATCH/DELETE /organizations/{id}/members...` | ✓ | ✓ (member admin) | — | — |
| `GET/PATCH /users...` | ✓ | — | — | — |
| `GET /datasets`, `GET /datasets/{id}`, `GET /datasets/{id}/preview` | ✓ | ✓ | ✓ | ✓ |
| `POST /datasets/upload`, `PATCH /datasets/{id}`, `DELETE /datasets/{id}` | ✓ | ✓ | ✓ | — |
| `GET /mappings`, `GET /mappings/{id}` | ✓ | ✓ | ✓ | ✓ |
| `POST/PUT/DELETE /mappings...`, `POST /mappings/{id}/duplicate` | ✓ | ✓ | ✓ | — |
| `POST /reconciliation` | ✓ | ✓ | ✓ | — |
| `GET /reconciliation`, `GET /reconciliation/{id}`, `GET /reconciliation/{id}/results` | ✓ | ✓ | ✓ | ✓ |
| `GET /exceptions`, `GET /exceptions/{id}` | ✓ | ✓ | ✓ | ✓ |
| `PATCH /exceptions/{id}`, `POST /exceptions/{id}/comments` | ✓ | ✓ | ✓ | — |
| `GET /reports`, `GET /reports/{id}`, `GET /reports/{id}/download` | ✓ | ✓ | ✓ | ✓ |
| `POST /reports` | ✓ | ✓ | ✓ | — |
| `GET /dashboard` | ✓ | ✓ | ✓ | ✓ |
| `GET /audit-logs` | ✓ | ✓ (org only) | - | - |

`POST /organizations` requires a Super Admin or a user who holds `administrator` in at least one existing organization. The creator becomes an `administrator` member of the new organization. Authorization for all other organization-management rows is evaluated against the organization in the path, not the active organization header.

---

## 4. Authentication and account endpoints

### 4.1 `POST /auth/register` — public · rate-limited (registration)

Request:

```json
{
  "full_name": "Ada Lovelace",
  "email": "ada@acme.example",
  "password": "correct-Horse-7-battery!",
  "organization_name": "Acme Analytics"
}
```

| Field | Rules |
|---|---|
| `full_name` | 2–150 characters after trim. |
| `email` | Valid email, ≤ 254 characters, trimmed and lowercased. |
| `password` | 12–128 characters, at least one uppercase, lowercase, digit, and special (non-alphanumeric) character. |
| `organization_name` | 2–150 characters after trim. |

Behavior: one transaction creates `users` (`system_role='user'`), `organizations` (unique slug from name), `organization_members` (`administrator`), and audit `auth.register` + `organization.created`; sets access + CSRF cookies. No role field is accepted. Response `201 AuthContext`.

### 4.2 `POST /auth/login` — public · rate-limited (per IP+email and per IP)

Request: `{"email": "...", "password": "..."}`. Response `200 AuthContext`; sets access + CSRF cookies. Unknown email, wrong password, or inactive account all return `401 invalid_credentials` (the service still performs a dummy hash verification for unknown emails). Successful login updates `last_login_at` and writes `auth.login` (or `auth.login_failed` for failures, actor null, metadata `{email}` only).

### 4.3 `POST /auth/token` — public · rate-limited (same limits as login)

Request: `{"email": "...", "password": "..."}`. Response `200`:

```json
{"access_token": "<jwt>", "token_type": "bearer", "expires_in": 1800}
```

Does not set cookies. Audit action `auth.token_issued` on success.

### 4.4 `POST /auth/logout` — optional/invalid token allowed

- If a signature-valid JWT cookie is present, requires valid `X-CSRF-Token` unless a Bearer header took precedence; mismatch → `403 csrf_failed`.
- If a valid (even already revoked) token with a future `exp` is presented, inserts its `jti` into `revoked_tokens` idempotently and audit-logs `auth.logout` when the token maps to an existing user.
- Expired, malformed, already-revoked, or absent tokens are tolerated.
- Always clears both cookies and returns `204`.

### 4.5 `GET /auth/me` — authenticated

Response `200 AuthContext`:

```json
{
  "user": {
    "id": 1, "email": "ada@acme.example", "full_name": "Ada Lovelace",
    "system_role": "user", "is_active": true,
    "last_login_at": "2026-12-24T09:00:00Z", "created_at": "2026-12-01T08:00:00Z"
  },
  "memberships": [
    {"organization_id": 1, "organization_name": "Acme Analytics", "organization_slug": "acme-analytics", "role": "administrator"}
  ]
}
```

### 4.6 `PATCH /auth/me` — authenticated

Request: `{"full_name": "Ada Byron Lovelace"}`. Trimmed, 2–150. Returns `200 AuthContext`. Audit `auth.profile_updated` with before/after names.

### 4.7 `POST /auth/change-password` — authenticated · rate-limited (per user)

Request: `{"current_password": "...", "new_password": "..."}`. Wrong current password returns `400 current_password_invalid` without revealing which policy detail failed. The new password follows the password policy and must differ from the current password (`422 validation_error`).

On success: increments `token_version`, clears cookies, audit `auth.password_changed`, returns `204`. All existing tokens become invalid; the frontend redirects to Login.

---

## 5. Organizations, members, and platform users

### 5.1 Organizations

| Method & path | Access | Request / query | Response |
|---|---|---|---|
| `GET /organizations` | Authenticated | `q`, `page`, `page_size`, `sort_by=name\|created_at` (default `name`), `sort_order=asc` | `200 Page<OrganizationSummary>`; SA sees all organizations, others only memberships. Each item includes computed `role` (`super_admin` for SA, else membership role). |
| `POST /organizations` | SA, or AD in at least one organization | `{"name": "...", "description": "..."}`; name 2–150, description ≤ 500 or null | `201 OrganizationDetail`; one transaction creates org + creator membership `administrator` + audit. A Super Admin creator also gets the `administrator` membership so the organization has an accountable admin. A regular user with no administrator membership cannot create an organization (`403 forbidden`). |
| `GET /organizations/{org_id}` | SA, any member | — | `200 OrganizationDetail` |
| `PATCH /organizations/{org_id}` | SA, AD of org | `{"name"?, "description"?}` at least one field | `200 OrganizationDetail`; audit `organization.updated` with changed fields. |

`OrganizationSummary`: `id, name, slug, description, role, created_at, updated_at`. `OrganizationDetail` adds `created_by {id, full_name}` and `member_count`. `GET` returns `404 not_found` for organizations the caller cannot access (non-members), not `403`, so foreign IDs are not disclosed.

### 5.2 Members

| Method & path | Access | Request / query | Response |
|---|---|---|---|
| `GET /organizations/{org_id}/members` | SA, any member | `q` (name/email), `role`, `is_active`, `page`, `page_size`, `sort_by=full_name\|email\|role\|created_at` (default `full_name`), `sort_order=asc` | `200 Page<MemberOut>` |
| `POST /organizations/{org_id}/members` | SA, AD of org | `{"email": "...", "role": "administrator\|analyst\|viewer"}` | `201 MemberOut`; user must exist (`404 user_not_found`) and be active (`422 validation_error`). Existing member → `409 member_already_exists`. Audit `member.added`. |
| `PATCH /organizations/{org_id}/members/{user_id}` | SA, AD of org | `{"role": "administrator\|analyst\|viewer"}` | `200 MemberOut`. Demoting the last Administrator → `409 last_administrator`. Demoting to `viewer` when the user has active assigned exceptions → `409 assignee_has_active_exceptions`. Audit `member.role_changed`. |
| `DELETE /organizations/{org_id}/members/{user_id}` | SA, AD of org | — | `204`. Last Administrator → `409 last_administrator`. Active assigned exceptions → `409 assignee_has_active_exceptions`. Audit `member.removed`. |

`MemberOut`: `user_id, email, full_name, role, is_active, created_at (joined_at), updated_at`. Removing/demoting checks use the count of memberships with role `administrator` and exceptions with `assignee_id = user_id AND status IN ('open','in_progress','reopened')` inside a transaction with row locks on the organization's membership rows.

### 5.3 Platform users (Super Admin only)

| Method & path | Request / query | Response |
|---|---|---|
| `GET /users` | `q` (name/email), `system_role`, `is_active`, `page`, `page_size`, `sort_by=full_name\|email\|created_at\|last_login_at` (default `full_name`), `sort_order=asc` | `200 Page<UserAdminOut>` |
| `PATCH /users/{user_id}` | `{"full_name"?, "system_role"?, "is_active"?}` at least one; `full_name` 2–150; role `super_admin\|user` | `200 UserAdminOut` |

Rules:

- Demoting or deactivating the only active Super Admin → `409 last_super_admin`.
- Deactivating own account → `409 cannot_deactivate_self`.
- Deactivation increments `token_version` and audit-logs `user.deactivated`; reactivation logs `user.activated`; role changes log `user.system_role_changed`; full-name changes log `user.profile_updated`.
- `UserAdminOut`: `id, email, full_name, system_role, is_active, last_login_at, created_at, updated_at`.

---

## 6. Datasets

| Method & path | Access | Purpose |
|---|---|---|
| `POST /datasets/upload` | SA, AD, AN · rate-limited (upload) | Upload and validate a CSV or XLSX file. |
| `GET /datasets` | All org roles | Paginated dataset history. |
| `GET /datasets/{dataset_id}` | All org roles | Metadata, column profile, validation summary. |
| `GET /datasets/{dataset_id}/preview` | All org roles | Paginated raw-row preview. |
| `PATCH /datasets/{dataset_id}` | SA, AD, AN | Rename / edit description. |
| `DELETE /datasets/{dataset_id}` | SA, AD, AN | Delete an unused dataset. |

### 6.1 `POST /datasets/upload`

`multipart/form-data`:

| Part | Rules |
|---|---|
| `file` | Required. `.csv` or `.xlsx`; size ≤ `MAX_UPLOAD_SIZE_MB` (default 25); validated as described in the architecture upload pipeline. |
| `name` | Optional; 2–150 characters after trim; defaults to the original filename without extension, truncated to 150. |
| `description` | Optional; ≤ 500 characters. |

Responses: `201 DatasetDetail`. Errors: `413 payload_too_large` (`details` says the limit), `422 dataset_validation_failed` with details such as `{"field": "file", "message": "CSV file contains invalid UTF-8 data."}`, `415` is not used (unsupported types are `422`). Failed uploads create no dataset row; rejected attempts are audit-logged as `dataset.upload_rejected` with filename and reason when an organization context exists.

`DatasetSummary`:

```json
{
  "id": 12, "name": "HR export - January", "description": null,
  "original_filename": "hr_employees.csv", "file_format": "csv",
  "mime_type": "text/csv", "file_size_bytes": 48213,
  "file_sha256": "4c0a...64 hex chars...", "sheet_name": null,
  "row_count": 1200, "column_count": 6,
  "exact_duplicate_group_count": 0, "exact_duplicate_row_count": 0,
  "uploaded_by": {"id": 3, "full_name": "Ada Lovelace"},
  "created_at": "2026-12-20T09:15:00Z", "updated_at": "2026-12-20T09:15:00Z"
}
```

`DatasetDetail` adds `columns` and `validation_summary`. `DatasetColumnOut`: `name, position, inferred_type, empty_count, distinct_count, type_counts, sample_values`. `storage_key` is never returned.

`validation_summary` shape (keys stable; lists may be empty):

```json
{
  "warnings": [
    {"code": "mixed_types", "column": "salary", "message": "Column 'salary' contains 2 values that do not look like numbers."},
    {"code": "empty_column", "column": "notes", "message": "Column 'notes' is completely empty."}
  ],
  "empty_cells": 14,
  "duplicate_row_groups": 1,
  "duplicate_row_count": 1,
  "duplicate_samples": [{"rows": [7, 8], "count": 2}],
  "notes": ["First worksheet 'Employees' was used."]
}
```

`duplicate_samples` lists at most 20 groups. Warning codes: `mixed_types`, `empty_column`.

### 6.2 `GET /datasets`

Query: `q` (name, original filename), `file_format`, `uploaded_by_id`, `date_from`, `date_to` (created_at), `sort_by=created_at\|name\|row_count\|file_size_bytes` (default `created_at`), `sort_order=desc`, `page`, `page_size`. Response `200 Page<DatasetSummary>`.

### 6.3 `GET /datasets/{dataset_id}`

`200 DatasetDetail`. `404 not_found` if not in the active organization.

### 6.4 `GET /datasets/{dataset_id}/preview`

Query: `page` (default 1), `page_size` (default 25, 1–100). Reads the stored file and returns:

```json
{
  "columns": ["employee_id", "employee_name", "department", "salary"],
  "items": [{"employee_id": "E001", "employee_name": "Alice Smith", "department": "Finance", "salary": "50000.00"}],
  "page": 1, "page_size": 25, "total": 1200, "pages": 48
}
```

Cells are raw stored text or `null` for empty cells. Rows preserve file order. Preview of an unreadable stored file returns `500 internal_error` (logged with request ID).

### 6.5 `PATCH /datasets/{dataset_id}`

Request: `{"name"?, "description"?}`, at least one field. `name` rules as upload; `description` ≤ 500 or null clears it. Returns `200 DatasetDetail`. Audit `dataset.updated`.

### 6.6 `DELETE /datasets/{dataset_id}`

- If any job references the dataset as A or B → `409 dataset_in_use` (details include up to 10 blocking job IDs).
- Otherwise deletes columns via cascade and the dataset row, audit-logs `dataset.deleted`, commits, then deletes the stored file. Returns `204`.

---

## 7. Column mappings

| Method & path | Access | Purpose |
|---|---|---|
| `GET /mappings` | All org roles | List mapping profiles. |
| `POST /mappings` | SA, AD, AN | Create a mapping. |
| `GET /mappings/{mapping_id}` | All org roles | Mapping detail. |
| `PUT /mappings/{mapping_id}` | SA, AD, AN | Full replacement of header and fields. |
| `POST /mappings/{mapping_id}/duplicate` | SA, AD, AN | Copy a mapping under a new name. |
| `DELETE /mappings/{mapping_id}` | SA, AD, AN | Delete a mapping; jobs keep snapshots. |

### 7.1 Request body for create / replace

```json
{
  "name": "Employee HR to payroll",
  "description": "Monthly payroll reconciliation",
  "scenario": "employee",
  "fields": [
    {
      "dataset_a_column": "employee_id", "dataset_b_column": "emp_id",
      "is_key": true, "comparison_type": "string",
      "normalize_case": false, "normalize_whitespace": true, "is_required": false
    },
    {
      "dataset_a_column": "salary", "dataset_b_column": "monthly_salary",
      "is_key": false, "comparison_type": "number",
      "normalize_case": false, "normalize_whitespace": true, "is_required": true,
      "numeric_tolerance": "0.01"
    },
    {
      "dataset_a_column": "hire_date", "dataset_b_column": "joining_date",
      "is_key": false, "comparison_type": "date",
      "normalize_case": false, "normalize_whitespace": true, "is_required": false,
      "date_formats": ["%d/%m/%Y", "%m/%d/%Y"]
    }
  ]
}
```

Field rules:

| Field | Rules |
|---|---|
| `name` | 2–150 after trim; unique per organization (`409 mapping_name_exists`). |
| `description` | ≤ 500 or null. |
| `scenario` | `employee`, `financial`, `inventory`, `customer`, `custom` (default `custom`). |
| `fields` | 1–50 entries in desired order. At least one `is_key=true`. Key fields must have `comparison_type='string'`. Unique A column names and unique B column names across fields (`422 mapping_invalid` on cross-row violations). |
| `dataset_a_column`, `dataset_b_column` | 1–200 after trim, no blank names. |
| `comparison_type` | `string`, `number`, `date`, `boolean`. |
| `normalize_case` | Default `false`; applies to string and key fields. |
| `normalize_whitespace` | Default `true`; applies to all fields as described in the reconciliation spec. |
| `is_required` | Default `false`; ignored for key fields. |
| `numeric_tolerance` | Required to be null/omitted for non-number fields. For number fields optional decimal string or number; `0 ≤ value ≤ 999999999999999.999999`, max 6 decimal places. Normalized to a 6-decimal string in responses. |
| `date_formats` | Null/omitted for non-date fields. For date fields optional array of 1–10 unique patterns; each 1–32 chars; only directives `%Y %y %m %d %H %M %S %f %z %%`; no other `%` sequences. |

Cross-field violations return `422 mapping_invalid` with details `[{"field":"fields","message":"..."}]`. Schema-level violations (bad type, length, enum) return `422 validation_error`.

### 7.2 Responses

`MappingSummary`: `id, name, description, scenario, field_count, key_fields (Dataset A column names in order), created_by, created_at, updated_at`.  
`MappingDetail` adds `fields`: array of `{id, position, dataset_a_column, dataset_b_column, is_key, comparison_type, normalize_case, normalize_whitespace, is_required, numeric_tolerance, date_formats}`.

- `GET /mappings`: query `q` (name/description), `scenario`, `sort_by=updated_at\|name\|created_at` (default `updated_at`), `sort_order=desc`, `page`, `page_size` → `200 Page<MappingSummary>`.
- `POST /mappings` → `201 MappingDetail`; audit `mapping.created`.
- `GET /mappings/{id}` → `200 MappingDetail`.
- `PUT /mappings/{id}` → `200 MappingDetail`; replaces fields atomically, audit `mapping.updated`. Existing jobs are unaffected.
- `POST /mappings/{id}/duplicate` body `{"name": "..."}` → `201 MappingDetail`; audit `mapping.duplicated`.
- `DELETE /mappings/{id}` → `204`; audit `mapping.deleted`; jobs keep their snapshots and their `mapping_id` becomes null.

---

## 8. Reconciliation jobs and results

| Method & path | Access | Purpose |
|---|---|---|
| `POST /reconciliation` | SA, AD, AN · rate-limited (reconciliation) | Validate configuration and queue a job. |
| `GET /reconciliation` | All org roles | Paginated job list. |
| `GET /reconciliation/{job_id}` | All org roles | Job detail, snapshots, counts, timestamps. |
| `GET /reconciliation/{job_id}/results` | All org roles | Paginated result groups with field-level details. |

### 8.1 `POST /reconciliation`

Request:

```json
{
  "name": "Employee reconciliation - December 2026",
  "dataset_a_id": 12,
  "dataset_b_id": 13,
  "mapping_id": 4
}
```

- `name`: 2–150 characters after trim.
- Dataset A, Dataset B, and mapping must belong to the active organization, otherwise `404 not_found`.
- `dataset_a_id == dataset_b_id` → `422 dataset_pair_invalid`.
- Every mapping column must exist in the corresponding dataset; missing columns produce `422 mapping_incompatible` with one detail per missing column (`field` is `dataset_a` or `dataset_b`). No job row is created when validation fails.
- Success: one transaction inserts the job (`queued`), config snapshot, both dataset snapshots, and audit `reconciliation.created`. Response `202 Accepted` with `JobDetail` and `Location: /api/v1/reconciliation/{job_id}`.

### 8.2 Job response shapes

`JobSummary`:

```json
{
  "id": 21,
  "name": "Employee reconciliation - December 2026",
  "status": "completed",
  "scenario": "employee",
  "dataset_a": {"id": 12, "name": "HR export - January"},
  "dataset_b": {"id": 13, "name": "Payroll export - January"},
  "created_by": {"id": 3, "full_name": "Ada Lovelace"},
  "created_at": "2026-12-24T10:00:00Z",
  "started_at": "2026-12-24T10:00:02Z",
  "completed_at": "2026-12-24T10:00:05Z",
  "failed_at": null,
  "attempt_count": 1,
  "retry_count": 0,
  "next_attempt_at": null,
  "duration_ms": 3000,
  "rows_a": 12,
  "rows_b": 13,
  "result_count": 14,
  "counts": {
    "matched": 5, "mismatched": 2, "missing_in_a": 3, "missing_in_b": 1,
    "duplicate": 1, "invalid": 2, "unprocessed": 0
  },
  "success_rate": 35.71,
  "error_message": null
}
```

- `attempt_count` is the total number of processing attempts started (0–4); `retry_count` is the number of automatic retries scheduled (0–3). `next_attempt_at` is the earliest claim time while `status = 'queued'` (initially the creation time; after a transient failure, failure time plus exponential backoff), and `null` for running, completed, or failed jobs. The full attempt history and failure reasons are retained in `reconciliation_attempts`; terminal state and transitions are audit-logged.
- `duration_ms` is `completed_at − started_at` (or `failed_at − started_at`) in whole milliseconds when both timestamps exist; otherwise `null`.
- While a job is queued or running, `rows_a`, `rows_b`, `result_count`, and `success_rate` are `null`; all classification counts are `0`.
- For a failed job, `error_message` is a safe sentence (no stack trace or paths); result fields remain `null`/`0`. A job waiting for a scheduled retry remains `queued` with `error_message = null`; its prior attempt failure details remain in `reconciliation_attempts` and audit logs.

`JobDetail` extends `JobSummary` with:

- `config_snapshot`: the stored configuration snapshot without any storage paths.
- `dataset_a_snapshot`, `dataset_b_snapshot`: the stored dataset snapshots with `storage_key` removed.

### 8.3 `GET /reconciliation`

Query: `q` (job name), `status`, `scenario`, `dataset_id` (matches Dataset A or B), `date_from`, `date_to` (created_at), `sort_by=created_at|name|completed_at|success_rate` (default `created_at`), `sort_order=desc`, `page`, `page_size`. Response `200 Page<JobSummary>`.

### 8.4 `GET /reconciliation/{job_id}`

Returns `200 JobDetail` when the job belongs to the active organization, otherwise `404 not_found`.

### 8.5 `GET /reconciliation/{job_id}/results`

- If the job is not `completed` → `409 results_not_ready` with details `[{"field":"status","message":"Results are available only for completed jobs."}]`.
- Query: `classification`, `q` (search `record_key`, max 200), `sort_by=id|record_key|classification|difference_count` (default `id`), `sort_order=asc`, `page`, `page_size`.
- Response `200 Page<ResultItem>`:

```json
{
  "id": 3,
  "record_key": "E003",
  "classification": "mismatched",
  "exception_category": "field_mismatch",
  "exception_id": 3,
  "exception_status": "open",
  "difference_count": 1,
  "row_numbers_a": [3],
  "row_numbers_b": [3],
  "details": [
    {
      "id": 3,
      "field_name": "salary",
      "detail_type": "value_mismatch",
      "dataset_a_value": "55000.00",
      "dataset_b_value": "55001.00",
      "difference_description": "B - A = 1; tolerance 0.01"
    }
  ]
}
```

- `exception_category`, `exception_id`, and `exception_status` are `null` for `matched` results; for every non-matched result they reflect the generated exception (category values in [03-data-model.md](03-data-model.md#3-enumerations)).
- `details` are ordered by `id` (insertion in mapping order for paired records). `record_key` is `null` for key-invalid rows; the UI displays “No usable key”.
- Listing is implemented with two queries: one paginated result query and one batched query for details/exceptions of the returned result IDs (no N+1).
- `q` searches the `record_key` column; numeric `q` does not search result IDs.

---

## 9. Exceptions

| Method & path | Access | Purpose |
|---|---|---|
| `GET /exceptions` | All org roles | Paginated exception inbox. |
| `GET /exceptions/{exception_id}` | All org roles | Detail with record differences, comments, history, allowed transitions. |
| `PATCH /exceptions/{exception_id}` | SA, AD, AN | Assign/unassign and/or change status. |
| `POST /exceptions/{exception_id}/comments` | SA, AD, AN | Add an investigation comment. |

### 9.1 `GET /exceptions`

Query:

| Param | Rules |
|---|---|
| `status` | `open`, `in_progress`, `resolved`, `reopened`, `closed`. |
| `category` | `field_mismatch`, `missing_in_a`, `missing_in_b`, `duplicate_key`, `invalid_data`, `unprocessed`. |
| `job_id` | Integer; matches exceptions of that job in the active organization. |
| `assignee_id` | Integer; filter by assignee. |
| `unassigned` | Boolean (default false); only unassigned exceptions. Combined with `assignee_id` → `422 validation_error`. |
| `date_from`, `date_to` | Filter by `created_at`. |
| `q` | Searches title and `record_key`; if `q` is all digits it also matches exception `id`. |
| `sort_by` | `updated_at` (default), `created_at`, `status`, `id`. |
| `sort_order` | `desc` by default; `asc` allowed. |
| `page`, `page_size` | Standard. |

Response `200 Page<ExceptionListItem>`:

```json
{
  "id": 3, "title": "Field mismatch: E003", "category": "field_mismatch", "status": "open",
  "record_key": "E003",
  "job": {"id": 21, "name": "Employee reconciliation - December 2026"},
  "assignee": {"id": 7, "full_name": "Grace Hopper", "email": "grace@acme.example"},
  "created_at": "2026-12-24T10:00:05Z", "updated_at": "2026-12-24T10:00:05Z",
  "resolved_at": null, "closed_at": null
}
```

### 9.2 `GET /exceptions/{exception_id}`

`200 ExceptionDetail` = list fields plus:

```json
{
  "result": {
    "id": 3, "classification": "mismatched", "record_key": "E003",
    "row_numbers_a": [3], "row_numbers_b": [3],
    "details": [
      {"id": 3, "field_name": "salary", "detail_type": "value_mismatch",
       "dataset_a_value": "55000.00", "dataset_b_value": "55001.00",
       "difference_description": "B - A = 1; tolerance 0.01"}
    ]
  },
  "comments": [
    {"id": 11, "body": "Payroll confirmed the new salary starts next month.", "author": {"id": 7, "full_name": "Grace Hopper"}, "created_at": "2026-12-24T11:00:00Z"}
  ],
  "history": [
    {"id": 1, "action": "created", "actor": null, "from_value": null, "to_value": "open", "from_label": null, "to_label": "open", "note": null, "created_at": "2026-12-24T10:00:05Z"},
    {"id": 2, "action": "assigned", "actor": {"id": 3, "full_name": "Ada Lovelace"}, "from_value": null, "to_value": "7", "from_label": "Unassigned", "to_label": "Grace Hopper", "note": null, "created_at": "2026-12-24T10:30:00Z"},
    {"id": 3, "action": "commented", "actor": {"id": 7, "full_name": "Grace Hopper"}, "from_value": null, "to_value": null, "from_label": null, "to_label": null, "note": "Payroll confirmed the new salary starts next month.", "created_at": "2026-12-24T11:00:00Z"}
  ],
  "available_transitions": ["in_progress", "resolved"]
}
```

- `comments` and `history` are chronological ascending by `(created_at, id)`.
- `from_value` / `to_value` are raw stored values (status strings or user IDs as strings). `from_label` / `to_label` are API-resolved display labels for assignment actions (`Unassigned`, user full name, or `Unknown user`). They are `null` for non-assignment actions and for event fields that do not apply.
- `available_transitions` is computed from the transition table in section 9.3 and listed in that order.
- Every non-matched result has exactly one exception; `result` is always present.

### 9.3 `PATCH /exceptions/{exception_id}`

Request fields (unknown fields rejected):

| Field | Rules |
|---|---|
| `assignee_id` | Optional; integer or `null`. `null` unassigns. Omit to leave unchanged. |
| `status` | Optional; target status. Omit to leave unchanged. |
| `note` | Optional string, 1–4,000 characters after trim. Required for target `resolved`, `closed`, `reopened`. A blank note is rejected (`422 validation_error`). |

At least one of `assignee_id` or `status` must be present; `note` alone → `422 validation_error`. `assignee_id` validation: the target must be an active member of the active organization with role `administrator` or `analyst`, otherwise `422 invalid_assignee` (this includes nonexistent users, viewers, inactive users, and non-members). Setting `assignee_id` to the current assignee is a no-op.

Allowed transitions and note requirements:

| Current status | Target | Allowed? | Note |
|---|---|:---:|---|
| `open` | `in_progress` | Yes | Optional |
| `open` | `resolved` | Yes | Required |
| `in_progress` | `resolved` | Yes | Required |
| `resolved` | `closed` | Yes | Required |
| `resolved` | `reopened` | Yes | Required |
| `closed` | `reopened` | Yes | Required |
| `reopened` | `in_progress` | Yes | Optional |
| `reopened` | `resolved` | Yes | Required |
| any | same status | No → `409 invalid_status_transition` | — |
| all other pairs (for example `open → closed`, `in_progress → closed`, `closed → in_progress`) | | No → `409 invalid_status_transition` | — |

Missing required note → `422 note_required`. Note is stored on the `status_changed` history row; assignment history rows have `note = null`.

Processing inside one transaction:

1. Load exception in active org (`404 not_found` if absent) and lock it `FOR UPDATE`.
2. Validate assignee (if field present and changed), transition (if status present), and note.
3. If assignee changes: update `assignee_id`, insert history (`assigned` or `unassigned`), insert audit (`exception.assigned` or `exception.unassigned`).
4. If status present: update `status`; set or clear `resolved_at` / `closed_at` per section 9.5; insert history (`status_changed`, from/to, note); insert audit (`exception.status_changed`).
5. Update `exceptions.updated_at` when assignment or status changed; commit.
6. After commit: if a new assignee was set, trigger notification `exception_assigned` (non-blocking for the response result; failures are logged in `notification_logs`).
7. Return `200 ExceptionDetail`. If only a no-op assignment was sent, return `200` unchanged with no history or audit entries.

History rows for a request that changes both assignee and status are inserted in that order and get increasing IDs/timestamps in that order.

### 9.4 `POST /exceptions/{exception_id}/comments`

Request: `{"body": "Checked with payroll; correction scheduled for next run."}`; body required, trimmed, 1–4,000 characters. One transaction inserts the comment and a history row (`commented`, `note = body`), audit `exception.commented`, and returns `201`:

```json
{"id": 11, "body": "Checked with payroll; correction scheduled for next run.", "author": {"id": 7, "full_name": "Grace Hopper"}, "created_at": "2026-12-24T11:00:00Z"}
```

Comments do not change `exceptions.status` or `exceptions.updated_at`. A missing/foreign exception returns `404 not_found`. Viewers receive `403 forbidden`.

### 9.5 Timestamp rules

| Transition | `resolved_at` | `closed_at` |
|---|---|---|
| → `in_progress` | unchanged | unchanged |
| → `resolved` | set to now | must already be `null`; left `null` |
| → `closed` (from resolved only) | unchanged (keeps resolution time) | set to now |
| → `reopened` | cleared to `null` | cleared to `null` |

Reopening clears timestamps on the exception row; prior timestamps remain visible in `exception_history` and audit logs.

---

## 10. Reports

| Method & path | Access | Purpose |
|---|---|---|
| `POST /reports` | SA, AD, AN · rate-limited (report creation) | Generate an XLSX, CSV, or PDF report for a completed job. |
| `GET /reports` | All org roles | Report library with filters. |
| `GET /reports/{report_id}` | All org roles | Report metadata. |
| `GET /reports/{report_id}/download` | All org roles | Stream the stored report file. |

### 10.1 `POST /reports`

Request: `{"job_id": 21, "format": "pdf"}`, format in `xlsx`, `csv`, `pdf`.

- Job must exist in the active organization (`404 not_found`) and be `completed`; otherwise `409 report_requires_completed_job`.
- Response `201 ReportDetail` and `Location: /api/v1/reports/{report_id}`.
- If generation fails after the request is authorized, the API records a `failed` report row and audit `report.generation_failed`, removes temp files, and returns `500 report_generation_failed` with the request ID. The failed row has `status='failed'`, no file fields, and `error_message` with a safe reason.

### 10.2 Report response shape

```json
{
  "id": 9,
  "organization": {"id": 1, "name": "Acme Analytics"},
  "job": {"id": 21, "name": "Employee reconciliation - December 2026", "status": "completed", "scenario": "employee"},
  "format": "pdf",
  "status": "ready",
  "download_filename": "datasync-job-21-20261224T101500Z.pdf",
  "file_size_bytes": 48210,
  "file_sha256": "9f2e...64 hex chars...",
  "row_limit_applied": null,
  "error_message": null,
  "generated_by": {"id": 7, "full_name": "Grace Hopper"},
  "created_at": "2026-12-24T10:15:00Z"
}
```

For a `failed` row, `download_filename` is still present (the name it would have used), while `file_size_bytes`, `file_sha256`, and `row_limit_applied` are `null`; `error_message` is set. `row_limit_applied` is set only for PDF reports whose detail table was truncated (value = configured cap, default 500).

### 10.3 `GET /reports`

Query: `date_from`, `date_to` (created_at), `job_status` (`queued|running|completed|failed`), `format`, `status`, `job_id`, `sort_by=created_at|format|status` (default `created_at`), `sort_order=desc`, `page`, `page_size`. Response `200 Page<ReportDetail>`.

Header `X-Organization-Id` is required and defines the active organization for every caller, including Super Admin. Reports from other organizations return `404 not_found`; a Super Admin switches organizations through the header (and the UI organization switcher). There is no cross-organization report listing.

### 10.4 `GET /reports/{report_id}`

Returns `200 ReportDetail` when the report belongs to the active organization, otherwise `404 not_found` for every role, including Super Admin. Failed reports are returned normally with `status='failed'`.

### 10.5 `GET /reports/{report_id}/download`

- Not found in the active organization → `404 not_found` for every role, including Super Admin.
- `status='failed'` → `409 report_not_available`.
- Ready row but file missing on disk → `410 report_file_missing` (logged server-side; audit `report.download_failed` is appended in a separate transaction).
- Success → `200` file stream with `Content-Type` (`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `text/csv; charset=utf-8`, or `application/pdf`), `Content-Length`, and `Content-Disposition: attachment; filename="<download_filename>"`. Audit `report.downloaded` is written before streaming begins, scoped to the active organization.
- Downloads are allowed for Viewer. Streaming errors after headers are sent are logged with the request ID; the audit row remains as evidence of the attempt.

Report content requirements, sheet names, PDF truncation notice, and formula-injection sanitization are defined in [01-requirements.md](01-requirements.md) (RPT-01..RPT-10) and implemented in Phase 10.

---

## 11. Dashboard

`GET /dashboard` — all org roles. Query: `days` (integer 7–365, default 30), `scenario` (optional enum). Header `X-Organization-Id` required.

Semantics:

- `summary` is **all-time and organization-wide**, unaffected by `days` and `scenario`. Only completed jobs contribute rows/counts. `total_jobs` counts jobs in all statuses.
- `window` covers UTC calendar days from `date_to − (days − 1)` through today (`date_to = today`), both inclusive.
- `trend` has exactly one entry per day in the window, including zero-activity days, ordered ascending. It includes completed jobs whose `completed_at` falls on that UTC date and match `scenario` when provided.
- `exception_distribution` counts exceptions created in the window by category, filtered by `scenario` through their job when provided. All six categories appear in the fixed order `field_mismatch`, `missing_in_a`, `missing_in_b`, `duplicate_key`, `invalid_data`, `unprocessed`, including zeros.
- `recent_jobs` lists the five newest jobs created in the window matching `scenario` (any status), newest first.
- `recent_activity` lists the eight newest audit entries for the active organization created in the window, newest first. It is not filtered by `scenario` because audit rows do not carry a scenario.

Response `200`:

```json
{
  "generated_at": "2026-12-24T12:00:00Z",
  "window": {"days": 30, "date_from": "2026-11-25", "date_to": "2026-12-24", "scenario": null},
  "summary": {
    "total_jobs": 18,
    "completed_jobs": 16,
    "total_records_processed": 24000,
    "result_groups": 12500,
    "matched": 11800,
    "mismatched": 350,
    "missing": 120,
    "missing_in_a": 45,
    "missing_in_b": 75,
    "duplicate": 90,
    "invalid": 130,
    "unprocessed": 10,
    "open_exceptions": 520,
    "resolved_exceptions": 180,
    "success_rate": 94.4
  },
  "trend": [
    {
      "date": "2026-11-25", "jobs_completed": 0, "records_processed": 0,
      "result_groups": 0, "matched": 0, "mismatched": 0, "missing": 0,
      "duplicate": 0, "success_rate": null
    }
  ],
  "exception_distribution": [
    {"category": "field_mismatch", "count": 12},
    {"category": "missing_in_a", "count": 3},
    {"category": "missing_in_b", "count": 4},
    {"category": "duplicate_key", "count": 2},
    {"category": "invalid_data", "count": 1},
    {"category": "unprocessed", "count": 0}
  ],
  "recent_jobs": ["...JobSummary objects, same shape as GET /reconciliation items..."],
  "recent_activity": [
    {
      "id": 812, "action": "reconciliation.completed", "summary": "Reconciliation job 'Employee reconciliation - December 2026' completed.",
      "actor": null, "entity_type": "reconciliation_job", "entity_id": "21",
      "created_at": "2026-12-24T10:00:05Z"
    }
  ]
}
```

Summary formulas:

| Field | Formula |
|---|---|
| `total_jobs` | Count of all jobs in org. |
| `completed_jobs` | Count of jobs with status `completed`. |
| `total_records_processed` | Sum of `rows_a + rows_b` over completed jobs. |
| `result_groups` | Sum of `result_count` over completed jobs. |
| `matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate`, `invalid`, `unprocessed` | Sum of the respective count column over completed jobs. |
| `missing` | `missing_in_a + missing_in_b`. |
| `open_exceptions` | Exceptions with status `open`, `in_progress`, or `reopened` (all time). |
| `resolved_exceptions` | Exceptions with status `resolved` or `closed` (all time). |
| `success_rate` | `sum(matched) / sum(result_count) × 100` over completed jobs, 2 decimals (`ROUND_HALF_UP`), or `null` if `result_groups == 0`. |

Trend item success rate uses that day's `matched / result_groups × 100` (2 decimals) or `null` when the day has no result groups. Trend `missing` sums `missing_in_a_count + missing_in_b_count`.

---

## 12. Audit logs

`GET /audit-logs` — Super Admin and organization Administrator. Header `X-Organization-Id` is required for all callers.

| Param | Rules |
|---|---|
| `scope` | `organization` (default) or `all`. `all` is Super Admin only; Administrators sending it receive `403 forbidden_query_parameter`. |
| `organization_id` | Super Admin only, and only valid with `scope=all`. Narrows results to that organization. Non-Super-Admins sending it, or using it with `scope=organization`, receive `403 forbidden_query_parameter`. |
| `action` | Exact action string from the catalog (≤ 80 chars). |
| `entity_type`, `entity_id` | Exact filters. |
| `actor_user_id` | Integer. |
| `date_from`, `date_to` | Filter by `created_at`. |
| `q` | Searches `summary` and `action`, max 200. |
| `sort_by` | `created_at` (default) or `action`; `sort_order=desc` default. |
| `page`, `page_size` | Standard. |

Scope semantics:

- `scope=organization`: rows with `organization_id = active org`.
- `scope=all` (Super Admin): all rows, including platform-level rows with `organization_id = null`. With `organization_id=<id>`, only rows for that organization.
- Administrators never see platform-level rows or other organizations' rows.

Response `200 Page<AuditLogItem>`:

```json
{
  "id": 812,
  "organization": {"id": 1, "name": "Acme Analytics"},
  "actor": {"id": 3, "full_name": "Ada Lovelace", "email": "ada@acme.example"},
  "action": "reconciliation.completed",
  "entity_type": "reconciliation_job",
  "entity_id": "21",
  "summary": "Reconciliation job 'Employee reconciliation - December 2026' completed.",
  "metadata": {"worker_id": "worker-1", "attempt": 1, "result_count": 14},
  "ip_address": null,
  "request_id": "7f0c6c1e-7cc9-4d6d-9a8b-0e2f9f0d6a11",
  "created_at": "2026-12-24T10:00:05Z"
}
```

`organization` and `actor` are `null` when the stored foreign key is null. `metadata` is returned as stored JSON (or null). `user_agent` is stored but not returned by the list endpoint in v1.

---

## 13. Audit action catalog

`organization_id` is the active organization unless stated otherwise. Actor is the authenticated user unless stated as System. Metadata lists only safe, bounded keys; implementations may add keys but must never include secrets, tokens, raw file bytes, or full rows.

| Action | Actor | `entity_type` / `entity_id` | Typical metadata |
|---|---|---|---|
| `auth.register` | User | `user` / user ID | `{organization_id}` |
| `auth.login` | User | `user` / user ID | `{}` (no org) |
| `auth.login_failed` | Anonymous | `null` | `{email}` (no org; never the password) |
| `auth.token_issued` | User | `user` / user ID | `{}` (no org) |
| `auth.logout` | User | `user` / user ID | `{}` (no org) |
| `auth.profile_updated` | User | `user` / user ID | `{changed_fields}` (no org) |
| `auth.password_changed` | User | `user` / user ID | `{}` (no org) |
| `auth.rate_limited` | Anonymous or User | `null` | `{bucket}` (no org; logged independently) |
| `organization.created` | User | `organization` / org ID | `{name, slug}` |
| `organization.updated` | User | `organization` / org ID | `{changed_fields}` |
| `member.added` | User | `organization_member` / target user ID | `{user_id, email, role}` |
| `member.role_changed` | User | `organization_member` / target user ID | `{user_id, from_role, to_role}` |
| `member.removed` | User | `organization_member` / target user ID | `{user_id, email, role}` |
| `user.activated` | Super Admin | `user` / user ID | `{email}` (no org) |
| `user.deactivated` | Super Admin | `user` / user ID | `{email}` (no org) |
| `user.system_role_changed` | Super Admin | `user` / user ID | `{email, from_role, to_role}` (no org) |
| `user.profile_updated` | Super Admin | `user` / user ID | `{changed_fields}` (no org) |
| `dataset.uploaded` | User | `dataset` / dataset ID | `{original_filename, file_format, row_count, column_count, file_sha256}` |
| `dataset.upload_rejected` | User | `dataset` / `null` | `{filename, reason_code}` (summary has safe reason) |
| `dataset.updated` | User | `dataset` / dataset ID | `{changed_fields}` |
| `dataset.deleted` | User | `dataset` / dataset ID | `{name, original_filename, row_count, column_count}` |
| `mapping.created` | User | `column_mapping` / mapping ID | `{name, scenario, field_count}` |
| `mapping.updated` | User | `column_mapping` / mapping ID | `{name, scenario, field_count}` |
| `mapping.duplicated` | User | `column_mapping` / new mapping ID | `{source_mapping_id, name}` |
| `mapping.deleted` | User | `column_mapping` / mapping ID | `{name}` |
| `reconciliation.created` | User | `reconciliation_job` / job ID | `{dataset_a_id, dataset_b_id, mapping_id, scenario}` |
| `reconciliation.started` | System | `reconciliation_job` / job ID | `{worker_id, attempt}` |
| `reconciliation.completed` | System | `reconciliation_job` / job ID | `{worker_id, attempt, result_count, matched_count}` |
| `reconciliation.failed` | System | `reconciliation_job` / job ID | `{worker_id, attempt, failure_type, reason_code, retry_count}` — terminal failure only |
| `reconciliation.retry_scheduled` | System | `reconciliation_job` / job ID | `{attempt, previous_worker_id, failure_type, reason_code, retry_count, delay_seconds, next_attempt_at}` |
| `exception.assigned` | User | `exception` / exception ID | `{job_id, from_assignee_id, to_assignee_id}` |
| `exception.unassigned` | User | `exception` / exception ID | `{job_id, from_assignee_id}` |
| `exception.status_changed` | User | `exception` / exception ID | `{job_id, from_status, to_status}` |
| `exception.commented` | User | `exception` / exception ID | `{job_id, comment_id}` |
| `report.generated` | User | `report` / report ID | `{job_id, format, file_size_bytes, row_limit_applied}` |
| `report.generation_failed` | User | `report` / report ID (if a failed row was created) | `{job_id, format, reason_code}` |
| `report.downloaded` | User | `report` / report ID | `{job_id, format, download_filename}` |
| `report.download_failed` | User | `report` / report ID | `{job_id, reason_code}` (e.g. file missing) |

Notes:

- Worker/system actions use `actor_user_id = null`, `ip_address = null`, and `request_id = null`.
- Report-related audit rows use the active organization, which is also the report's organization. A Super Admin must switch the active organization before viewing or downloading another organization's report.
- Exception status and assignment changes produce both an `exception_history` row (case timeline) and an `audit_logs` row (security/business audit). Comment additions produce both as well.
- `auth.login_failed` and `auth.rate_limited` are written outside any business transaction; failed attempts for unknown emails have `organization_id = null`.

---

## 14. Health and documentation endpoints

| Endpoint | Auth | Response |
|---|---|---|
| `GET /health` | None | `200 {"status":"ok","service":"datasync-enterprise","version":"<app version>"}`; no database check. |
| `GET /ready` | None | `200 {"status":"ready","database":"ok"}` after `SELECT 1`; `503 service_unavailable` envelope if the DB check fails. |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | None when `DOCS_ENABLED=true`; absent (`404`) when disabled | OpenAPI documentation. Production defaults to disabled. |

OpenAPI tags: `auth`, `organizations`, `users`, `datasets`, `mappings`, `reconciliation`, `exceptions`, `reports`, `dashboard`, `audit`, `health`. The OpenAPI document includes the Bearer security scheme and documents cookie authentication in descriptions; `X-Organization-Id` is documented as a required header parameter on org-context routes.

---

## 15. Endpoint quick reference

| # | Method | Path | Org header | Min role | Rate-limited |
|---:|---|---|:---:|---|---|
| 1 | POST | `/auth/register` | No | public | Yes |
| 2 | POST | `/auth/login` | No | public | Yes |
| 3 | POST | `/auth/token` | No | public | Yes |
| 4 | POST | `/auth/logout` | No | public/idempotent | No |
| 5 | GET | `/auth/me` | No | any user | No |
| 6 | PATCH | `/auth/me` | No | any user | No |
| 7 | POST | `/auth/change-password` | No | any user | Yes |
| 8 | GET | `/organizations` | No | any user | No |
| 9 | POST | `/organizations` | No | SA, or admin in at least one org | No |
| 10 | GET | `/organizations/{id}` | No | member or SA | No |
| 11 | PATCH | `/organizations/{id}` | No | org admin or SA | No |
| 12 | GET | `/organizations/{id}/members` | No | member or SA | No |
| 13 | POST | `/organizations/{id}/members` | No | org admin or SA | No |
| 14 | PATCH | `/organizations/{id}/members/{user_id}` | No | org admin or SA | No |
| 15 | DELETE | `/organizations/{id}/members/{user_id}` | No | org admin or SA | No |
| 16 | GET | `/users` | No | SA | No |
| 17 | PATCH | `/users/{user_id}` | No | SA | No |
| 18 | POST | `/datasets/upload` | Yes | analyst | Yes |
| 19 | GET | `/datasets` | Yes | viewer | No |
| 20 | GET | `/datasets/{id}` | Yes | viewer | No |
| 21 | GET | `/datasets/{id}/preview` | Yes | viewer | No |
| 22 | PATCH | `/datasets/{id}` | Yes | analyst | No |
| 23 | DELETE | `/datasets/{id}` | Yes | analyst | No |
| 24 | GET | `/mappings` | Yes | viewer | No |
| 25 | POST | `/mappings` | Yes | analyst | No |
| 26 | GET | `/mappings/{id}` | Yes | viewer | No |
| 27 | PUT | `/mappings/{id}` | Yes | analyst | No |
| 28 | POST | `/mappings/{id}/duplicate` | Yes | analyst | No |
| 29 | DELETE | `/mappings/{id}` | Yes | analyst | No |
| 30 | POST | `/reconciliation` | Yes | analyst | Yes |
| 31 | GET | `/reconciliation` | Yes | viewer | No |
| 32 | GET | `/reconciliation/{id}` | Yes | viewer | No |
| 33 | GET | `/reconciliation/{id}/results` | Yes | viewer | No |
| 34 | GET | `/exceptions` | Yes | viewer | No |
| 35 | GET | `/exceptions/{id}` | Yes | viewer | No |
| 36 | PATCH | `/exceptions/{id}` | Yes | analyst | No |
| 37 | POST | `/exceptions/{id}/comments` | Yes | analyst | No |
| 38 | POST | `/reports` | Yes | analyst | Yes |
| 39 | GET | `/reports` | Yes | viewer | No |
| 40 | GET | `/reports/{id}` | Yes | viewer | No |
| 41 | GET | `/reports/{id}/download` | Yes | viewer | No |
| 42 | GET | `/dashboard` | Yes | viewer | No |
| 43 | GET | `/audit-logs` | Yes | org admin or SA | No |
| 44 | GET | `/health` | No | public | No |
| 45 | GET | `/ready` | No | public | No |

“Min role: analyst” means Super Admin, Administrator, or Analyst. “Min role: viewer” means any organization role plus Super Admin. Organization-management rows are authorized per path organization, not the active header.

