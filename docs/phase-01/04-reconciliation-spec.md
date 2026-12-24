# 04 — Reconciliation Engine Specification

> **Phase 1 deliverable** · Normative algorithm contract for Phase 6 and all tests  
> The engine is a pure Python package (`app/engine/`) with no FastAPI, SQLAlchemy, pandas, filesystem, or network imports. Everything below is deterministic and side-effect free.

---

## 1. Guarantees

1. **No mutation of inputs.** The engine never edits input row dictionaries, input sequences, stored files, or configuration objects.
2. **Deterministic output.** The same row lists and configuration produce byte-for-byte identical logical output in the same order.
3. **Complete accounting.** Every input row from Dataset A and Dataset B belongs to exactly one result group, either as the single row of a group or as one of several occurrences in a duplicate group.
4. **Original values preserved.** Detail rows carry the original stored cell text for each side; normalized or parsed values are used only for comparison and never replace `dataset_a_value` / `dataset_b_value`.
5. **Explicit precedence.** Each result group receives exactly one classification, chosen by the fixed precedence in section 3.
6. **No silent coercion.** Values that cannot be parsed according to their configured type become `invalid` (or are not evaluated when the record is missing). Values are never silently rounded to fit a type.
7. **No decimal floats.** Numeric comparisons use Python `Decimal`; tolerance is a decimal value.

---

## 2. Inputs

### 2.1 Rows

- `rows_a: Sequence[Mapping[str, str | None]]`
- `rows_b: Sequence[Mapping[str, str | None]]`
- Each row maps column name → raw cell text. `None` means an absent/empty cell (empty CSV cell, empty Excel cell). CSV empty cells may arrive as `""`; the engine treats `None` and any whitespace-only text as **empty** for comparison.
- Row numbers are **1-based data row indices** in the row sequence (`enumerate(rows, start=1)`). The header row is not counted. Excel worksheet row = data row number + 1.
- All column names referenced by configuration must exist in every row mapping; rows are expected to be rectangular. Missing column keys raise `EngineConfigError`.

### 2.2 Configuration

The engine receives the `config_snapshot` fields portion (identical to the job snapshot, section 6.1 of [03-data-model.md](03-data-model.md)).

| Field | Type | Rules |
|---|---|---|
| `schema_version` | int | Must be `1`. |
| `key_fields` | list[str] | Non-empty; each must name a mapped field with `is_key=True` and `comparison_type='string'`; order defines composite key order. |
| `fields` | list[FieldRule] | 1–50 entries, ordered by `position` 1..N; unique `dataset_a_column`; unique `dataset_b_column`; `is_key` fields are a subset of `key_fields`. |
| `fields[].dataset_a_column` | str | Exact column name in Dataset A. |
| `fields[].dataset_b_column` | str | Exact column name in Dataset B. |
| `fields[].comparison_type` | `string`, `number`, `date`, `boolean` | Key fields must be `string`. |
| `fields[].normalize_whitespace` | bool | Default `true`. |
| `fields[].normalize_case` | bool | Default `false`. |
| `fields[].is_required` | bool | Default `false`; ignored for key fields (keys are always required). |
| `fields[].numeric_tolerance` | decimal string or null | Allowed only for `number`; `>= 0`; maximum 15 integer digits and 6 fractional digits. Default `0`. |
| `fields[].date_formats` | list[str] or null | Allowed only for `date`; 1–10 patterns, each ≤ 32 characters, using only the directives in section 5.3. `null` means built-in formats only. |

Configuration is validated before any row is processed. Violations raise `EngineConfigError`; the job fails rather than producing a misleading result.

`unprocessed` is **not** a configuration-validation outcome. It is reserved for a valid job whose individual group could not be processed because of an unexpected runtime error (section 9.3).

---

## 3. Algorithm overview and precedence

```mermaid
flowchart TB
    A["Validate configuration and column presence"] --> B["Evaluate every Dataset A row:<br/>normalize key components or mark key-invalid"]
    B --> C["Evaluate every Dataset B row:<br/>normalize key components or mark key-invalid"]
    C --> D["Group valid-key rows by normalized key tuple on each side"]
    D --> E["For each key in sorted union of A and B keys"]
    E --> F{"Rows in A > 1 or rows in B > 1?"}
    F -->|"yes"| G["duplicate<br/>1 detail: duplicate_key"]
    F -->|"no"| H{"Present in B only?"}
    H -->|"yes"| I["missing_in_a<br/>no details"]
    H -->|"no"| J{"Present in A only?"}
    J -->|"yes"| K["missing_in_b<br/>no details"]
    J -->|"no"| L["Paired record: validate and compare mapped fields in order"]
    L --> M{"Any invalid field value?"}
    M -->|"yes"| N["invalid<br/>one invalid_value detail per bad field"]
    M -->|"no"| O{"Any field difference?"}
    O -->|"yes"| P["mismatched<br/>one value_mismatch detail per differing field"]
    O -->|"no"| Q["matched<br/>no details"]
    G --> R["Append key-invalid rows from A, then B, as invalid"]
    I --> R
    K --> R
    N --> R
    P --> R
    Q --> R
    R --> S["Compute stats, assert invariants, return Outcome"]
```

