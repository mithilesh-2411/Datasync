"""Streaming/chunked CSV and XLSX readers, canonical text conversion, and validation."""

from __future__ import annotations

import csv
import math
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

SUPPORTED_EXTENSIONS = {".csv": "csv", ".xlsx": "xlsx"}
CSV_MIME = "text/csv"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_ZIP_MAGIC = b"PK\x03\x04"
_MACRO_ENTRY_MARKERS = ("vbaproject.bin", "vbadata.xml")
_CSV_CHUNK_ROWS = 2000


class DatasetValidationError(Exception):
    """Structured dataset validation failure carrying a safe message."""

    def __init__(self, reason_code: str, message: str, *, field: str = "file") -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message
        self.field = field


@dataclass(frozen=True, slots=True)
class TabularLimits:
    max_rows: int = 100_000
    max_columns: int = 100
    max_cell_length: int = 32_767
    xlsx_max_uncompressed_bytes: int = 200 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ParsedHeader:
    file_format: str
    mime_type: str
    columns: list[str]
    sheet_name: str | None = None
    notes: list[str] = field(default_factory=list)


def detect_extension_format(filename: str) -> str:
    """Return ``'csv'`` or ``'xlsx'`` from filename extension, or raise validation error."""

    ext = Path(filename or "").suffix.lower()
    fmt = SUPPORTED_EXTENSIONS.get(ext)
    if fmt is None:
        raise DatasetValidationError(
            "unsupported_extension",
            "Only .csv and .xlsx files are accepted.",
        )
    return fmt


def validate_file_magic(path: Path, file_format: str) -> None:
    """Verify file signature bytes agree with declared extension."""

    with path.open("rb") as fh:
        head = fh.read(16)
    if not head:
        raise DatasetValidationError("empty_file", "The uploaded file is empty.")

    if file_format == "xlsx":
        if not head.startswith(_ZIP_MAGIC):
            raise DatasetValidationError(
                "invalid_xlsx_signature",
                "File does not appear to be a valid XLSX workbook.",
            )
    else:
        # Reject binary/ZIP masquerading as CSV.
        if head.startswith(_ZIP_MAGIC) or b"\x00" in head:
            raise DatasetValidationError(
                "invalid_csv_content",
                "File content does not match a plain UTF-8 CSV file.",
            )


def _validate_xlsx_archive(path: Path, max_uncompressed_bytes: int) -> None:
    """Guard against corrupted zips, macro-enabled workbooks, and zip bombs."""

    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            lowered_names = [n.lower() for n in names]
            if not any(n == "xl/workbook.xml" for n in lowered_names):
                raise DatasetValidationError(
                    "invalid_xlsx_structure",
                    "Uploaded file is not a valid XLSX workbook.",
                )
            for name in lowered_names:
                if any(marker in name for marker in _MACRO_ENTRY_MARKERS):
                    raise DatasetValidationError(
                        "macro_workbook_rejected",
                        "Macro-enabled Excel workbooks are not permitted.",
                    )
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > max_uncompressed_bytes:
                limit_mb = max_uncompressed_bytes // (1024 * 1024)
                raise DatasetValidationError(
                    "xlsx_uncompressed_limit",
                    f"XLSX uncompressed size exceeds the {limit_mb} MB safety limit.",
                )
    except DatasetValidationError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise DatasetValidationError(
            "invalid_xlsx_archive",
            "Uploaded XLSX file could not be opened as a valid workbook.",
        ) from exc


def _normalize_and_validate_headers(raw_headers: list[Any], max_columns: int) -> list[str]:
    if not raw_headers:
        raise DatasetValidationError("missing_header", "File must contain a header row.")

    # Trim trailing completely empty Excel columns only if there are non-empty ones before them.
    headers: list[str] = []
    for raw in raw_headers:
        if raw is None:
            headers.append("")
        else:
            headers.append(str(raw).strip())

    if len(headers) > max_columns:
        raise DatasetValidationError(
            "column_limit_exceeded",
            f"Dataset has {len(headers)} columns, exceeding the maximum of {max_columns}.",
        )

    for idx, col in enumerate(headers, start=1):
        if not col:
            raise DatasetValidationError(
                "blank_header",
                f"Header column {idx} is blank. Every column must have a non-empty name.",
            )
        if len(col) > 200:
            raise DatasetValidationError(
                "header_too_long",
                f"Header column {idx} exceeds 200 characters.",
            )

    seen: dict[str, int] = {}
    for col in headers:
        key = col.lower()
        if key in seen:
            raise DatasetValidationError(
                "duplicate_header",
                f"Duplicate column header '{col}' found (headers must be unique).",
            )
        seen[key] = 1
    return headers


