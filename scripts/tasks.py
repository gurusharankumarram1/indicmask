"""Task runner for local development.

Every `make <target>` forwards here, so `python scripts/tasks.py <target>`
does exactly the same thing on systems without make.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Mapping, Sequence

from devtasks import lifecycle, quality
from devtasks.env import TaskError

Target = Callable[[], int]

CHECK_STEPS: tuple[str, ...] = (
    "sync-spec",
    "docs",
    "lint",
    "type",
    "test",
    "cov",
    "audit",
    "build",
    "docs-site",
    "smoke",
)
QUICK_STEPS: tuple[str, ...] = ("lint", "type", "unit-tests")

USAGE = "usage: python scripts/tasks.py <target>   (python scripts/tasks.py --list)"


def run_sequence(names: Sequence[str], registry: Mapping[str, Target]) -> int:
    """Run named steps in order, stop at the first failure, print timings."""
    timings: list[tuple[str, float, int]] = []
    code = 0
    for name in names:
        print(f"\n=== {name} ===", flush=True)
        start = time.perf_counter()
        code = registry[name]()
        timings.append((name, time.perf_counter() - start, code))
        if code != 0:
            break
    print("\n=== summary ===")
    for name, seconds, step_code in timings:
        status = "ok" if step_code == 0 else f"FAILED (exit {step_code})"
        print(f"  {name:<10} {seconds:7.1f}s  {status}")
    return code


def _composite(steps: tuple[str, ...]) -> Target:
    return lambda: run_sequence(steps, {**TARGETS, **INTERNAL})


TARGETS: dict[str, Target] = {
    "quick": _composite(QUICK_STEPS),
    "setup": lifecycle.setup,
    "fmt": lifecycle.fmt,
    "lint": quality.lint,
    "type": quality.type_check,
    "test": quality.test,
    "cov": quality.cov,
    "audit": quality.audit,
    "docs": lifecycle.docs,
    "docs-site": lifecycle.docs_site,
    "benchmark": lifecycle.benchmark,
    "sync-spec": lifecycle.sync,
    "build": lifecycle.build,
    "smoke": lifecycle.smoke,
    "check": _composite(CHECK_STEPS),
}
INTERNAL: dict[str, Target] = {"unit-tests": quality.unit_tests}


def main(argv: Sequence[str]) -> int:
    if list(argv) == ["--list"]:
        print("\n".join(TARGETS))
        return 0
    if len(argv) != 1 or argv[0] not in TARGETS:
        print(USAGE, file=sys.stderr)
        print(f"targets: {' '.join(TARGETS)}", file=sys.stderr)
        return 2
    try:
        return TARGETS[argv[0]]()
    except TaskError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
