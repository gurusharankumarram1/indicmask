"""Paths and process helpers shared by every task."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY_DIR = ROOT / "python"
TS_DIR = ROOT / "ts"
VENV_DIR = PY_DIR / ".venv"
DIST_DIR = ROOT / "dist"
IS_WINDOWS = sys.platform == "win32"


class TaskError(Exception):
    """A task cannot run (missing tool, missing setup). Exit code 2."""


def venv_python() -> Path:
    """Path of the Python interpreter inside python/.venv."""
    sub = ("Scripts", "python.exe") if IS_WINDOWS else ("bin", "python")
    return VENV_DIR.joinpath(*sub)


def require_venv() -> Path:
    """Return the venv interpreter or explain how to create it."""
    python = venv_python()
    if not python.is_file():
        raise TaskError("python/.venv is missing; run `make setup` first")
    return python


def require_node_modules() -> None:
    """Fail clearly when the TypeScript dev dependencies are not installed."""
    if not (TS_DIR / "node_modules").is_dir():
        raise TaskError("ts/node_modules is missing; run `make setup` first")


def npm() -> str:
    """Absolute path of the npm executable."""
    found = shutil.which("npm")
    if not found:
        raise TaskError("npm was not found on PATH; install Node.js 22 or newer")
    return found


def run(
    cmd: Sequence[str | Path],
    *,
    cwd: Path = ROOT,
    env: Mapping[str, str] | None = None,
) -> int:
    """Run a command (never through a shell) and return its exit code."""
    args = [str(part) for part in cmd]
    print(f"$ {shlex.join(args)}", flush=True)
    merged = {**os.environ, **env} if env else None
    return subprocess.run(args, cwd=cwd, env=merged, check=False).returncode


def capture(
    cmd: Sequence[str | Path],
    *,
    cwd: Path = ROOT,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command, optionally feeding `stdin`, and capture its text output."""
    args = [str(part) for part in cmd]
    print(f"$ {shlex.join(args)}", flush=True)
    merged = {**os.environ, **env} if env else None
    return subprocess.run(
        args,
        cwd=cwd,
        env=merged,
        capture_output=True,
        input=stdin,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def first_failure(*codes: int) -> int:
    """Return the first non-zero exit code, or 0."""
    return next((code for code in codes if code != 0), 0)


def python_files() -> list[Path]:
    """Python sources checked by lint, limits and ReDoS scans."""
    roots = [PY_DIR / "src", PY_DIR / "tests", ROOT / "scripts"]
    return sorted(p for root in roots if root.is_dir() for p in root.rglob("*.py"))


def console_print(text: str) -> None:
    """Print text that may hold any script, even on a console with a narrow encoding."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, errors="replace").decode(encoding), flush=True)
