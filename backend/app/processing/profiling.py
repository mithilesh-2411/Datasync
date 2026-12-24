"""Column profiling, inferred type detection, warnings, and exact duplicate grouping."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.processing.tabular import DatasetValidationError

MAX_SAMPLE_VALUES = 5
MAX_DUPLICATE_SAMPLES = 20

_INT_RE = re.compile(r"^[+-]?\d+$")
_BOOL_VALUES = frozenset({"true", "false", "yes", "no"})
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%d %H:%M:%S",
)


@dataclass(slots=True)
class ColumnProfile:
    name: str
    position: int
    inferred_type: str
    empty_count: int
    distinct_count: int
    type_counts: dict[str, int]
    sample_values: list[str]


@dataclass(slots=True)
class DatasetProfile:
    row_count: int
    column_count: int
    exact_duplicate_group_count: int
    exact_duplicate_row_count: int
    columns: list[ColumnProfile]
    validation_summary: dict[str, Any]


def classify_cell_type(raw_value: str) -> str:
    """Classify a single non-empty cell string into a profiling type."""

    text = raw_value.strip()
    lowered = text.lower()
    if lowered in _BOOL_VALUES:
        return "boolean"

    # Leading-zero multi-digit identifiers (e.g., "00123") behave as strings, not integers.
    digits_part = text[1:] if text.startswith(("+", "-")) else text
    if _INT_RE.match(text):
        if len(digits_part) > 1 and digits_part.startswith("0"):
            return "string"
        return "integer"

    try:
        dec = Decimal(text)
        if dec.is_finite():
            return "decimal"
    except InvalidOperation:
        pass

    for fmt in _DATE_FORMATS:
        try:
            datetime.strptime(text, fmt)
            return "date"
        except ValueError:
            continue

    return "string"


def _infer_column_type(type_counts: dict[str, int], empty_count: int, total_rows: int) -> str:
    if total_rows == 0 or empty_count == total_rows or not type_counts:
        return "empty"
    if len(type_counts) == 1:
        return next(iter(type_counts))
    # Pure integer + decimal counts infer as decimal.
    if set(type_counts.keys()) == {"integer", "decimal"}:
        return "decimal"
    # Otherwise pick the dominant type if >= 50% (breaking ties deterministically).
    ordered = sorted(type_counts.items(), key=lambda item: (-item[1], item[0]))
    dominant_type, dominant_count = ordered[0]
    non_empty = total_rows - empty_count
    if dominant_count / non_empty >= 0.5:
        return dominant_type
    return "string"


def _row_signature_hash(row: list[str | None]) -> str:
    encoded = json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def profile_rows(
    columns: list[str],
    rows: Iterable[list[str | None]],
    *,
    notes: list[str] | None = None,
) -> DatasetProfile:
    """Stream-profile every column and detect exact duplicate rows."""

    col_count = len(columns)
    empty_counts = [0] * col_count
    type_counts: list[dict[str, int]] = [defaultdict(int) for _ in range(col_count)]
    distinct_sets: list[set[str]] = [set() for _ in range(col_count)]
    samples: list[list[str]] = [[] for _ in range(col_count)]

    row_positions_by_hash: dict[str, list[int]] = defaultdict(list)
    row_count = 0
    total_empty_cells = 0

    for row_num, row in enumerate(rows, start=1):
        row_count += 1
        row_positions_by_hash[_row_signature_hash(row)].append(row_num)
        for idx, value in enumerate(row):
            if value is None or value.strip() == "":
                empty_counts[idx] += 1
                total_empty_cells += 1
                continue
            cell_type = classify_cell_type(value)
            type_counts[idx][cell_type] += 1
            if value not in distinct_sets[idx]:
                distinct_sets[idx].add(value)
                if len(samples[idx]) < MAX_SAMPLE_VALUES:
                    samples[idx].append(value)

    if row_count == 0:
        raise DatasetValidationError(
            "zero_data_rows",
            "Dataset must contain at least one data row.",
        )

    warnings: list[dict[str, str]] = []
    col_profiles: list[ColumnProfile] = []

    for idx, col_name in enumerate(columns):
        counts_dict = dict(sorted(type_counts[idx].items()))
        inferred = _infer_column_type(counts_dict, empty_counts[idx], row_count)
        if inferred == "empty":
            warnings.append(
                {
                    "code": "empty_column",
                    "column": col_name,
                    "message": f"Column '{col_name}' is completely empty.",
                }
            )
        elif len(counts_dict) > 1 and set(counts_dict.keys()) != {"integer", "decimal"}:
            non_dominant = sum(
                c for t, c in counts_dict.items() if t != inferred and not (inferred == "decimal" and t == "integer")
            )
            if non_dominant > 0:
                warnings.append(
                    {
                        "code": "mixed_types",
                        "column": col_name,
                        "message": f"Column '{col_name}' contains {non_dominant} value(s) that do not match inferred type '{inferred}'.",
                    }
                )

        col_profiles.append(
            ColumnProfile(
                name=col_name,
                position=idx + 1,
                inferred_type=inferred,
                empty_count=empty_counts[idx],
                distinct_count=len(distinct_sets[idx]),
                type_counts=counts_dict,
                sample_values=samples[idx],
            )
        )

    duplicate_groups = [positions for positions in row_positions_by_hash.values() if len(positions) > 1]
    duplicate_groups.sort(key=lambda pos: pos[0])
    duplicate_group_count = len(duplicate_groups)
    # Extra rows beyond the first occurrence in each duplicate group.
    duplicate_row_count = sum(len(pos) - 1 for pos in duplicate_groups)
    duplicate_samples = [
        {"rows": pos[:10], "count": len(pos)}
        for pos in duplicate_groups[:MAX_DUPLICATE_SAMPLES]
    ]

    validation_summary: dict[str, Any] = {
        "warnings": warnings,
        "empty_cells": total_empty_cells,
        "duplicate_row_groups": duplicate_group_count,
        "duplicate_row_count": duplicate_row_count,
        "duplicate_samples": duplicate_samples,
        "notes": list(notes) if notes else [],
    }

    return DatasetProfile(
        row_count=row_count,
        column_count=col_count,
        exact_duplicate_group_count=duplicate_group_count,
        exact_duplicate_row_count=duplicate_row_count,
        columns=col_profiles,
        validation_summary=validation_summary,
    )
