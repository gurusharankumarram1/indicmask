"""Enforce code-size limits on Python sources.

Files may have at most 400 lines and functions (including decorators) at most
50 lines. Cyclomatic complexity is enforced separately by ruff.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from devtasks.env import ROOT, python_files

MAX_FILE_LINES = 400
MAX_FUNCTION_LINES = 50


@dataclass(frozen=True)
class Violation:
    """One limit that a file or function exceeds."""

    path: Path
    line: int
    kind: str
    message: str


def _function_violations(path: Path, tree: ast.AST) -> list[Violation]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        end = node.end_lineno or node.lineno
        length = end - start + 1
        if length > MAX_FUNCTION_LINES:
            message = f"function {node.name} has {length} lines (max {MAX_FUNCTION_LINES})"
            found.append(Violation(path, start, "function", message))
    return sorted(found, key=lambda v: v.line)


def file_violations(path: Path) -> list[Violation]:
    """Return every size-limit violation in one Python file."""
    text = path.read_text(encoding="utf-8")
    found = []
    line_count = len(text.splitlines())
    if line_count > MAX_FILE_LINES:
        message = f"file has {line_count} lines (max {MAX_FILE_LINES})"
        found.append(Violation(path, 1, "file", message))
    found.extend(_function_violations(path, ast.parse(text, filename=str(path))))
    return found


def _expand(argv: Sequence[str]) -> list[Path]:
    if not argv:
        return python_files()
    paths: list[Path] = []
    for arg in argv:
        path = Path(arg)
        paths.extend(sorted(path.rglob("*.py")) if path.is_dir() else [path])
    return paths


def _display(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def main(argv: Sequence[str]) -> int:
    violations = [v for path in _expand(argv) for v in file_violations(path)]
    for v in violations:
        print(f"{_display(v.path)}:{v.line}: {v.message}")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
