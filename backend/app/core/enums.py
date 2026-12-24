"""Shared domain enumerations aligned with docs/phase-01/03-data-model.md §3."""

from __future__ import annotations

from enum import StrEnum


class SystemRole(StrEnum):
    SUPER_ADMIN = "super_admin"
    USER = "user"


class MemberRole(StrEnum):
    ADMINISTRATOR = "administrator"
    ANALYST = "analyst"
    VIEWER = "viewer"


class FileFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"


class InferredType(StrEnum):
    INTEGER = "integer"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    DATE = "date"
    STRING = "string"
    EMPTY = "empty"


class Scenario(StrEnum):
    EMPLOYEE = "employee"
    FINANCIAL = "financial"
    INVENTORY = "inventory"
    CUSTOMER = "customer"
    CUSTOM = "custom"


class ComparisonType(StrEnum):
    STRING = "string"
    NUMBER = "number"
    DATE = "date"
    BOOLEAN = "boolean"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AttemptStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED_TRANSIENT = "failed_transient"
    FAILED_PERMANENT = "failed_permanent"


class Classification(StrEnum):
    MATCHED = "matched"
    MISMATCHED = "mismatched"
    MISSING_IN_A = "missing_in_a"
    MISSING_IN_B = "missing_in_b"
    DUPLICATE = "duplicate"
    INVALID = "invalid"
    UNPROCESSED = "unprocessed"


class DetailType(StrEnum):
    VALUE_MISMATCH = "value_mismatch"
    INVALID_VALUE = "invalid_value"
    DUPLICATE_KEY = "duplicate_key"
    RECORD_ERROR = "record_error"
    UNPROCESSED = "unprocessed"


class ExceptionCategory(StrEnum):
    FIELD_MISMATCH = "field_mismatch"
    MISSING_IN_A = "missing_in_a"
    MISSING_IN_B = "missing_in_b"
    DUPLICATE_KEY = "duplicate_key"
    INVALID_DATA = "invalid_data"
    UNPROCESSED = "unprocessed"


class ExceptionStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REOPENED = "reopened"
    CLOSED = "closed"


class ExceptionHistoryAction(StrEnum):
    CREATED = "created"
    ASSIGNED = "assigned"
    UNASSIGNED = "unassigned"
    STATUS_CHANGED = "status_changed"
    COMMENTED = "commented"


class ReportFormat(StrEnum):
    XLSX = "xlsx"
    CSV = "csv"
    PDF = "pdf"


class ReportStatus(StrEnum):
    READY = "ready"
    FAILED = "failed"


class NotificationChannel(StrEnum):
    EMAIL = "email"


class NotificationStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"