def canonical_cell_text(value: Any) -> str | None:
    """Convert raw CSV/XLSX cell values to canonical text (None = empty)."""

    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        if dt.microsecond == 0:
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f").rstrip("0") + "Z"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        if value.is_integer():
            return str(int(value))
        return format(Decimal(str(value)).normalize(), "f")
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            return None
        return format(value, "f")

    text = str(value)
    return text if text != "" else None


def _check_csv_utf8_and_headers(path: Path, limits: TabularLimits) -> ParsedHeader:
    """Verify strict UTF-8 decoding (optional BOM) and structural header integrity."""

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, delimiter=",")
            try:
                raw_header = next(reader)
            except StopIteration as exc:
                raise DatasetValidationError("empty_file", "CSV file contains no header row.") from exc
    except UnicodeDecodeError as exc:
        raise DatasetValidationError(
            "invalid_utf8",
            "CSV file contains invalid UTF-8 data.",
        ) from exc
    except csv.Error as exc:
        raise DatasetValidationError(
            "malformed_csv",
            f"CSV file could not be parsed: {exc}",
        ) from exc

    headers = _normalize_and_validate_headers(raw_header, limits.max_columns)
    return ParsedHeader(
        file_format="csv",
        mime_type=CSV_MIME,
        columns=headers,
        sheet_name=None,
        notes=[],
    )


def _iter_csv_rows(path: Path, columns: list[str], limits: TabularLimits) -> Iterator[list[str | None]]:
    """Stream CSV data rows using Pandas chunked raw-text reader (dtype=str, keep_default_na=False)."""

    expected_width = len(columns)
    # First verify column width consistency across rows using stdlib csv reader
    # so malformed ragged rows are never silently padded or truncated by Pandas.
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, delimiter=",")
            next(reader, None)  # skip header
            for row_num, raw_row in enumerate(reader, start=1):
                if len(raw_row) != expected_width:
                    raise DatasetValidationError(
                        "malformed_csv_row",
                        f"Row {row_num} has {len(raw_row)} columns; expected {expected_width}.",
                    )
                if row_num > limits.max_rows:
                    raise DatasetValidationError(
                        "row_limit_exceeded",
                        f"Dataset exceeds the maximum allowed limit of {limits.max_rows} rows.",
                    )
    except UnicodeDecodeError as exc:
        raise DatasetValidationError("invalid_utf8", "CSV file contains invalid UTF-8 data.") from exc
    except csv.Error as exc:
        raise DatasetValidationError("malformed_csv", f"CSV file could not be parsed: {exc}") from exc

    # Stream raw strings with Pandas (no NA coercion, no numeric casting, leading zeros preserved).
    try:
        for chunk in pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
            chunksize=_CSV_CHUNK_ROWS,
            header=0,
            names=columns,
            skip_blank_lines=False,
        ):
            for record in chunk.itertuples(index=False, name=None):
                out: list[str | None] = []
                for val in record:
                    text = str(val)
                    if len(text) > limits.max_cell_length:
                        raise DatasetValidationError(
                            "cell_limit_exceeded",
                            f"A cell value exceeds the maximum length of {limits.max_cell_length} characters.",
                        )
                    out.append(text if text != "" else None)
                yield out
    except pd.errors.EmptyDataError as exc:
        raise DatasetValidationError("empty_file", "CSV file contains no data.") from exc
    except pd.errors.ParserError as exc:
        raise DatasetValidationError("malformed_csv", "CSV file contains malformed syntax.") from exc