### 3.1 Classification precedence (strict)

For each result group, the **first** matching rule determines the classification:

| Priority | Condition | Classification | Exception category |
|---:|---|---|---|
| 1 | A row has no usable business key (any key component empty after checking raw text) | `invalid` | `invalid_data` |
| 2 | For a valid key, Dataset A or Dataset B has more than one row with that key | `duplicate` | `duplicate_key` |
| 3 | Key exists in B only (exactly one row in B, none in A) | `missing_in_a` | `missing_in_a` |
| 4 | Key exists in A only (exactly one row in A, none in B) | `missing_in_b` | `missing_in_b` |
| 5 | Paired rows (one in each) and at least one mapped field is invalid (required empty or unparsable type) | `invalid` | `invalid_data` |
| 6 | Paired rows, all fields valid, and at least one mapped field differs | `mismatched` | `field_mismatch` |
| 7 | Paired rows and all mapped fields compare equal | `matched` | none |
| — | Unexpected runtime error while processing one unit | `unprocessed` | `unprocessed` |

Consequences of this precedence:

- Duplicate detection happens before missing detection: a key with 2 rows in A and 0 rows in B is `duplicate`, not `missing_in_b`.
- Missing records are **not** field-validated. A record present only in A with an invalid salary is still `missing_in_b`; its data-quality problem is outside this pairing.
- A paired record with invalid values is `invalid` even if other fields also differ. Details contain only the invalid fields, not mismatches.
- Key-invalid rows are never grouped with anything, even if two rows on the same side have the same raw text in the other key columns.

---

## 4. Value handling and normalization

### 4.1 Empty values

A raw value is **empty** when it is `None`, `""`, or a string containing only Unicode whitespace. Emptiness is checked on the raw value before any normalization setting is applied, except that surrounding whitespace is ignored for this test.

When a raw value is empty and a detail row stores it, `dataset_a_value` / `dataset_b_value` is `null` and the other side keeps its raw text (if any).

### 4.2 Whitespace normalization (`normalize_whitespace = true`)

1. Strip leading and trailing Unicode whitespace.
2. Replace every run of one or more Unicode whitespace characters (`\s+` in Python) with a single ASCII space (`" "`).

When `normalize_whitespace = false`, the raw string is used unchanged for comparison; emptiness is still determined as in section 4.1. Internal tabs, newlines, non-breaking spaces, and repeated spaces therefore remain significant.

### 4.3 Case normalization (`normalize_case = true`)

- Uses Python `str.casefold()` (full Unicode case folding, not just ASCII lowercase).
- Applied to `string` fields and business keys only. Number, date, and boolean parsers are inherently case-insensitive where applicable.
- No accent folding, transliteration, Unicode NFC/NFKC normalization, or fuzzy matching is performed. `"José"` and `"Jose"` differ; `"Straße"` casefolds to `"strasse"`.

Order for string fields: emptiness check → whitespace normalization (if enabled) → casefold (if enabled) → equality comparison. For key fields the same order is used.

### 4.4 Original vs normalized values

| Value | Where it appears |
|---|---|
| Raw stored value | `dataset_a_value`, `dataset_b_value`; dataset preview; source file. |
| Normalized / parsed value | Only inside the engine for comparison and inside `difference_description` where explicitly stated. |

A field can match even when raw values differ (for example, `"  alice   smith "` vs `"Alice Smith"` with whitespace and case normalization). The result is `matched` and no mismatch detail is produced. Raw values remain available in dataset preview and the source file.

---

## 5. Type rules

### 5.1 String fields and business keys

**Type value:** unchanged raw string after optional normalization. String fields are never parsed into numbers/dates/booleans.

**Key evaluation (per row, per key field in `key_fields` order):**

1. Read the raw value from the Dataset A or Dataset B key column respectively.
2. If the raw value is empty → the row is key-invalid for that side. Record the key component's Dataset A column name as the field name.
3. Otherwise normalize the raw text: whitespace normalization if enabled, then casefold if enabled. Leading zeros are preserved (`"00123"` remains `"00123"`).
4. The normalized string is the key component. Key values are never converted to numbers or dates.

