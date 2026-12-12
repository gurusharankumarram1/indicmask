"""Shared paths and helpers for the test suite."""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_DIR = REPO_ROOT / "python"
TS_DIR = REPO_ROOT / "ts"
SCRIPTS_DIR = REPO_ROOT / "scripts"


def git(*args: str) -> subprocess.CompletedProcess[str]:
    """Run a git command in the repository root and capture its output."""
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def committable_files() -> list[Path]:
    """Every file that is tracked or would be added by `git add -A`."""
    proc = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    assert proc.returncode == 0, proc.stderr
    names = [n for n in proc.stdout.split("\0") if n]
    return [REPO_ROOT / n for n in names if (REPO_ROOT / n).is_file()]


def read_text_or_none(path: Path) -> str | None:
    """Return the file's text, or None for binary files."""
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def best_seconds(fn: Callable[[], object], runs: int = 5) -> float:
    """Fastest of a few runs: other programs can slow one run, not all of them."""
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - start)
    return best


def grows_linearly(work: Callable[[str], object], unit: str, small: int, large: int) -> bool:
    """Whether `large` repeats of `unit` cost at most twice their share of `small` repeats.

    Four times the input may cost at most eight times as long; anything
    quadratic is far above that. Small and large runs alternate, so a busy
    machine slows both; it takes at least three and at most ten pairs.
    """
    small_text, large_text = unit * small, unit * large
    small_time = large_time = float("inf")
    for pair in range(10):
        small_time = min(small_time, best_seconds(lambda: work(small_text), runs=1))
        large_time = min(large_time, best_seconds(lambda: work(large_text), runs=1))
        if pair >= 2 and large_time <= 2 * (large / small) * small_time + 0.005:
            return True
    return False


def scan_all(regex: re.Pattern[str], text: str) -> list[re.Match[str]]:
    """Every match of `regex` in `text`."""
    return list(regex.finditer(text))
