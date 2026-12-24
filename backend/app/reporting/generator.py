"""Report data contracts and format dispatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.enums import ReportFormat
from app.reporting.csv_export import build_csv_report
from app.reporting.excel import build_xlsx_report
from app.reporting.pdf import build_pdf_report


@dataclass(frozen=True, slots=True)
class ReportDetailLine:
    detail_id: int
    field_name: str | None
    detail_type: str
    dataset_a_value: str | None
    dataset_b_value: str | None
    difference_description: str


@dataclass(frozen=True, slots=True)
class ReportExceptionInfo:
    exception_id: int
    category: str
    status: str
    title: str
    assignee_name: str | None
    resolved_at_iso: str | None
    closed_at_iso: str | None
    comments_count: int = 0


@dataclass(frozen=True, slots=True)
class ReportResultLine:
    result_id: int
    record_key: str | None
    classification: str
    difference_count: int
    row_numbers_a: list[int] | None
    row_numbers_b: list[int] | None
    details: list[ReportDetailLine] = field(default_factory=list)
    exception: ReportExceptionInfo | None = None


@dataclass(frozen=True, slots=True)
class ReportPayload:
    report_id: int
    organization_id: int
    organization_name: str
    job_id: int
    job_name: str
    scenario: str
    execution_date_iso: str
    generated_at_iso: str
    generated_by_name: str
    rows_a: int
    rows_b: int
    result_count: int
    counts: dict[str, int]
    success_rate: float | None
    dataset_a_snapshot: dict[str, Any]
    dataset_b_snapshot: dict[str, Any]
    config_snapshot: dict[str, Any]
    results: list[ReportResultLine]


@dataclass(frozen=True, slots=True)
class GeneratedReportArtifact:
    content: bytes
    content_type: str
    extension: str
    row_limit_applied: int | None


CONTENT_TYPES: dict[ReportFormat, str] = {
    ReportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ReportFormat.CSV: "text/csv; charset=utf-8",
    ReportFormat.PDF: "application/pdf",
}


def generate_report_bytes(
    payload: ReportPayload,
    fmt: ReportFormat,
    *,
    pdf_max_detail_rows: int = 500,
) -> GeneratedReportArtifact:
    """Dispatch report rendering purely from stored database evidence."""

    if fmt == ReportFormat.CSV:
        return GeneratedReportArtifact(
            content=build_csv_report(payload),
            content_type=CONTENT_TYPES[fmt],
            extension="csv",
            row_limit_applied=None,
        )
    if fmt == ReportFormat.XLSX:
        return GeneratedReportArtifact(
            content=build_xlsx_report(payload),
            content_type=CONTENT_TYPES[fmt],
            extension="xlsx",
            row_limit_applied=None,
        )
    if fmt == ReportFormat.PDF:
        pdf_bytes, cap = build_pdf_report(payload, max_detail_rows=pdf_max_detail_rows)
        return GeneratedReportArtifact(
            content=pdf_bytes,
            content_type=CONTENT_TYPES[fmt],
            extension="pdf",
            row_limit_applied=cap,
        )
    raise ValueError(f"Unsupported report format: {fmt}")
