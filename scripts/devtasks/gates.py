"""Pass/fail rules for coverage and bundle size."""

from __future__ import annotations

import gzip
from pathlib import Path

LINE_THRESHOLD = 95.0
BRANCH_THRESHOLD = 90.0
BUNDLE_LIMIT_BYTES = 30 * 1024


def _percent(covered: int, total: int) -> float:
    return 100.0 if total == 0 else 100.0 * covered / total


def coverage_failures(totals: dict[str, int]) -> list[str]:
    """Check coverage.py JSON totals against the line and branch thresholds."""
    lines = _percent(totals["covered_lines"], totals["num_statements"])
    branches = _percent(totals["covered_branches"], totals["num_branches"])
    failures = []
    if lines < LINE_THRESHOLD:
        failures.append(f"line coverage {lines:.2f}% is below {LINE_THRESHOLD:.0f}%")
    if branches < BRANCH_THRESHOLD:
        failures.append(f"branch coverage {branches:.2f}% is below {BRANCH_THRESHOLD:.0f}%")
    return failures


def gzip_size(path: Path) -> int:
    """Size in bytes of the file after maximum gzip compression."""
    return len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))


def bundle_size_failures(size: int) -> list[str]:
    """Check the minified + gzipped bundle size against its budget."""
    if size > BUNDLE_LIMIT_BYTES:
        return [f"bundle is {size} bytes gzipped; budget is {BUNDLE_LIMIT_BYTES}"]
    return []
