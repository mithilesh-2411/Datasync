"""Key evaluation, grouping, duplicate formatting, and unprocessed-error records."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.engine.normalization import is_empty, normalize_string
from app.engine.types import Detail, EngineConfig, RecordResult

UNPROCESSED_DESCRIPTION = "Record could not be processed because of an internal error"


@dataclass(frozen=True, slots=True)
class EvaluatedSide:
    groups: dict[tuple[str, ...], list[int]]
    key_invalid_results: list[RecordResult]
    unprocessed_results: list[RecordResult]


def _format_side_occurrences(label: str, row_numbers: tuple[int, ...] | None) -> str:
    if not row_numbers:
        return f"0 time(s) in {label}"
    joined = ", ".join(str(n) for n in row_numbers)
    return f"{len(row_numbers)} time(s) in {label} (rows {joined})"


def build_duplicate_detail(
    row_numbers_a: tuple[int, ...] | None,
    row_numbers_b: tuple[int, ...] | None,
) -> Detail:
    """Build the verbatim duplicate-key detail string from spec §7."""

    desc = (
        f"Key appears {_format_side_occurrences('Dataset A', row_numbers_a)} "
        f"and {_format_side_occurrences('Dataset B', row_numbers_b)}"
    )
    return Detail(
        field_name=None,
        detail_type="duplicate_key",
        dataset_a_value=None,
        dataset_b_value=None,
        difference_description=desc,
    )


def build_unprocessed_result(
    *,
    record_key: str | None,
    record_key_hash: str | None,
    row_numbers_a: tuple[int, ...] | None,
    row_numbers_b: tuple[int, ...] | None,
) -> RecordResult:
    """Build an ``unprocessed`` result group for an unexpected per-group error (§9.3)."""

    return RecordResult(
        classification="unprocessed",
        record_key=record_key,
        record_key_hash=record_key_hash,
        row_numbers_a=row_numbers_a,
        row_numbers_b=row_numbers_b,
        details=(
            Detail(
                field_name=None,
                detail_type="unprocessed",
                dataset_a_value=None,
                dataset_b_value=None,
                difference_description=UNPROCESSED_DESCRIPTION,
            ),
        ),
    )


def evaluate_side_rows(
    rows: Sequence[Mapping[str, str | None]],
    config: EngineConfig,
    *,
    side: str,
) -> EvaluatedSide:
    """Evaluate every row's business key components on one side (``'A'`` or ``'B'``)."""

    is_a = side == "A"
    side_label = "Dataset A" if is_a else "Dataset B"
    fields_by_a = {f.dataset_a_column: f for f in config.fields}
    key_rules = [fields_by_a[name] for name in config.key_fields]

    groups: dict[tuple[str, ...], list[int]] = defaultdict(list)
    key_invalid_results: list[RecordResult] = []
    unprocessed_results: list[RecordResult] = []

    for row_num, row in enumerate(rows, start=1):
        try:
            components: list[str] = []
            empty_key_details: list[Detail] = []
            for rule in key_rules:
                raw_val = row.get(rule.dataset_a_column if is_a else rule.dataset_b_column)
                if is_empty(raw_val):
                    empty_key_details.append(
                        Detail(
                            field_name=rule.dataset_a_column,
                            detail_type="record_error",
                            dataset_a_value=None,
                            dataset_b_value=None,
                            difference_description=f"Business key component is empty in {side_label}",
                        )
                    )
                else:
                    assert raw_val is not None
                    components.append(
                        normalize_string(
                            raw_val,
                            whitespace=rule.normalize_whitespace,
                            case=rule.normalize_case,
                        )
                    )
            if empty_key_details:
                key_invalid_results.append(
                    RecordResult(
                        classification="invalid",
                        record_key=None,
                        record_key_hash=None,
                        row_numbers_a=(row_num,) if is_a else None,
                        row_numbers_b=(row_num,) if not is_a else None,
                        details=tuple(empty_key_details),
                    )
                )
            else:
                groups[tuple(components)].append(row_num)
        except Exception:
            unprocessed_results.append(
                build_unprocessed_result(
                    record_key=None,
                    record_key_hash=None,
                    row_numbers_a=(row_num,) if is_a else None,
                    row_numbers_b=(row_num,) if not is_a else None,
                )
            )

    return EvaluatedSide(
        groups=groups,
        key_invalid_results=key_invalid_results,
        unprocessed_results=unprocessed_results,
    )
