"""Quality targets: lint, type, tests, coverage, audit."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from pathlib import Path

from devtasks import gates
from devtasks.env import (
    IS_WINDOWS,
    PY_DIR,
    ROOT,
    TS_DIR,
    VENV_DIR,
    TaskError,
    capture,
    console_print,
    npm,
    python_files,
    require_node_modules,
    require_venv,
    run,
)

COVERAGE_JSON = PY_DIR / "coverage.json"
UTF8 = {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
NEWLINE = chr(10)


def sequence(*steps: Callable[[], int]) -> int:
    """Run steps in order and stop at the first non-zero exit code."""
    for step in steps:
        code = step()
        if code != 0:
            return code
    return 0


def _npm_script(name: str) -> Callable[[], int]:
    def step() -> int:
        require_node_modules()
        return run([npm(), "run", "--silent", name], cwd=TS_DIR)

    return step


def lint() -> int:
    py = require_venv()
    return sequence(
        lambda: run([py, "-m", "ruff", "check", "."]),
        lambda: run([py, "-m", "ruff", "format", "--check", "."]),
        lambda: run([py, ROOT / "scripts" / "check_limits.py"]),
        _npm_script("lint"),
        _npm_script("format:check"),
    )


def type_check() -> int:
    py = require_venv()
    return sequence(
        lambda: run([py, "-m", "mypy", "src", "tests", "../scripts"], cwd=PY_DIR),
        _npm_script("typecheck"),
    )


def _pytest(*args: str) -> int:
    return run([require_venv(), "-m", "pytest", "-q", *args], cwd=PY_DIR)


def unit_tests() -> int:
    return sequence(lambda: _pytest("-m", "not slow"), _npm_script("test"))


def test() -> int:
    return sequence(_pytest, _npm_script("test"))


def _python_coverage() -> int:
    code = _pytest(
        "--cov=indicmask",
        "--cov-branch",
        "--cov-report=term-missing",
        f"--cov-report=json:{COVERAGE_JSON.name}",
    )
    if code != 0:
        return code
    totals = json.loads(COVERAGE_JSON.read_text(encoding="utf-8"))["totals"]
    failures = gates.coverage_failures(totals)
    for failure in failures:
        print(f"coverage gate: {failure}")
    if not failures:
        print(
            f"coverage gate: lines {totals['covered_lines']}/{totals['num_statements']}, "
            f"branches {totals['covered_branches']}/{totals['num_branches']} - ok"
        )
    return 1 if failures else 0


def cov() -> int:
    return sequence(_python_coverage, _npm_script("coverage"))


def _online(host: str = "pypi.org") -> bool:
    try:
        with socket.create_connection((host, 443), timeout=3):
            return True
    except OSError:
        return False


def _bandit() -> int:
    py = require_venv()
    return sequence(
        lambda: run([py, "-m", "bandit", "-q", "-r", "src"], cwd=PY_DIR),
        lambda: run([py, "-m", "bandit", "-q", "-r", "-s", "B404,B603,B607", "scripts"]),
    )


_REDOS_MARKERS = ("Redos(", "Worst-case complexity", "Vulnerable regex", "Error finding ReDoS")


def redos_failed(output: str) -> bool:
    """regexploit always exits 0, so its verdict is read from the output."""
    return "Traceback" in output or any(marker in output for marker in _REDOS_MARKERS)


def redos_files() -> list[Path]:
    """Python files for the static ReDoS scan. Tests are left out: they hold
    deliberately unsafe patterns to prove that such patterns are rejected."""
    return [path for path in python_files() if (PY_DIR / "tests") not in path.parents]


def spec_patterns(spec_file: Path) -> list[str]:
    """Every regular expression written in the spec: recognizers, name words, digit shapes."""
    data = json.loads(spec_file.read_text(encoding="utf-8"))
    patterns = [entry["pattern"] for entry in data["recognizers"]]
    patterns += list(data.get("names", {}).get("words", {}).values())
    transcript = data.get("transcript")
    if transcript:
        patterns.append(transcript["digit_group"])
        patterns += [target["digits"] for target in transcript["targets"]]
    return patterns


def _regexploit(tool: str, args: list[str | Path], stdin: str | None = None) -> int:
    exe = VENV_DIR / (f"Scripts/{tool}.exe" if IS_WINDOWS else f"bin/{tool}")
    if not exe.is_file():
        raise TaskError("regexploit is not installed; run `make setup`")
    proc = capture([exe, *args], env=UTF8, stdin=stdin)
    output = proc.stdout + proc.stderr
    console_print(output.strip())
    if proc.returncode != 0 or redos_failed(output):
        print("redos: unsafe or unparsable regular expression found")
        return 1
    return 0


def _redos_scan() -> int:
    py = require_venv()
    version = capture([py, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
    if version.stdout.strip() != "3.12":
        print(f"redos: static check needs Python 3.12 (venv has {version.stdout.strip()}); skipped")
        return 0
    patterns = spec_patterns(ROOT / "spec" / "recognizers.json")
    return sequence(
        lambda: _regexploit("regexploit-py", list(redos_files())),
        lambda: _regexploit("regexploit", [], stdin="".join(f"{p}{NEWLINE}" for p in patterns)),
    )


def _dependency_audit() -> int:
    if not _online():
        print("audit: WARNING offline; skipping pip-audit and npm audit")
        return 0
    py = require_venv()
    require_node_modules()
    return sequence(
        lambda: run([py, "-m", "pip_audit", "--skip-editable", "--progress-spinner", "off"]),
        lambda: run([npm(), "audit", "--audit-level=low"], cwd=TS_DIR),
    )


def audit() -> int:
    return sequence(_bandit, _redos_scan, _dependency_audit)
