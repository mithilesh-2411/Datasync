"""Flattened CSV reconciliation report exporter (RPT-04, RPT-06)."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.reporting.sanitization import sanitize_csv_cell

CSV_HEADERS: tuple[str, ...] = (
    "report_id",
    "organization_name",
    "job_id",
    "job_name",
    "scenario",
    "job_completed_at",
    "generated_at",
    "generated_by",
    "result_id",
    "record_key",
    "classification",
    "difference_count",
    "row_numbers_a",
    "row_numbers_b",
    "exception_id",
    "exception_category",
    "exception_status",
    "exception_assignee",
    "detail_id",
    "field_name",
    "detail_type",
    "dataset_a_value",
    "dataset_b_value",
    "difference_description",
)


def _fmt_rows(nums: list[int] | None) -> str:
    if not nums:
        return ""
    return ",".join(str(n) for n in nums)


def build_csv_report(payload: Any) -> bytes:
    """Generate a complete flattened CSV report (one row per detail, or one row per no-detail result)."""

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_HEADERS)

    common = (
        payload.report_id,
        payload.organization_name,
        payload.job_id,
        payload.job_name,
        payload.scenario,
        payload.execution_date_iso,
        payload.generated_at_iso,
        payload.generated_by_name,
    )

    for res in payload.results:
        exc = res.exception
        base = (
            *common,
            res.result_id,
            res.record_key or "",
            res.classification,
            res.difference_count,
            _fmt_rows(res.row_numbers_a),
            _fmt_rows(res.row_numbers_b),
            exc.exception_id if exc else "",
            exc.category if exc else "",
            exc.status if exc else "",
            exc.assignee_name if exc else "",
        )
        if not res.details:
            writer.writerow([sanitize_csv_cell(v) for v in (*base, "", "", "", "", "", "")])
        else:
            for d in res.details:
                row = (
                    *base,
                    d.detail_id,
                    d.field_name or "",
                    d.detail_type,
                    "" if d.dataset_a_value is None else d.dataset_a_value,
                    "" if d.dataset_b_value is None else d.dataset_b_value,
                    d.difference_description,
                )
                writer.writerow([sanitize_csv_cell(v) for v in row])

    return buf.getvalue().encode("utf-8")
