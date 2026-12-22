"""Aggregate accuracy and timing metrics for the synthetic benchmark."""

from __future__ import annotations

import json
import sys

from bench import accuracy, perf


def run(
    scale: float = 1.0, iterations: int = 2000, warmup: int = 200, log_size: int = 20 * 1024 * 1024
) -> int:
    result, failures = accuracy.measure(scale)
    result["python"] = perf.python_times(iterations, warmup)
    result["node"] = perf.node_times(iterations, warmup)
    result["cli"] = perf.cli_times(log_size)
    print(json.dumps(result, indent=2))
    for error in failures:
        print(error, file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(run())
