# Decisions and amendments

This file records approved changes to the Phase 1 contract. Phase 1 documents remain the baseline; entries here name the affected requirement IDs, documents, and schema so implementation and tests stay aligned.

---

## AMD-001 — D6 amended: classified failures, bounded exponential-backoff retries, and attempt history

- **Date:** 2026-12-24
- **Source:** User approval of Phase 1 with amendments before Phase 2.
- **Supersedes:** Default D6 as originally written in `docs/phase-01/README.md`.

### Approved rule

1. D1–D5 and D7–D10 remain as documented.
2. D6 now distinguishes **permanent failures** from **transient failures**:
   - **Permanent failures** are non-retryable and make the job `failed` immediately.
   - **Transient failures** are eligible for automatic retry. A stale worker lease is treated as a transient failure.
3. Eligible transient failures receive **at most 3 automatic retry attempts** after the initial attempt (maximum 4 processing attempts total). Retries use deterministic exponential backoff:
   - delay for retry `n` (1, 2, 3) = `WORKER_RETRY_BACKOFF_BASE_SECONDS × 2^(n−1)`.
   - default base is 60 seconds: 60 s, 120 s, 240 s.
   - `WORKER_MAX_RETRIES` defaults to 3 and may only lower the ceiling (0–3).
   - The job stays `queued` while waiting; `next_attempt_at` is the earliest claim time.
   - A transient failure with no retries remaining is terminal.
4. Processing is **idempotent**: retries recompute from immutable dataset files and the job's snapshots; finalization remains one guarded transaction, with the guard checking `status='running'`, `worker_id`, and `attempt_count`.
5. **Retry history and failure reasons** are retained for audit:
   - a new tenant-owned table, `reconciliation_attempts`, records every attempt, outcome, safe failure message, reason code, retry delay, and next attempt time;
   - job rows carry `retry_count` and `next_attempt_at`;
   - audit logs record `reconciliation.retry_scheduled` for each scheduled retry and `reconciliation.failed` for terminal failures.
6. Unknown/unclassified worker exceptions are treated as **permanent** unless the worker's explicit transient classifier recognizes the condition.

### Affected requirements

- `REC-03` — job fields extended with `retry_count` and `next_attempt_at`; attempt rows recorded.
- `REC-07` — rewritten for failure classification, bounded retries, and backoff.
- `REC-16` — new requirement capturing the full retry and history rule.
- `NFR-REL-03` — retry processing and finalization are idempotent and guarded by ownership plus attempt number.
- `NFR-OBS-02` — retry history and failure reasons retained.

### Affected documents

- `docs/phase-01/README.md` — D6 and summary counts updated.
- `docs/phase-01/01-requirements.md` — REC-03, REC-07, REC-16, NFR-REL-03, NFR-OBS-02.
- `docs/phase-01/02-system-architecture.md` — worker recovery/claim/processing/failure flow, env vars, model list.
- `docs/phase-01/03-data-model.md` — 19-table schema (adds `reconciliation_attempts`), job retry columns/checks/indexes, relationships, tests.
- `docs/phase-01/04-reconciliation-spec.md` — permanent versus transient job-level errors.
- `docs/phase-01/05-api-blueprint.md` — JobSummary retry fields and audit actions.
- `docs/phase-01/06-delivery-and-test-plan.md` — Phase 2/8 scope, retry tests, traceability, validation counts.

### Schema impact implemented in Phase 2

- `reconciliation_jobs`: add `retry_count TINYINT NOT NULL DEFAULT 0`, `next_attempt_at DATETIME(6) NULL`, plus checks for retry ceiling, accounting, and queue eligibility.
- New table `reconciliation_attempts`: attempt number, worker ID, status (`running`, `completed`, `failed_transient`, `failed_permanent`), start/heartbeat/finish timestamps, failure reason code/message, retry delay and next attempt time, tenant and job references.
- Queue index changes to `ix_jobs_queue (status, next_attempt_at, id)`.
- Table count changes from 18 to **19** (14 required + 5 supporting).
