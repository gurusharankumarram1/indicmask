"""Quality gates: coverage and bundle size."""

from __future__ import annotations

import gzip
from pathlib import Path

from devtasks import gates


def _totals(lines: tuple[int, int], branches: tuple[int, int]) -> dict[str, int]:
    return {
        "covered_lines": lines[0],
        "num_statements": lines[1],
        "covered_branches": branches[0],
        "num_branches": branches[1],
    }


def test_coverage_at_thresholds_passes() -> None:
    assert gates.coverage_failures(_totals((95, 100), (90, 100))) == []


def test_coverage_below_line_threshold_fails() -> None:
    failures = gates.coverage_failures(_totals((94, 100), (100, 100)))
    assert len(failures) == 1
    assert "line" in failures[0]


def test_coverage_below_branch_threshold_fails() -> None:
    failures = gates.coverage_failures(_totals((100, 100), (89, 100)))
    assert len(failures) == 1
    assert "branch" in failures[0]


def test_coverage_both_below_reports_both() -> None:
    assert len(gates.coverage_failures(_totals((1, 100), (1, 100)))) == 2


def test_coverage_without_branches_or_statements_is_full() -> None:
    assert gates.coverage_failures(_totals((0, 0), (0, 0))) == []


def test_percent_rounding_does_not_hide_shortfall() -> None:
    # 94.99% must not be rounded up to 95%.
    assert gates.coverage_failures(_totals((9499, 10000), (100, 100))) != []


def test_bundle_size_within_budget(tmp_path: Path) -> None:
    payload = b"export const VERSION = '0.0.0';\n"
    path = tmp_path / "index.js"
    path.write_bytes(payload)
    size = gates.gzip_size(path)
    assert size == len(gzip.compress(payload, compresslevel=9, mtime=0))
    assert gates.bundle_size_failures(size) == []


def test_bundle_size_over_budget_fails() -> None:
    assert gates.bundle_size_failures(gates.BUNDLE_LIMIT_BYTES + 1) != []
    assert gates.bundle_size_failures(gates.BUNDLE_LIMIT_BYTES) == []