A row with at least one empty key component is key-invalid. The engine checks every key component so that all empty components are reported, then emits one `record_error` detail for each empty component in key order. A key-invalid row is never added to a key group and is never paired with a row from the other side.

**Canonical tuple:** key components in `key_fields` order.

**Display key (`record_key`):** `" | ".join(components)`.

**Key hash (`record_key_hash`):**

```python
payload = json.dumps(list(components), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
record_key_hash = hashlib.sha256(payload).hexdigest()  # lowercase hex, 64 characters
```

The hash is for identity/uniqueness in storage, not security. Display keys and hashes are computed from normalized components. Two raw keys that normalize identically share a display key and hash.

### 5.2 Number fields (`comparison_type = "number"`)

1. If empty, apply section 5.5.
2. Strip surrounding whitespace. Do not remove internal spaces, commas, currency symbols, percent signs, or non-breaking spaces.
3. The token must match `^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$` and be at most 64 characters long. If not → invalid value.
4. Parse with `decimal.Decimal(token)` inside a high-precision local decimal context (precision 100). Reject non-finite values (NaN, Infinity), which the regex already excludes.
5. Compare numerically: `difference = b_decimal - a_decimal`.
6. Values are equal when `abs(difference) <= tolerance`, where tolerance is the configured `numeric_tolerance` or `Decimal("0")` when null.

**Examples of accepted tokens:** `50000`, `50000.00`, `+12.5`, `-3`, `.5`, `1e3`.
**Examples rejected as invalid:** `"50,000"`, `"$50000"`, `"12%"`, `"1 000"`, `"N/A"`, `"--5"`, `"NaN"`.

**Canonical decimal text** used in descriptions and parsed output:

- Zero (including negative zero) → `"0"`.
- Otherwise `format(value.normalize(), "f")`: no exponent notation and no trailing fractional zeros. Examples: `Decimal("50000.00")` → `"50000"`; `Decimal("0.0100")` → `"0.01"`; `Decimal("1E+3")` → `"1000"`.

**Mismatch description:** `"B - A = {canonical(b - a)}; tolerance {canonical(tolerance)}"` (for example `B - A = 1; tolerance 0.01` or `B - A = -0.02; tolerance 0`). Tolerance `0.01` is inclusive: a difference of exactly `0.01` matches.

**Limits:** tolerance is at most `999999999999999.999999` (15 integer digits, 6 fractional digits), matching `DECIMAL(21,6)`.

### 5.3 Date and datetime fields (`comparison_type = "date"`)

1. If empty, apply section 5.5.
2. Strip surrounding whitespace.
3. Try parsers in this order:
   1. Each pattern in `date_formats` in the listed order (if provided) using `datetime.strptime`.
   2. Built-in ISO 8601 parser: `datetime.fromisoformat(value)` (after replacing a single trailing `Z` with `+00:00` when needed). Accepts `YYYY-MM-DD`, `YYYY-MM-DDTHH:MM:SS`, fractional seconds, and timezone offsets.
   3. Built-in `%Y/%m/%d`, then `%d-%m-%Y`, then `%d.%m.%Y`.
4. The first parser that succeeds wins; later format ambiguity does not matter. If none succeeds → invalid value.
5. Time zone handling:
   - Parsed value with a UTC offset (`%z` or ISO offset) → convert to UTC and drop the tzinfo after conversion.
   - Parsed value without an offset or time component → treat as UTC; a date-only value gets time `00:00:00`.
6. Compare the normalized UTC `datetime` values for exact equality (microsecond precision).

**Supported custom directives (`date_formats`):** `%Y`, `%y`, `%m`, `%d`, `%H`, `%M`, `%S`, `%f`, `%z`, and `%%`. Any other `%` directive is rejected at configuration validation. Patterns are limited to 32 characters and 1–10 entries per field. Two-digit years follow Python `strptime` (`00–68 → 2000–2068`, `69–99 → 1969–1999`).

**Slash formats are intentionally not built in.** `01/02/2026` is ambiguous (2 January vs 1 February); users who need it must choose `%d/%m/%Y` or `%m/%d/%Y` explicitly. Built-in formats cover ISO 8601, `YYYY/MM/DD`, `DD-MM-YYYY`, and `DD.MM.YYYY`.

**Canonical date text:** UTC ISO 8601 with `Z`; omit fractional seconds when zero, otherwise output microseconds without trailing zeros. Examples: `2026-01-31T00:00:00Z`, `2026-01-31T14:30:00.250000Z`.

**Mismatch description:** `"Dates differ: A = {canonical(a)}; B = {canonical(b)}"`.

**Examples:**

