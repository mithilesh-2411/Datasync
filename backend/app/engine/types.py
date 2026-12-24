"""Immutable data types and strict configuration validation for ``app.engine``."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

VALID_COMPARISON_TYPES = frozenset({"string", "number", "date", "boolean"})
ALLOWED_DATE_DIRECTIVES = frozenset({"Y", "y", "m", "d", "H", "M", "S", "f", "z", "%"})
MAX_MAPPING_FIELDS = 50
MAX_DATE_FORMATS = 10
MAX_DATE_FORMAT_LENGTH = 32
MAX_TOLERANCE = Decimal("999999999999999.999999")

_DIRECTIVE_RE = re.compile(r"%(.)")


class EngineConfigError(ValueError):
    """Raised before processing when engine configuration or columns are invalid."""


@dataclass(frozen=True, slots=True)
class FieldRule:
    position: int
    dataset_a_column: str
    dataset_b_column: str
    comparison_type: str
    is_key: bool = False
    normalize_whitespace: bool = True
    normalize_case: bool = False
    is_required: bool = False
    numeric_tolerance: Decimal | None = None
    date_formats: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class EngineConfig:
    schema_version: int
    key_fields: tuple[str, ...]
    fields: tuple[FieldRule, ...]


@dataclass(frozen=True, slots=True)
class Detail:
    field_name: str | None
    detail_type: str
    dataset_a_value: str | None
    dataset_b_value: str | None
    difference_description: str


@dataclass(frozen=True, slots=True)
class RecordResult:
    classification: str
    record_key: str | None
    record_key_hash: str | None
    row_numbers_a: tuple[int, ...] | None
    row_numbers_b: tuple[int, ...] | None
    details: tuple[Detail, ...]

    @property
    def difference_count(self) -> int:
        return len(self.details)


@dataclass(frozen=True, slots=True)
class Stats:
    result_count: int
    matched_count: int
    mismatched_count: int
    missing_in_a_count: int
    missing_in_b_count: int
    duplicate_count: int
    invalid_count: int
    unprocessed_count: int
    success_rate: Decimal | None


@dataclass(frozen=True, slots=True)
class Outcome:
    results: tuple[RecordResult, ...]
    rows_a: int
    rows_b: int
    stats: Stats


def _validate_date_format(pattern: Any) -> str:
    if not isinstance(pattern, str) or not pattern:
        raise EngineConfigError("Each date format must be a non-empty string.")
    if len(pattern) > MAX_DATE_FORMAT_LENGTH:
        raise EngineConfigError(
            f"Date format exceeds {MAX_DATE_FORMAT_LENGTH} characters."
        )
    idx = 0
    while idx < len(pattern):
        ch = pattern[idx]
        if ch == "%":
            if idx + 1 >= len(pattern):
                raise EngineConfigError("Date format ends with a dangling '%'.")
            directive = pattern[idx + 1]
            if directive not in ALLOWED_DATE_DIRECTIVES:
                raise EngineConfigError(
                    f"Unsupported date format directive '%{directive}'."
                )
            idx += 2
        else:
            idx += 1
    return pattern


def _parse_tolerance(raw: Any) -> Decimal | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise EngineConfigError("numeric_tolerance must be a decimal string, Decimal, or null.")
    try:
        dec = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise EngineConfigError("numeric_tolerance is not a valid decimal.") from exc
    if not dec.is_finite():
        raise EngineConfigError("numeric_tolerance must be finite.")
    if dec < 0:
        raise EngineConfigError("numeric_tolerance must be non-negative.")
    if dec > MAX_TOLERANCE:
        raise EngineConfigError("numeric_tolerance exceeds DECIMAL(21,6) maximum.")
    sign, digits, exponent = dec.as_tuple()
    if isinstance(exponent, int) and exponent < -6:
        raise EngineConfigError("numeric_tolerance supports at most 6 fractional digits.")
    return dec


def normalize_config(raw_config: EngineConfig | Mapping[str, Any]) -> EngineConfig:
    """Validate and coerce a plain mapping or ``EngineConfig`` into a strict ``EngineConfig``."""

    if isinstance(raw_config, EngineConfig):
        schema_version = raw_config.schema_version
        key_fields_raw: Sequence[Any] = raw_config.key_fields
        fields_raw: Sequence[Any] = raw_config.fields
    elif isinstance(raw_config, Mapping):
        schema_version = raw_config.get("schema_version")
        key_fields_raw = raw_config.get("key_fields")  # type: ignore[assignment]
        fields_raw = raw_config.get("fields")  # type: ignore[assignment]
    else:
        raise EngineConfigError("config must be an EngineConfig or mapping.")

    if schema_version != 1:
        raise EngineConfigError("Unsupported schema_version; expected 1.")

    if not isinstance(fields_raw, Sequence) or isinstance(fields_raw, (str, bytes)):
        raise EngineConfigError("fields must be a non-empty sequence.")
    if not (1 <= len(fields_raw) <= MAX_MAPPING_FIELDS):
        raise EngineConfigError(f"fields must contain between 1 and {MAX_MAPPING_FIELDS} entries.")

    parsed_fields: list[FieldRule] = []
    seen_a: set[str] = set()
    seen_b: set[str] = set()
    seen_positions: set[int] = set()

    for idx, entry in enumerate(fields_raw, start=1):
        if isinstance(entry, FieldRule):
            pos = entry.position
            col_a = entry.dataset_a_column
            col_b = entry.dataset_b_column
            cmp_type = entry.comparison_type
            is_key = entry.is_key
            norm_ws = entry.normalize_whitespace
            norm_case = entry.normalize_case
            is_req = entry.is_required
            raw_tol = entry.numeric_tolerance
            raw_dates = entry.date_formats
        elif isinstance(entry, Mapping):
            pos = entry.get("position", idx)
            col_a = entry.get("dataset_a_column")
            col_b = entry.get("dataset_b_column")
            cmp_type = entry.get("comparison_type")
            is_key = bool(entry.get("is_key", False))
            norm_ws = bool(entry.get("normalize_whitespace", True))
            norm_case = bool(entry.get("normalize_case", False))
            is_req = bool(entry.get("is_required", False))
            raw_tol = entry.get("numeric_tolerance")
            raw_dates = entry.get("date_formats")
        else:
            raise EngineConfigError(f"Field entry {idx} must be a FieldRule or mapping.")

        if isinstance(pos, bool) or not isinstance(pos, int) or pos < 1:
            raise EngineConfigError("Field position must be a positive integer.")
        if pos in seen_positions:
            raise EngineConfigError(f"Duplicate field position: {pos}.")
        seen_positions.add(pos)

        if not isinstance(col_a, str) or not col_a:
            raise EngineConfigError("dataset_a_column must be a non-empty string.")
        if not isinstance(col_b, str) or not col_b:
            raise EngineConfigError("dataset_b_column must be a non-empty string.")
        if col_a in seen_a:
            raise EngineConfigError(f"Duplicate dataset_a_column '{col_a}'.")
        if col_b in seen_b:
            raise EngineConfigError(f"Duplicate dataset_b_column '{col_b}'.")
        seen_a.add(col_a)
        seen_b.add(col_b)

        if cmp_type not in VALID_COMPARISON_TYPES:
            raise EngineConfigError(f"Unknown comparison_type '{cmp_type}'.")

        if is_key and cmp_type != "string":
            raise EngineConfigError(f"Key field '{col_a}' must use comparison_type 'string'.")

        tol = _parse_tolerance(raw_tol)
        if tol is not None and cmp_type != "number":
            raise EngineConfigError(
                f"numeric_tolerance is only allowed for 'number' fields ('{col_a}')."
            )

        date_formats: tuple[str, ...] | None = None
        if raw_dates is not None:
            if cmp_type != "date":
                raise EngineConfigError(
                    f"date_formats is only allowed for 'date' fields ('{col_a}')."
                )
            if (
                not isinstance(raw_dates, Sequence)
                or isinstance(raw_dates, (str, bytes))
                or not (1 <= len(raw_dates) <= MAX_DATE_FORMATS)
            ):
                raise EngineConfigError(
                    f"date_formats must contain between 1 and {MAX_DATE_FORMATS} patterns."
                )
            date_formats = tuple(_validate_date_format(p) for p in raw_dates)

        parsed_fields.append(
            FieldRule(
                position=pos,
                dataset_a_column=col_a,
                dataset_b_column=col_b,
                comparison_type=cmp_type,
                is_key=bool(is_key),
                normalize_whitespace=bool(norm_ws),
                normalize_case=bool(norm_case),
                is_required=bool(is_req),
                numeric_tolerance=tol,
                date_formats=date_formats,
            )
        )

    parsed_fields.sort(key=lambda f: f.position)
    expected_positions = list(range(1, len(parsed_fields) + 1))
    if [f.position for f in parsed_fields] != expected_positions:
        raise EngineConfigError("Field positions must form a contiguous sequence 1..N.")

    if (
        not isinstance(key_fields_raw, Sequence)
        or isinstance(key_fields_raw, (str, bytes))
        or len(key_fields_raw) == 0
    ):
        raise EngineConfigError("key_fields must be a non-empty sequence.")

    fields_by_a = {f.dataset_a_column: f for f in parsed_fields}
    key_tuple: list[str] = []
    seen_keys: set[str] = set()
    for kf in key_fields_raw:
        if not isinstance(kf, str) or kf not in fields_by_a:
            raise EngineConfigError(f"key_field '{kf}' is not present in mapped fields.")
        if kf in seen_keys:
            raise EngineConfigError(f"Duplicate key_field '{kf}'.")
        rule = fields_by_a[kf]
        if not rule.is_key:
            raise EngineConfigError(f"key_field '{kf}' must have is_key=True.")
        if rule.comparison_type != "string":
            raise EngineConfigError(f"key_field '{kf}' must have comparison_type='string'.")
        seen_keys.add(kf)
        key_tuple.append(kf)

    flagged_keys = {f.dataset_a_column for f in parsed_fields if f.is_key}
    if flagged_keys != seen_keys:
        missing = sorted(flagged_keys - seen_keys)
        raise EngineConfigError(f"Key field(s) missing from key_fields: {missing}.")

    return EngineConfig(
        schema_version=1,
        key_fields=tuple(key_tuple),
        fields=tuple(parsed_fields),
    )


def validate_columns_present(
    rows_a: Sequence[Mapping[str, str | None]],
    rows_b: Sequence[Mapping[str, str | None]],
    config: EngineConfig,
) -> None:
    """Verify every mapped column exists in every row on its respective side."""

    required_a = {f.dataset_a_column for f in config.fields}
    required_b = {f.dataset_b_column for f in config.fields}

    for idx, row in enumerate(rows_a, start=1):
        missing = required_a - set(row.keys())
        if missing:
            raise EngineConfigError(
                f"Dataset A row {idx} is missing mapped column(s): {sorted(missing)}."
            )
    for idx, row in enumerate(rows_b, start=1):
        missing = required_b - set(row.keys())
        if missing:
            raise EngineConfigError(
                f"Dataset B row {idx} is missing mapped column(s): {sorted(missing)}."
            )