def _inspect_xlsx_header(path: Path, limits: TabularLimits) -> ParsedHeader:
    _validate_xlsx_archive(path, limits.xlsx_max_uncompressed_bytes)
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise DatasetValidationError(
            "invalid_xlsx",
            "Uploaded XLSX file could not be read.",
        ) from exc

    try:
        if not wb.sheetnames:
            raise DatasetValidationError("no_worksheets", "XLSX workbook contains no worksheets.")
        sheet_name = wb.sheetnames[0]
        ws = wb[sheet_name]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_header = list(next(rows_iter))
        except StopIteration as exc:
            raise DatasetValidationError("empty_file", "First worksheet contains no header row.") from exc
        # Trim trailing None header cells if they came from stray formatting.
        while raw_header and raw_header[-1] is None:
            raw_header.pop()
        headers = _normalize_and_validate_headers(raw_header, limits.max_columns)
        return ParsedHeader(
            file_format="xlsx",
            mime_type=XLSX_MIME,
            columns=headers,
            sheet_name=sheet_name[:100],
            notes=[f"First worksheet '{sheet_name}' was used."],
        )
    finally:
        wb.close()


def _iter_xlsx_rows(path: Path, columns: list[str], limits: TabularLimits) -> Iterator[list[str | None]]:
    expected_width = len(columns)
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise DatasetValidationError("invalid_xlsx", "Uploaded XLSX file could not be read.") from exc

    try:
        ws = wb[wb.sheetnames[0]]
        rows_iter = ws.iter_rows(values_only=True)
        next(rows_iter, None)  # skip header row
        for row_num, raw_row in enumerate(rows_iter, start=1):
            row_values = list(raw_row)
            # Pad short trailing sparse rows with None; reject non-empty overflow past header width.
            if len(row_values) > expected_width:
                if any(v is not None and str(v).strip() != "" for v in row_values[expected_width:]):
                    raise DatasetValidationError(
                        "malformed_xlsx_row",
                        f"Row {row_num} has data beyond the {expected_width} header columns.",
                    )
                row_values = row_values[:expected_width]
            elif len(row_values) < expected_width:
                row_values.extend([None] * (expected_width - len(row_values)))

            if row_num > limits.max_rows:
                raise DatasetValidationError(
                    "row_limit_exceeded",
                    f"Dataset exceeds the maximum allowed limit of {limits.max_rows} rows.",
                )

            out: list[str | None] = []
            for cell in row_values:
                text = canonical_cell_text(cell)
                if text is not None and len(text) > limits.max_cell_length:
                    raise DatasetValidationError(
                        "cell_limit_exceeded",
                        f"A cell value exceeds the maximum length of {limits.max_cell_length} characters.",
                    )
                out.append(text)
            yield out
    finally:
        wb.close()


def inspect_header(path: Path, file_format: str, limits: TabularLimits) -> ParsedHeader:
    """Validate format signature, archive safety, and headers without loading full data."""

    validate_file_magic(path, file_format)
    if file_format == "csv":
        return _check_csv_utf8_and_headers(path, limits)
    return _inspect_xlsx_header(path, limits)


def iter_rows(
    path: Path,
    header: ParsedHeader,
    limits: TabularLimits,
) -> Iterator[list[str | None]]:
    """Yield raw canonical string rows in file order."""

    if header.file_format == "csv":
        yield from _iter_csv_rows(path, header.columns, limits)
    else:
        yield from _iter_xlsx_rows(path, header.columns, limits)


def read_preview_page(
    path: Path,
    *,
    file_format: str,
    columns: list[str],
    page: int,
    page_size: int,
    limits: TabularLimits,
) -> list[dict[str, str | None]]:
    """Stream only the rows needed for the requested preview page."""

    header = ParsedHeader(file_format=file_format, mime_type="", columns=columns)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    items: list[dict[str, str | None]] = []

    for idx, row in enumerate(iter_rows(path, header, limits)):
        if idx < start_idx:
            continue
        if idx >= end_idx:
            break
        items.append(dict(zip(columns, row, strict=True)))
    return items