| Input | Custom formats | Normalized UTC value |
|---|---|---|
| `2026-01-31` | — | `2026-01-31T00:00:00` |
| `2026-01-31 00:00:00` | — | `2026-01-31T00:00:00` (equal to the previous value) |
| `31/01/2026` | `["%d/%m/%Y"]` | `2026-01-31T00:00:00` |
| `01/02/2026` | `["%d/%m/%Y"]` | `2026-02-01T00:00:00` |
| `01/02/2026` | `["%m/%d/%Y"]` | `2026-01-02T00:00:00` |
| `2026-01-31T02:00:00+02:00` | — | `2026-01-31T00:00:00` |
| `2026/02/30` | — | invalid (no such date) |
| `not-a-date` | — | invalid |

Date-only values compare equal to the same midnight datetime. A time component must match exactly; there is no date tolerance.

### 5.4 Boolean fields (`comparison_type = "boolean"`)

1. If empty, apply section 5.5.
2. Trim surrounding whitespace and apply `casefold()`.
3. True tokens: `true`, `yes`, `y`, `1`. False tokens: `false`, `no`, `n`, `0`.
4. Any other token → invalid value.

Booleans are compared by parsed value. `"TRUE"` equals `"1"`; `"yes"` equals `"true"`. There is no numeric tolerance.

### 5.5 Empty values inside paired records

For a paired record (one row in A, one row in B for the same valid key), after duplicate and missing rules have not applied:

| Situation | `is_required` | Outcome for this field |
|---|---|---|
| Both sides empty | `false` | Valid; equal; no detail. |
| Both sides empty | `true` | Invalid: `invalid_value`, description `"Required value is empty in Dataset A and Dataset B"`. |
| Exactly one side empty | `true` | Invalid: `invalid_value`, description `"Required value is empty in Dataset A"` or `"... in Dataset B"`. |
| Exactly one side empty | `false` | Mismatch: `value_mismatch`, description `"Value is empty in Dataset A"` or `"... in Dataset B"`; the empty side's value is `null`. |
| Both non-empty, one or both fail type parsing | either | Invalid: `invalid_value`; description lists the failing sides. |
| Both non-empty and valid | either | Compare parsed/normalized values as defined above. |

Invalid descriptions for parsing failures:

- `"Expected a valid number in Dataset A"`
- `"Expected a valid number in Dataset B"`
- `"Expected a valid number in Dataset A and Dataset B"`

The same pattern is used with `date` and `boolean`.

Field validation for a paired record checks **every** mapped non-key field (keys are non-empty by definition). If one or more fields are invalid, the result is `invalid` and every invalid field gets one detail row, in mapping `position` order. Mismatch details for other valid fields are not emitted in that result.

If no field is invalid, every valid difference becomes a `value_mismatch` detail. Fields are compared in mapping `position` order. The result is `mismatched` if at least one detail exists, otherwise `matched`.

---

## 6. Record grouping and result order

### 6.1 Grouping

1. Evaluate rows of Dataset A in row-number order to build:
   - `groups_a: dict[tuple[str, ...], list[int]]` for valid keys,
   - `invalid_a: list[InvalidRow]` for key-invalid rows.
2. Do the same for Dataset B → `groups_b`, `invalid_b`.
3. `all_keys = sorted(set(groups_a) | set(groups_b))` using Python's lexicographic tuple ordering over Unicode code points.
4. For each key in `all_keys`, decide by precedence and emit exactly one result group.
5. Append key-invalid rows from Dataset A in ascending row-number order, then key-invalid rows from Dataset B in ascending row-number order, each as its own `invalid` result group.

Result groups from valid keys always precede key-invalid groups. Within a valid-key group, row numbers are ascending. A duplicate group contains all occurrence row numbers on each side.

### 6.2 One group per valid key

- The unique constraint `(job_id, record_key_hash)` in `reconciliation_results` relies on this: there is at most one result group per key per job.
- Multiple key-invalid rows have `record_key = null` and `record_key_hash = null`, so the unique constraint permits them.

### 6.3 Row numbers

- `row_numbers_a` is the sorted list of Dataset A data row numbers belonging to the group, or `null` when the side has no rows. The engine always emits an array when rows exist, including singleton arrays like `[3]`.
- Key-invalid Dataset A rows have `row_numbers_a = [n]`, `row_numbers_b = null`; key-invalid Dataset B rows are the mirror.
- Missing-in-A groups have `row_numbers_a = null`, `row_numbers_b = [n]`.

---

## 7. Detail rows by classification

