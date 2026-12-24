"""Authoritative schema expectations derived from docs/phase-01/03-data-model.md.

These constants are intentionally independent of the SQLAlchemy models so the
tests catch accidental drift between the approved data model, the migrated
MySQL schema, and the ORM metadata.
"""

from __future__ import annotations

CTS = "CURRENT_TIMESTAMP(6)"
DT6 = "datetime(6)"

# ---------------------------------------------------------------------------
# Tables and columns: (COLUMN_TYPE, IS_NULLABLE)
# ---------------------------------------------------------------------------


def _n(type_: str) -> tuple[str, str]:
    return (type_, "NO")


def _y(type_: str) -> tuple[str, str]:
    return (type_, "YES")


EXPECTED_COLUMNS: dict[str, dict[str, tuple[str, str]]] = {
    "users": {
        "id": _n("bigint"),
        "email": _n("varchar(255)"),
        "password_hash": _n("varchar(255)"),
        "full_name": _n("varchar(150)"),
        "system_role": _n("varchar(20)"),
        "is_active": _n("tinyint(1)"),
        "token_version": _n("int"),
        "last_login_at": _y(DT6),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "organizations": {
        "id": _n("bigint"),
        "name": _n("varchar(150)"),
        "slug": _n("varchar(120)"),
        "description": _y("varchar(500)"),
        "created_by_id": _n("bigint"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "organization_members": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "user_id": _n("bigint"),
        "role": _n("varchar(20)"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "datasets": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "name": _n("varchar(150)"),
        "description": _y("varchar(500)"),
        "original_filename": _n("varchar(255)"),
        "storage_key": _n("varchar(255)"),
        "file_format": _n("varchar(10)"),
        "mime_type": _n("varchar(100)"),
        "file_size_bytes": _n("bigint"),
        "file_sha256": _n("char(64)"),
        "sheet_name": _y("varchar(100)"),
        "row_count": _n("int"),
        "column_count": _n("int"),
        "exact_duplicate_group_count": _n("int"),
        "exact_duplicate_row_count": _n("int"),
        "validation_summary": _y("json"),
        "uploaded_by_id": _n("bigint"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "dataset_columns": {
        "id": _n("bigint"),
        "dataset_id": _n("bigint"),
        "name": _n("varchar(200)"),
        "position": _n("int"),
        "inferred_type": _n("varchar(20)"),
        "empty_count": _n("int"),
        "distinct_count": _n("int"),
        "type_counts": _n("json"),
        "sample_values": _n("json"),
        "created_at": _n(DT6),
    },
    "column_mappings": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "name": _n("varchar(150)"),
        "description": _y("varchar(500)"),
        "scenario": _n("varchar(30)"),
        "created_by_id": _n("bigint"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "column_mapping_fields": {
        "id": _n("bigint"),
        "mapping_id": _n("bigint"),
        "dataset_a_column": _n("varchar(200)"),
        "dataset_b_column": _n("varchar(200)"),
        "is_key": _n("tinyint(1)"),
        "comparison_type": _n("varchar(20)"),
        "normalize_case": _n("tinyint(1)"),
        "normalize_whitespace": _n("tinyint(1)"),
        "is_required": _n("tinyint(1)"),
        "numeric_tolerance": _y("decimal(21,6)"),
        "date_formats": _y("json"),
        "position": _n("int"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "reconciliation_jobs": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "name": _n("varchar(150)"),
        "scenario": _n("varchar(30)"),
        "dataset_a_id": _n("bigint"),
        "dataset_b_id": _n("bigint"),
        "mapping_id": _y("bigint"),
        "created_by_id": _n("bigint"),
        "status": _n("varchar(20)"),
        "config_snapshot": _n("json"),
        "dataset_a_snapshot": _n("json"),
        "dataset_b_snapshot": _n("json"),
        "attempt_count": _n("tinyint"),
        "retry_count": _n("tinyint"),
        "next_attempt_at": _y(DT6),
        "worker_id": _y("varchar(100)"),
        "heartbeat_at": _y(DT6),
        "started_at": _y(DT6),
        "completed_at": _y(DT6),
        "failed_at": _y(DT6),
        "error_message": _y("varchar(1000)"),
        "rows_a": _y("int"),
        "rows_b": _y("int"),
        "result_count": _y("int"),
        "matched_count": _n("int"),
        "mismatched_count": _n("int"),
        "missing_in_a_count": _n("int"),
        "missing_in_b_count": _n("int"),
        "duplicate_count": _n("int"),
        "invalid_count": _n("int"),
        "unprocessed_count": _n("int"),
        "success_rate": _y("decimal(5,2)"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "reconciliation_attempts": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "job_id": _n("bigint"),
        "attempt_number": _n("tinyint"),
        "worker_id": _n("varchar(100)"),
        "status": _n("varchar(20)"),
        "started_at": _n(DT6),
        "heartbeat_at": _n(DT6),
        "finished_at": _y(DT6),
        "failure_reason_code": _y("varchar(60)"),
        "failure_message": _y("varchar(1000)"),
        "retry_delay_seconds": _y("int"),
        "next_attempt_at": _y(DT6),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "reconciliation_results": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "job_id": _n("bigint"),
        "record_key": _y("text"),
        "record_key_hash": _y("char(64)"),
        "classification": _n("varchar(20)"),
        "difference_count": _n("int"),
        "row_numbers_a": _y("json"),
        "row_numbers_b": _y("json"),
        "created_at": _n(DT6),
    },
    "reconciliation_details": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "result_id": _n("bigint"),
        "field_name": _y("varchar(200)"),
        "detail_type": _n("varchar(30)"),
        "dataset_a_value": _y("mediumtext"),
        "dataset_b_value": _y("mediumtext"),
        "difference_description": _n("varchar(1000)"),
        "created_at": _n(DT6),
    },
    "exceptions": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "job_id": _n("bigint"),
        "result_id": _n("bigint"),
        "category": _n("varchar(30)"),
        "status": _n("varchar(20)"),
        "title": _n("varchar(255)"),
        "assignee_id": _y("bigint"),
        "resolved_at": _y(DT6),
        "closed_at": _y(DT6),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "exception_comments": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "exception_id": _n("bigint"),
        "author_id": _n("bigint"),
        "body": _n("text"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "exception_history": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "exception_id": _n("bigint"),
        "actor_id": _y("bigint"),
        "action": _n("varchar(30)"),
        "from_value": _y("varchar(255)"),
        "to_value": _y("varchar(255)"),
        "note": _y("text"),
        "created_at": _n(DT6),
    },
    "reports": {
        "id": _n("bigint"),
        "organization_id": _n("bigint"),
        "job_id": _n("bigint"),
        "format": _n("varchar(10)"),
        "status": _n("varchar(20)"),
        "storage_key": _y("varchar(255)"),
        "download_filename": _n("varchar(255)"),
        "file_size_bytes": _y("bigint"),
        "file_sha256": _y("char(64)"),
        "row_limit_applied": _y("int"),
        "error_message": _y("varchar(1000)"),
        "generated_by_id": _n("bigint"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
    "audit_logs": {
        "id": _n("bigint"),
        "organization_id": _y("bigint"),
        "actor_user_id": _y("bigint"),
        "action": _n("varchar(80)"),
        "entity_type": _y("varchar(50)"),
        "entity_id": _y("varchar(64)"),
        "summary": _n("varchar(255)"),
        "metadata": _y("json"),
        "ip_address": _y("varchar(45)"),
        "user_agent": _y("varchar(255)"),
        "request_id": _y("varchar(36)"),
        "created_at": _n(DT6),
    },
    "notification_logs": {
        "id": _n("bigint"),
        "organization_id": _y("bigint"),
        "user_id": _y("bigint"),
        "channel": _n("varchar(20)"),
        "event_type": _n("varchar(50)"),
        "recipient_email": _n("varchar(255)"),
        "subject": _n("varchar(255)"),
        "template": _n("varchar(80)"),
        "payload": _y("json"),
        "status": _n("varchar(20)"),
        "provider_message_id": _y("varchar(255)"),
        "error_message": _y("varchar(1000)"),
        "sent_at": _y(DT6),
        "created_at": _n(DT6),
    },
    "revoked_tokens": {
        "jti": _n("char(36)"),
        "user_id": _n("bigint"),
        "expires_at": _n(DT6),
        "revoked_at": _n(DT6),
    },
    "rate_limit_counters": {
        "id": _n("bigint"),
        "key_hash": _n("char(64)"),
        "bucket": _n("varchar(40)"),
        "window_start": _n(DT6),
        "attempt_count": _n("int"),
        "created_at": _n(DT6),
        "updated_at": _n(DT6),
    },
}

# Columns stored as exact-match ASCII rather than general utf8mb4 text.
ASCII_COLUMNS: dict[str, set[str]] = {
    "datasets": {"file_sha256"},
    "reconciliation_results": {"record_key_hash"},
    "reports": {"file_sha256"},
    "revoked_tokens": {"jti"},
    "rate_limit_counters": {"key_hash"},
}

# Non-null defaults reported by information_schema.COLUMNS.COLUMN_DEFAULT.
EXPECTED_DEFAULTS: dict[str, dict[str, str]] = {
    "users": {
        "system_role": "user",
        "is_active": "1",
        "token_version": "0",
        "created_at": CTS,
        "updated_at": CTS,
    },
    "organizations": {"created_at": CTS, "updated_at": CTS},
    "organization_members": {"created_at": CTS, "updated_at": CTS},
    "datasets": {
        "exact_duplicate_group_count": "0",
        "exact_duplicate_row_count": "0",
        "created_at": CTS,
        "updated_at": CTS,
    },
    "dataset_columns": {"created_at": CTS},
    "column_mappings": {"scenario": "custom", "created_at": CTS, "updated_at": CTS},
    "column_mapping_fields": {
        "is_key": "0",
        "normalize_case": "0",
        "normalize_whitespace": "1",
        "is_required": "0",
        "created_at": CTS,
        "updated_at": CTS,
    },
    "reconciliation_jobs": {
        "status": "queued",
        "attempt_count": "0",
        "retry_count": "0",
        "matched_count": "0",
        "mismatched_count": "0",
        "missing_in_a_count": "0",
        "missing_in_b_count": "0",
        "duplicate_count": "0",
        "invalid_count": "0",
        "unprocessed_count": "0",
        "created_at": CTS,
        "updated_at": CTS,
    },
    "reconciliation_attempts": {"status": "running", "created_at": CTS, "updated_at": CTS},
    "reconciliation_results": {"difference_count": "0", "created_at": CTS},
    "reconciliation_details": {"created_at": CTS},
    "exceptions": {"status": "open", "created_at": CTS, "updated_at": CTS},
    "exception_comments": {"created_at": CTS, "updated_at": CTS},
    "exception_history": {"created_at": CTS},
    "reports": {"status": "ready", "created_at": CTS, "updated_at": CTS},
    "audit_logs": {"created_at": CTS},
    "notification_logs": {"channel": "email", "status": "queued", "created_at": CTS},
    "revoked_tokens": {"revoked_at": CTS},
    "rate_limit_counters": {
        "attempt_count": "0",
        "created_at": CTS,
        "updated_at": CTS,
    },
}

# ---------------------------------------------------------------------------
# CHECK constraints
# ---------------------------------------------------------------------------

EXPECTED_CHECKS: dict[str, set[str]] = {
    "users": {"ck_users_system_role", "ck_users_token_version"},
    "organizations": set(),
    "organization_members": {"ck_org_members_role"},
    "datasets": {
        "ck_datasets_file_format",
        "ck_datasets_file_size",
        "ck_datasets_row_count",
        "ck_datasets_column_count",
        "ck_datasets_duplicate_counts",
    },
    "dataset_columns": {
        "ck_dataset_columns_position",
        "ck_dataset_columns_inferred_type",
        "ck_dataset_columns_empty_count",
        "ck_dataset_columns_distinct_count",
    },
    "column_mappings": {"ck_column_mappings_scenario"},
    "column_mapping_fields": {
        "ck_mapping_fields_position",
        "ck_mapping_fields_type",
        "ck_mapping_fields_tolerance",
        "ck_mapping_fields_dates",
        "ck_mapping_fields_key_string",
    },
    "reconciliation_jobs": {
        "ck_reconciliation_jobs_scenario",
        "ck_reconciliation_jobs_status",
        "ck_jobs_distinct_datasets",
        "ck_reconciliation_jobs_attempt_count",
        "ck_reconciliation_jobs_retry_count",
        "ck_jobs_retry_accounting",
        "ck_jobs_next_attempt",
        "ck_jobs_counts",
        "ck_jobs_success_rate",
    },
    "reconciliation_attempts": {
        "ck_attempts_number",
        "ck_attempts_status",
        "ck_attempts_heartbeat",
        "ck_attempts_running_consistency",
        "ck_attempts_completed_consistency",
        "ck_attempts_transient_consistency",
        "ck_attempts_permanent_consistency",
        "ck_attempts_failure_text",
    },
    "reconciliation_results": {
        "ck_results_classification",
        "ck_results_difference_count",
    },
    "reconciliation_details": {"ck_details_type"},
    "exceptions": {"ck_exceptions_category", "ck_exceptions_status"},
    "exception_comments": set(),
    "exception_history": {"ck_exception_history_action"},
    "reports": {
        "ck_reports_format",
        "ck_reports_status",
        "ck_reports_file_size",
        "ck_reports_row_limit",
        "ck_reports_ready_consistency",
    },
    "audit_logs": set(),
    "notification_logs": {"ck_notifications_channel", "ck_notifications_status"},
    "revoked_tokens": set(),
    "rate_limit_counters": {"ck_rate_limits_attempt_count"},
}

# ---------------------------------------------------------------------------
# Foreign keys: (table, column) -> (name, ref_table, ref_column, ondelete)
# ---------------------------------------------------------------------------

EXPECTED_FKS: dict[tuple[str, str], tuple[str, str, str, str]] = {
    ("organizations", "created_by_id"): (
        "fk_organizations_created_by_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("organization_members", "organization_id"): (
        "fk_organization_members_organization_id",
        "organizations",
        "id",
        "CASCADE",
    ),
    ("organization_members", "user_id"): (
        "fk_organization_members_user_id",
        "users",
        "id",
        "CASCADE",
    ),
    ("datasets", "organization_id"): (
        "fk_datasets_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("datasets", "uploaded_by_id"): (
        "fk_datasets_uploaded_by_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("dataset_columns", "dataset_id"): (
        "fk_dataset_columns_dataset_id",
        "datasets",
        "id",
        "CASCADE",
    ),
    ("column_mappings", "organization_id"): (
        "fk_column_mappings_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("column_mappings", "created_by_id"): (
        "fk_column_mappings_created_by_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("column_mapping_fields", "mapping_id"): (
        "fk_column_mapping_fields_mapping_id",
        "column_mappings",
        "id",
        "CASCADE",
    ),
    ("reconciliation_jobs", "organization_id"): (
        "fk_reconciliation_jobs_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_jobs", "dataset_a_id"): (
        "fk_reconciliation_jobs_dataset_a_id",
        "datasets",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_jobs", "dataset_b_id"): (
        "fk_reconciliation_jobs_dataset_b_id",
        "datasets",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_jobs", "mapping_id"): (
        "fk_reconciliation_jobs_mapping_id",
        "column_mappings",
        "id",
        "SET NULL",
    ),
    ("reconciliation_jobs", "created_by_id"): (
        "fk_reconciliation_jobs_created_by_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_attempts", "organization_id"): (
        "fk_reconciliation_attempts_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_attempts", "job_id"): (
        "fk_reconciliation_attempts_job_id",
        "reconciliation_jobs",
        "id",
        "CASCADE",
    ),
    ("reconciliation_results", "organization_id"): (
        "fk_reconciliation_results_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_results", "job_id"): (
        "fk_reconciliation_results_job_id",
        "reconciliation_jobs",
        "id",
        "CASCADE",
    ),
    ("reconciliation_details", "organization_id"): (
        "fk_reconciliation_details_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("reconciliation_details", "result_id"): (
        "fk_reconciliation_details_result_id",
        "reconciliation_results",
        "id",
        "CASCADE",
    ),
    ("exceptions", "organization_id"): (
        "fk_exceptions_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("exceptions", "job_id"): (
        "fk_exceptions_job_id",
        "reconciliation_jobs",
        "id",
        "RESTRICT",
    ),
    ("exceptions", "result_id"): (
        "fk_exceptions_result_id",
        "reconciliation_results",
        "id",
        "CASCADE",
    ),
    ("exceptions", "assignee_id"): (
        "fk_exceptions_assignee_id",
        "users",
        "id",
        "SET NULL",
    ),
    ("exception_comments", "organization_id"): (
        "fk_exception_comments_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("exception_comments", "exception_id"): (
        "fk_exception_comments_exception_id",
        "exceptions",
        "id",
        "CASCADE",
    ),
    ("exception_comments", "author_id"): (
        "fk_exception_comments_author_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("exception_history", "organization_id"): (
        "fk_exception_history_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("exception_history", "exception_id"): (
        "fk_exception_history_exception_id",
        "exceptions",
        "id",
        "CASCADE",
    ),
    ("exception_history", "actor_id"): (
        "fk_exception_history_actor_id",
        "users",
        "id",
        "SET NULL",
    ),
    ("reports", "organization_id"): (
        "fk_reports_organization_id",
        "organizations",
        "id",
        "RESTRICT",
    ),
    ("reports", "job_id"): (
        "fk_reports_job_id",
        "reconciliation_jobs",
        "id",
        "RESTRICT",
    ),
    ("reports", "generated_by_id"): (
        "fk_reports_generated_by_id",
        "users",
        "id",
        "RESTRICT",
    ),
    ("audit_logs", "organization_id"): (
        "fk_audit_logs_organization_id",
        "organizations",
        "id",
        "SET NULL",
    ),
    ("audit_logs", "actor_user_id"): (
        "fk_audit_logs_actor_user_id",
        "users",
        "id",
        "SET NULL",
    ),
    ("notification_logs", "organization_id"): (
        "fk_notification_logs_organization_id",
        "organizations",
        "id",
        "SET NULL",
    ),
    ("notification_logs", "user_id"): (
        "fk_notification_logs_user_id",
        "users",
        "id",
        "SET NULL",
    ),
    ("revoked_tokens", "user_id"): (
        "fk_revoked_tokens_user_id",
        "users",
        "id",
        "CASCADE",
    ),
}

# ---------------------------------------------------------------------------
# Unique constraints and indexes
# ---------------------------------------------------------------------------

EXPECTED_UNIQUE_INDEXES: dict[str, dict[str, list[str]]] = {
    "users": {"uq_users_email": ["email"]},
    "organizations": {"uq_organizations_slug": ["slug"]},
    "organization_members": {
        "uq_org_members_org_user": ["organization_id", "user_id"]
    },
    "datasets": {"uq_datasets_storage_key": ["storage_key"]},
    "dataset_columns": {
        "uq_dataset_columns_dataset_name": ["dataset_id", "name"],
        "uq_dataset_columns_dataset_position": ["dataset_id", "position"],
    },
    "column_mappings": {
        "uq_column_mappings_org_name": ["organization_id", "name"]
    },
    "column_mapping_fields": {
        "uq_mapping_fields_a": ["mapping_id", "dataset_a_column"],
        "uq_mapping_fields_b": ["mapping_id", "dataset_b_column"],
        "uq_mapping_fields_position": ["mapping_id", "position"],
    },
    "reconciliation_jobs": {},
    "reconciliation_attempts": {
        "uq_attempts_job_number": ["job_id", "attempt_number"]
    },
    "reconciliation_results": {
        "uq_results_job_key_hash": ["job_id", "record_key_hash"]
    },
    "reconciliation_details": {},
    "exceptions": {"uq_exceptions_result": ["result_id"]},
    "exception_comments": {},
    "exception_history": {},
    "reports": {"uq_reports_storage_key": ["storage_key"]},
    "audit_logs": {},
    "notification_logs": {},
    "revoked_tokens": {},
    "rate_limit_counters": {
        "uq_rate_limits_key": ["key_hash", "bucket", "window_start"]
    },
}

EXPECTED_INDEXES: dict[str, dict[str, list[str]]] = {
    "users": {"ix_users_system_role_active": ["system_role", "is_active"]},
    "organizations": {"ix_organizations_created_by": ["created_by_id"]},
    "organization_members": {
        "ix_org_members_user": ["user_id"],
        "ix_org_members_org_role": ["organization_id", "role"],
    },
    "datasets": {
        "ix_datasets_org_created": ["organization_id", "created_at"],
        "ix_datasets_org_sha": ["organization_id", "file_sha256"],
        "ix_datasets_uploaded_by": ["uploaded_by_id"],
    },
    "dataset_columns": {},
    "column_mappings": {
        "ix_column_mappings_org_updated": ["organization_id", "updated_at"],
        "ix_column_mappings_created_by": ["created_by_id"],
    },
    "column_mapping_fields": {},
    "reconciliation_jobs": {
        "ix_jobs_org_created": ["organization_id", "created_at", "id"],
        "ix_jobs_org_status": ["organization_id", "status"],
        "ix_jobs_org_scenario_completed": ["organization_id", "scenario", "completed_at"],
        "ix_jobs_queue": ["status", "next_attempt_at", "id"],
        "ix_jobs_stale": ["status", "heartbeat_at"],
        "ix_jobs_dataset_a": ["dataset_a_id"],
        "ix_jobs_dataset_b": ["dataset_b_id"],
        "ix_jobs_mapping": ["mapping_id"],
        "ix_jobs_created_by": ["created_by_id"],
    },
    "reconciliation_attempts": {
        "ix_attempts_org_started": ["organization_id", "started_at", "id"]
    },
    "reconciliation_results": {
        "ix_results_job_class": ["job_id", "classification", "id"],
        "ix_results_org_class": ["organization_id", "classification"],
    },
    "reconciliation_details": {
        "ix_details_result": ["result_id", "id"],
        "ix_details_org_type": ["organization_id", "detail_type"],
    },
    "exceptions": {
        "ix_exceptions_org_status": ["organization_id", "status", "updated_at"],
        "ix_exceptions_org_assignee": ["organization_id", "assignee_id", "status"],
        "ix_exceptions_org_category": ["organization_id", "category"],
        "ix_exceptions_org_created": ["organization_id", "created_at"],
        "ix_exceptions_job": ["job_id"],
    },
    "exception_comments": {
        "ix_exception_comments_exception": ["exception_id", "created_at", "id"]
    },
    "exception_history": {
        "ix_exception_history_exception": ["exception_id", "created_at", "id"],
        "ix_exception_history_org": ["organization_id", "created_at"],
    },
    "reports": {
        "ix_reports_org_created": ["organization_id", "created_at", "id"],
        "ix_reports_job": ["job_id", "created_at"],
        "ix_reports_generator": ["generated_by_id"],
    },
    "audit_logs": {
        "ix_audit_org_created": ["organization_id", "created_at", "id"],
        "ix_audit_actor_created": ["actor_user_id", "created_at", "id"],
        "ix_audit_action_created": ["action", "created_at"],
        "ix_audit_entity": ["entity_type", "entity_id"],
    },
    "notification_logs": {
        "ix_notifications_org_created": ["organization_id", "created_at"],
        "ix_notifications_status_created": ["status", "created_at"],
        "ix_notifications_user": ["user_id"],
    },
    "revoked_tokens": {
        "ix_revoked_tokens_expires": ["expires_at"],
        "ix_revoked_tokens_user": ["user_id"],
    },
    "rate_limit_counters": {"ix_rate_limits_window": ["window_start"]},
}
