"""Top-level pure reconciliation pipeline with invariant verification (§3, §6, §8)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from app.engine.comparators import compare_paired_record
from app.engine.matcher import (
    build_duplicate_detail,
    build_unprocessed_result,
    evaluate_side_rows,
)
from app.engine.normalization import compute_record_key_display, compute_record_key_hash
from app.engine.types import (
    EngineConfig,
    Outcome,
    RecordResult,
    Stats,
    normalize_config,
    validate_columns_present,
)

_NON_NULL_KEY_CLASSES = frozenset(
    {"matched", "mismatched", "missing_in_a", "missing_in_b", "duplicate"}
)


def _compute_stats(results: Sequence[RecordResult]) -> Stats:
    counts = {
        "matched": 0,
        "mismatched": 0,
        "missing_in_a": 0,
        "missing_in_b": 0,
        "duplicate": 0,
        "invalid": 0,
        "unprocessed": 0,
    }
    for res in results:
        counts[res.classification] += 1

    result_count = len(results)
    if result_count == 0:
        success_rate: Decimal | None = None
    else:
        success_rate = (
            Decimal(counts["matched"]) / Decimal(result_count) * Decimal("100")
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return Stats(
        result_count=result_count,
        matched_count=counts["matched"],
        mismatched_count=counts["mismatched"],
        missing_in_a_count=counts["missing_in_a"],
        missing_in_b_count=counts["missing_in_b"],
        duplicate_count=counts["duplicate"],
        invalid_count=counts["invalid"],
        unprocessed_count=counts["unprocessed"],
        success_rate=success_rate,
    )


def _assert_invariants(
    results: Sequence[RecordResult],
    rows_a_len: int,
    rows_b_len: int,
    stats: Stats,
) -> None:
    """Assert every post-run invariant defined in spec §8.3."""

    total_a = sum(len(r.row_numbers_a or ()) for r in results)
    total_b = sum(len(r.row_numbers_b or ()) for r in results)
    assert total_a == rows_a_len, f"Row accounting A mismatch: {total_a} != {rows_a_len}"
    assert total_b == rows_b_len, f"Row accounting B mismatch: {total_b} != {rows_b_len}"

    hashes = [r.record_key_hash for r in results if r.record_key_hash is not None]
    assert len(set(hashes)) == len(hashes), "Duplicate non-null record_key_hash emitted."

    sum_classes = (
        stats.matched_count
        + stats.mismatched_count
        + stats.missing_in_a_count
        + stats.missing_in_b_count
        + stats.duplicate_count
        + stats.invalid_count
        + stats.unprocessed_count
    )
    assert sum_classes == stats.result_count, "Classification counts do not sum to result_count."

    for r in results:
        if r.classification in _NON_NULL_KEY_CLASSES:
            assert r.record_key is not None and r.record_key_hash is not None, (
                f"{r.classification} group missing record_key/hash"
            )
        if r.classification == "matched":
            assert r.difference_count == 0, "matched result must have zero details."
        elif r.classification in {"missing_in_a", "missing_in_b"}:
            assert r.difference_count == 0, "missing result must have zero details."
        else:
            assert r.difference_count >= 1, f"{r.classification} result must have >=1 detail."


def reconcile(
    rows_a: Sequence[Mapping[str, str | None]],
    rows_b: Sequence[Mapping[str, str | None]],
    config: EngineConfig | Mapping[str, object],
) -> Outcome:
    """Execute deterministic reconciliation of ``rows_a`` against ``rows_b``."""

    validated = normalize_config(config)
    validate_columns_present(rows_a, rows_b, validated)

    side_a = evaluate_side_rows(rows_a, validated, side="A")
    side_b = evaluate_side_rows(rows_b, validated, side="B")

    all_keys = sorted(set(side_a.groups) | set(side_b.groups))
    results: list[RecordResult] = []

    for key_tuple in all_keys:
        nums_a = tuple(side_a.groups[key_tuple]) if key_tuple in side_a.groups else None
        nums_b = tuple(side_b.groups[key_tuple]) if key_tuple in side_b.groups else None
        record_key = compute_record_key_display(key_tuple)
        record_key_hash = compute_record_key_hash(key_tuple)

        try:
            count_a = len(nums_a) if nums_a else 0
            count_b = len(nums_b) if nums_b else 0

            # Priority 2: duplicate detection precedes missing and field validation.
            if count_a > 1 or count_b > 1:
                results.append(
                    RecordResult(
                        classification="duplicate",
                        record_key=record_key,
                        record_key_hash=record_key_hash,
                        row_numbers_a=nums_a,
                        row_numbers_b=nums_b,
                        details=(build_duplicate_detail(nums_a, nums_b),),
                    )
                )
            # Priority 3: present in B only.
            elif count_a == 0 and count_b == 1:
                results.append(
                    RecordResult(
                        classification="missing_in_a",
                        record_key=record_key,
                        record_key_hash=record_key_hash,
                        row_numbers_a=None,
                        row_numbers_b=nums_b,
                        details=(),
                    )
                )
            # Priority 4: present in A only.
            elif count_a == 1 and count_b == 0:
                results.append(
                    RecordResult(
                        classification="missing_in_b",
                        record_key=record_key,
                        record_key_hash=record_key_hash,
                        row_numbers_a=nums_a,
                        row_numbers_b=None,
                        details=(),
                    )
                )
            # Priority 5–7: paired record field validation and comparison.
            else:
                assert nums_a is not None and nums_b is not None
                row_a = rows_a[nums_a[0] - 1]
                row_b = rows_b[nums_b[0] - 1]
                classification, details = compare_paired_record(row_a, row_b, validated)
                results.append(
                    RecordResult(
                        classification=classification,
                        record_key=record_key,
                        record_key_hash=record_key_hash,
                        row_numbers_a=nums_a,
                        row_numbers_b=nums_b,
                        details=details,
                    )
                )
        except Exception:
            results.append(
                build_unprocessed_result(
                    record_key=record_key,
                    record_key_hash=record_key_hash,
                    row_numbers_a=nums_a,
                    row_numbers_b=nums_b,
                )
            )

    # Append key-invalid rows from A then B in ascending row-number order (§6.1).
    results.extend(side_a.key_invalid_results)
    results.extend(side_b.key_invalid_results)
    results.extend(side_a.unprocessed_results)
    results.extend(side_b.unprocessed_results)

    stats = _compute_stats(results)
    _assert_invariants(results, len(rows_a), len(rows_b), stats)

    return Outcome(
        results=tuple(results),
        rows_a=len(rows_a),
        rows_b=len(rows_b),
        stats=stats,
    )