| Classification | `field_name` | `detail_type` | `dataset_a_value` | `dataset_b_value` | `difference_description` | Detail count |
|---|---|---|---|---|---|---:|
| `matched` | — | — | — | — | — | 0 |
| `mismatched` | Dataset A mapped column name | `value_mismatch` | Raw A value (or `null` if empty on A) | Raw B value (or `null` if empty on B) | Description from sections 4–5 | One per differing field |
| `missing_in_a` | — | — | — | — | — | 0 |
| `missing_in_b` | — | — | — | — | — | 0 |
| `duplicate` | `null` | `duplicate_key` | `null` | `null` | `"Key appears {nA} time(s) in Dataset A (rows {list}) and {nB} time(s) in Dataset B (rows {list})"`; omit the parenthetical when the count is 0 | 1 |
| `invalid` (key-invalid row) | Empty key column's Dataset A name | `record_error` | `null` | `null` | `"Business key component is empty in Dataset A"` or `"... in Dataset B"` | One per empty key component |
| `invalid` (paired, invalid fields) | Field's Dataset A column name | `invalid_value` | Raw A value or `null` | Raw B value or `null` | Empty/required/type description from section 5.5 | One per invalid field |
| `unprocessed` | `null` | `unprocessed` | `null` | `null` | `"Record could not be processed because of an internal error"` | 1 |

Rules:

- `difference_count = len(details)` for every result, including `duplicate` (1) and missing (0).
- `difference_description` never embeds full raw values for string/number/date mismatches except concise parsed forms for numbers/dates; raw values live in the value columns. This keeps descriptions under the 1,000-character limit even when cells are 32,767 characters long.
- Exception `title` is generated later by the service from the classification and key (for example `"Field mismatch: E003"`); the engine does not create exception rows.

Duplicate detail examples:

- 2 occurrences in A, 2 in B: `"Key appears 2 time(s) in Dataset A (rows 7, 8) and 2 time(s) in Dataset B (rows 7, 8)"`
- 2 in A, 0 in B: `"Key appears 2 time(s) in Dataset A (rows 4, 9) and 0 time(s) in Dataset B"`

---

## 8. Output, statistics, and invariants

### 8.1 Output structure

```text
Outcome
├── results: list[RecordResult]          # canonical order from section 6
├── rows_a: int                          # len(rows_a input)
├── rows_b: int                          # len(rows_b input)
└── stats: Stats
    ├── result_count
    ├── matched_count
    ├── mismatched_count
    ├── missing_in_a_count
    ├── missing_in_b_count
    ├── duplicate_count
    ├── invalid_count
    ├── unprocessed_count
    └── success_rate: Decimal | None
```

```text
RecordResult
├── classification: str
├── record_key: str | None
├── record_key_hash: str | None
├── row_numbers_a: list[int] | None
├── row_numbers_b: list[int] | None
└── details: list[Detail]

Detail
├── field_name: str | None
├── detail_type: str                 # value_mismatch | invalid_value | duplicate_key | record_error | unprocessed
├── dataset_a_value: str | None
├── dataset_b_value: str | None
└── difference_description: str
```

The service layer adds `organization_id`, `job_id`, and timestamps when persisting. The engine produces no database identifiers.

### 8.2 Statistic formulas

- `result_count = len(results) = matched + mismatched + missing_in_a + missing_in_b + duplicate + invalid + unprocessed`
- `success_rate = null` when `result_count == 0`; otherwise `(Decimal(matched_count) / Decimal(result_count) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
- Records processed for dashboard/display = `rows_a + rows_b`.
- The engine returns `success_rate` as a `Decimal` with two fractional digits (or `None`); the API serializes it as a JSON number with two decimals.

### 8.3 Invariants checked before returning

The engine raises an internal assertion error (which the worker treats as a job failure) if any of these fail:

1. `sum(len(r.row_numbers_a or []) for r in results) == len(rows_a)`
2. `sum(len(r.row_numbers_b or []) for r in results) == len(rows_b)`
3. `len({r.record_key_hash for r in results if r.record_key_hash is not None}) == number of non-invalid result groups with a non-null hash`
4. For every result, `difference_count == len(details)` after persistence conversion; at engine level, the detail list length matches the rules in section 7.
5. Classification counts sum to `result_count`.
6. `matched`, `mismatched`, `missing_in_a`, `missing_in_b`, `duplicate` always have non-null `record_key` and `record_key_hash`; `invalid` paired-field results have non-null key and hash; key-invalid and `unprocessed` results may have null key/hash.
7. No result has `classification == "matched"` with details, or non-matched valid-key groups without the required detail structure.

---

## 9. Error handling

### 9.1 Configuration errors (`EngineConfigError`)

Examples: empty fields, no key field, key field not string, unknown comparison type, tolerance on a non-number field, negative tolerance, invalid date pattern, duplicate mapping columns, missing column in input rows, unsupported `schema_version`.

Handling: the engine raises before processing; this is a **permanent** failure. No automatic retry is scheduled. The worker closes the attempt as `failed_permanent` and marks the job `failed` with a safe error message and reason code. No results are stored.

### 9.2 Job-level processing errors

Examples: dataset file missing/corrupt, row limit exceeded at worker re-parse, inability to read storage, database failure during finalization.

Handling: the worker rolls back any partial finalization work, closes the current `reconciliation_attempts` row, and applies the D6 retry policy (see [02-system-architecture.md](02-system-architecture.md#55-reconciliation-job-lifecycle)). Deterministic problems (unsupported snapshot version, invalid configuration, missing or structurally corrupt dataset evidence, deterministic engine contract errors) are **permanent** and fail the job immediately. Eligible infrastructure problems (stale worker lease, transient database operational errors, temporary storage/I/O unavailability, temporary resource exhaustion) are **transient** and schedule an automatic retry with exponential backoff while the job remains `queued`, up to 3 retries. When retries are exhausted the job is terminal `failed`. A worker that dies leaves the job `running` until stale recovery closes the attempt and applies the same policy. No partial results exist in any case.

### 9.3 Per-group unexpected errors → `unprocessed`

While processing one valid-key group or one key-invalid row, any `Exception` other than configuration errors is caught at the group boundary:

1. Log the error type, job ID (when running in worker), and group position at server side; do not include raw cell values or secrets.
2. Emit one `unprocessed` result group with:
   - `record_key`/`record_key_hash` when they were computed, otherwise `null`;
   - `row_numbers_a` / `row_numbers_b` for the group's rows (for a paired group, both; for a single-side group, that side);
   - one detail with `field_name = null`, `detail_type = "unprocessed"`, both values `null`, and description `"Record could not be processed because of an internal error"`.
3. Continue with remaining groups. `unprocessed_count` is included in `result_count` and lowers the success rate.
4. If the unexpected error happened while evaluating a single row's key, that row becomes `unprocessed` with its side's row number.

`AssertionError` from the final invariants check is not swallowed as unprocessed; it aborts the job because it indicates an engine bug affecting the whole result set. `MemoryError`, `KeyboardInterrupt`, and other `BaseException` subclasses are never caught by the group handler.

Unit tests exercise this path by monkeypatching an internal comparison helper to raise, not through a public "test mode" API.

---

## 10. Worked example

### 10.1 Mapping and configuration

| Position | Dataset A column | Dataset B column | Key | Type | Whitespace norm. | Case norm. | Required | Other |
|---:|---|---|:---:|---|:---:|:---:|:---:|---|
| 1 | `employee_id` | `emp_id` | Yes | string | Yes | No | — | |
| 2 | `employee_name` | `name` | No | string | Yes | Yes | No | |
| 3 | `department` | `department_name` | No | string | Yes | No | No | |
| 4 | `salary` | `monthly_salary` | No | number | — | — | Yes | tolerance `0.01` |
| 5 | `hire_date` | `joining_date` | No | date | — | — | No | formats `["%d/%m/%Y"]` |

### 10.2 Dataset A (`hr_export.csv`)

| Data row | employee_id | employee_name | department | salary | hire_date |
|---:|---|---|---|---:|---|
| 1 | E001 | Alice Smith | Finance | 50000.00 | 31/01/2026 |
| 2 | E002 | Bob Jones | HR | 42000.00 | 15/03/2025 |
| 3 | E003 | Carol Lee | IT | 55000.00 | 01/07/2024 |
| 4 | E004 | Dan Patel | Sales | 48000.00 | 10/10/2023 |
| 5 | E005 | Eve Kim | Finance | 61000.50 | 05/05/2022 |
| 6 | E006 | Frank Ng | Ops | 39000.00 | 12/12/2021 |
| 7 | E007 | Grace Hall | HR | 45000.00 | 03/03/2023 |
| 8 | E007 | Grace Hall | HR | 45000.00 | 03/03/2023 |
| 9 | E008 | Henry Ford | IT | not-a-number | 01/01/2020 |
| 10 | *(empty)* | No Key | Sales | 30000.00 | 01/01/2021 |
| 11 | E009 | Ivy Chen | Finance | 52000.00 | 09/09/2024 |
| 12 | E010 | Jack Ma | Sales | *(empty)* | 02/02/2022 |

Rows: **12**.

### 10.3 Dataset B (`payroll_export.csv`)

| Data row | emp_id | name | department_name | monthly_salary | joining_date |
|---:|---|---|---|---:|---|
| 1 | E001 | `  alice   smith ` | Finance | 50000.00 | 2026-01-31 |
| 2 | E002 | Bob Jones | HR | 42000.01 | 2025-03-15 |
| 3 | E003 | Carol Lee | IT | 55001.00 | 2024-07-01 |
| 4 | E004 | Dan Patel | Sales | 48000.00 | 2023-10-10 |
| 5 | E005 | Eve Kim | Finance | 61000.49 | 05/05/2022 |
| 6 | E006 | Frank Ng | Ops | 39000.00 | 12/12/2021 |
| 7 | E007 | Grace Hall | HR | 45000.00 | 03/03/2023 |
| 8 | E007 | Grace Hall | HR | 45000.00 | 03/03/2023 |
| 9 | E011 | Kim Possible | IT | 70000.00 | 01/06/2021 |
| 10 | E009 | Ivy Chen | finance | 52000.00 | 09/09/2024 |
| 11 | E010 | Jack Ma | Sales | 55000.00 | 02/02/2022 |
| 12 | E012 | Leo Wong | IT | 60000.00 | not-a-date |
| 13 | E013 | Mia Park | Ops | 41000.00 | 04/04/2020 |

Rows: **13**. Spaces in row 1 `name` are significant and shown deliberately.

### 10.4 Expected results in engine order

Keys sorted lexicographically: `E001, E002, E003, E004, E005, E006, E007, E008, E009, E010, E011, E012, E013`; then the key-invalid row.

| # | Key | Classification | A rows | B rows | Details (mapping order) |
|---:|---|---|---|---|---|
| 1 | E001 | `matched` | [1] | [1] | None. Name matches after whitespace/case normalization; salary equal; date matches via custom `%d/%m/%Y` on A and ISO on B. |
| 2 | E002 | `matched` | [2] | [2] | None. Salary difference `0.01` equals tolerance `0.01` (inclusive). |
| 3 | E003 | `mismatched` | [3] | [3] | `salary`: A `55000.00`, B `55001.00`, `value_mismatch`, `"B - A = 1; tolerance 0.01"`. |
| 4 | E004 | `matched` | [4] | [4] | None. |
| 5 | E005 | `matched` | [5] | [5] | None. Salary difference `-0.01` is within tolerance `0.01`; date `05/05/2022` parses via custom format on both sides. |
| 6 | E006 | `matched` | [6] | [6] | None. |
| 7 | E007 | `duplicate` | [7, 8] | [7, 8] | `field_name` null, `duplicate_key`, `"Key appears 2 time(s) in Dataset A (rows 7, 8) and 2 time(s) in Dataset B (rows 7, 8)"`. |
| 8 | E008 | `missing_in_b` | [9] | null | None. Salary `not-a-number` is **not** evaluated because missing detection precedes field validation. |
| 9 | E009 | `mismatched` | [11] | [10] | `department`: A `Finance`, B `finance`, `value_mismatch`, `"String values differ after normalization"` (whitespace normalization enabled; case normalization disabled). |
| 10 | E010 | `invalid` | [12] | [11] | `salary`: A null, B `55000.00`, `invalid_value`, `"Required value is empty in Dataset A"`. |
| 11 | E011 | `missing_in_a` | null | [9] | None. |
| 12 | E012 | `missing_in_a` | null | [12] | None. Invalid date on a missing record is not evaluated. |
| 13 | E013 | `missing_in_a` | null | [13] | None. |
| 14 | *(null)* | `invalid` | [10] | null | `employee_id`: A null, B null, `record_error`, `"Business key component is empty in Dataset A"`. |

Row numbers follow each side's own table, so E009 refers to Dataset A row 11 and Dataset B row 10.

### 10.5 Expected statistics

| Metric | Value |
|---|---:|
| rows_a | 12 |
| rows_b | 13 |
| result_count | 14 |
| matched_count | 5 |
| mismatched_count | 2 |
| missing_in_a_count | 3 |
| missing_in_b_count | 1 |
| duplicate_count | 1 |
| invalid_count | 2 |
| unprocessed_count | 0 |
| success_rate | 35.71 |

Check: 5 + 2 + 3 + 1 + 1 + 2 + 0 = 14. `5 / 14 × 100 = 35.714285…` → `ROUND_HALF_UP` to 2 decimals → `35.71`.

Row accounting: A rows = 5 (matched) + 2 (mismatched) + 1 (missing_in_b) + 2 (duplicate) + 2 (invalid) = 12. B rows = 5 + 2 + 3 + 1 (E010 invalid) + 2 (duplicate) = 13.

Exceptions expected: 9 (mismatched 2, missing_in_a 3, missing_in_b 1, duplicate 1, invalid 2). `matched` results produce none.

---

## 11. Rule and edge-case test vectors

These vectors are independent of the example above. They are the seed for Phase 6 unit tests (`tests/unit/engine/`).

| ID | Scenario | Expected |
|---|---|---|
| ENG-01 | Identical single-row datasets, key and one string field | `matched`, one result, 0 details, success 100.00 |
| ENG-02 | Key only in A / key only in B | `missing_in_b` / `missing_in_a`; no details; row numbers only on present side |
| ENG-03 | Paired records, string field differs | `mismatched`, `value_mismatch` detail with raw values |
| ENG-04 | `"  Alice   Smith "` vs `"alice smith"`, whitespace + case normalization on | `matched` |
| ENG-05 | Same values, whitespace normalization off | `mismatched` |
| ENG-06 | Same values, case normalization off | `mismatched` after whitespace normalization |
| ENG-07 | Numbers `100.00` vs `100.01`, tolerance `0.01` | `matched` (inclusive) |
| ENG-08 | Numbers `100.00` vs `100.02`, tolerance `0.01` | `mismatched`, description `B - A = 0.02; tolerance 0.01` |
| ENG-09 | Numbers with tolerance `0`: `10.0` vs `10.00` | `matched` (numeric equality, not string equality) |
| ENG-10 | Number `"50,000"` or `"$500"` against a valid number | `invalid`; `invalid_value` detail; not `mismatched` |
| ENG-11 | Dates `31/01/2026` (format `%d/%m/%Y`) vs `2026-01-31` | `matched` |
| ENG-12 | Dates `2026-01-31` vs `2026-01-31T00:00:00Z` | `matched` |
| ENG-13 | Dates with time zones representing the same instant | `matched` |
| ENG-14 | Date `2026-02-30` | `invalid` |
| ENG-15 | Boolean `"YES"` vs `"1"` / `"no"` vs `"false"` | `matched` / `matched` |
| ENG-16 | Boolean `"maybe"` | `invalid` |
| ENG-17 | Optional field empty on one side | `mismatched`, `value_mismatch`, empty side null, description `Value is empty in Dataset A/B` |
| ENG-18 | Optional field empty on both sides | `matched` |
| ENG-19 | Required field empty on one side; required field empty on both sides | `invalid` with required-empty descriptions |
| ENG-20 | Key `E01` appears twice in A, once in B | `duplicate`, row_numbers_a has two entries, one duplicate detail |
| ENG-21 | Key appears twice in A, zero times in B | `duplicate` (not `missing_in_b`) |
| ENG-22 | Key appears once in each side, one invalid field and one differing field | `invalid`; only invalid field detail(s) present |
| ENG-23 | Blank key on A row and on B row with other columns identical | Two separate `invalid` results (one per side row); never paired |
| ENG-24 | Composite key `(account, date, seq)`, values with spaces normalized | Groups correctly by all components in order |
| ENG-25 | Key `"001"` vs `"1"` | Different keys (`missing_in_b` and `missing_in_a`); numeric parsing not applied to keys |
| ENG-26 | Unmapped column differs | Ignored; data matched |
| ENG-27 | Input rows and config are deep-copied before call and compared afterward | Identical; engine never mutates inputs |
| ENG-28 | Same inputs run twice | Identical results order, hashes, details, stats |
| ENG-29 | Unexpected exception injected in field comparison for one key | That group is `unprocessed` with one detail; other groups processed; job still completes |
| ENG-30 | Missing column referenced by config | `EngineConfigError` before any results |
| ENG-31 | Row accounting invariant | Sum of row_number lengths equals input row counts on both sides |
| ENG-32 | Success rate with 2 matched of 3 results | `66.67` (ROUND_HALF_UP) |
| ENG-33 | Engine on two header-only row lists | Empty results, zero counts, `success_rate = null` (defensive engine behavior; uploads reject zero data rows) |
| ENG-34 | Date format `%d/%m/%Y` and `"2026-13-40"` | `invalid` |
| ENG-35 | Negative numbers `-10.50` vs `-10.50`, and `-10.50` vs `-10.49` with tolerance `0.01` | `matched`, `matched` |

---

## 12. Scope boundaries

- No fuzzy/approximate string matching, phonetic keys, or similarity thresholds.
- No detection of duplicate rows by non-key columns; duplicates are defined only by normalized business key.
- No cross-field rules (for example `salary = rate × hours`).
- No row-level tolerance relative to a percentage; tolerance is an absolute decimal per field.
- No automatic correction, repair, or write-back.
- No sampling: every row within the configured limits is evaluated.

These boundaries are intentional and match the requirements in [01-requirements.md](01-requirements.md).
