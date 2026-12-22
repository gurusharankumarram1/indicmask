"""The task runner: every make target exists and forwards to scripts/tasks.py."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys

import pytest
import tasks
from devtasks import quality
from devtasks.env import TaskError, console_print
from helpers import REPO_ROOT, SCRIPTS_DIR

REQUIRED = {
    "quick", "setup", "fmt", "lint", "type", "test", "cov", "audit",
    "docs", "docs-site", "sync-spec", "build", "smoke", "check", "benchmark",
}  # fmt: skip


def _run_tasks(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "tasks.py"), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _makefile_targets() -> set[str]:
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    match = re.search(r"^TARGETS\s*:=\s*(.+)$", text, flags=re.MULTILINE)
    assert match, "Makefile must declare TARGETS := ..."
    return set(match.group(1).split())


def test_registry_has_exactly_the_required_targets() -> None:
    assert set(tasks.TARGETS) == REQUIRED


def test_makefile_declares_every_target() -> None:
    assert _makefile_targets() == REQUIRED


def test_makefile_only_forwards_to_task_runner() -> None:
    text = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    recipes = [line.strip() for line in text.splitlines() if line.startswith("\t")]
    assert recipes == ["$(PYTHON) scripts/tasks.py $@"]


def test_check_excludes_benchmark_and_non_validation_tasks() -> None:
    expected = REQUIRED - {"fmt", "quick", "setup", "check", "benchmark"}
    assert set(tasks.CHECK_STEPS) == expected
    assert len(tasks.CHECK_STEPS) == len(expected)


def test_quick_is_lint_type_and_unit_tests() -> None:
    assert tasks.QUICK_STEPS == ("lint", "type", "unit-tests")


def test_list_prints_every_target() -> None:
    proc = _run_tasks("--list")
    assert proc.returncode == 0
    assert set(proc.stdout.split()) == REQUIRED


@pytest.mark.parametrize("args", [(), ("no-such-target",), ("lint", "extra")])
def test_bad_usage_exits_with_code_2(args: tuple[str, ...]) -> None:
    proc = _run_tasks(*args)
    assert proc.returncode == 2
    assert "usage" in proc.stderr.lower()


def test_run_sequence_stops_at_first_failure() -> None:
    calls: list[str] = []

    def make(name: str, code: int) -> tasks.Target:
        def target() -> int:
            calls.append(name)
            return code

        return target

    registry = {"a": make("a", 0), "b": make("b", 3), "c": make("c", 0)}
    assert tasks.run_sequence(("a", "b", "c"), registry) == 3
    assert calls == ["a", "b"]


def test_run_sequence_returns_zero_when_all_pass() -> None:
    registry: dict[str, tasks.Target] = {"a": lambda: 0, "b": lambda: 0}
    assert tasks.run_sequence(("a", "b"), registry) == 0


def test_task_error_is_reported_without_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> int:
        raise TaskError("python/.venv is missing; run setup first")

    monkeypatch.setitem(tasks.TARGETS, "lint", boom)
    assert tasks.main(["lint"]) == 2


def test_dependency_audit_warns_and_continues_when_offline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(quality, "_online", lambda: False)
    assert quality._dependency_audit() == 0
    assert "WARNING offline" in capsys.readouterr().out


def test_online_probe_reports_unreachable_host() -> None:
    assert quality._online("host.invalid") is False


def test_spec_patterns_lists_every_recognizer_pattern() -> None:
    data = json.loads((REPO_ROOT / "spec" / "recognizers.json").read_text(encoding="utf-8"))
    patterns = quality.spec_patterns(REPO_ROOT / "spec" / "recognizers.json")
    recognizers = patterns[: len(data["recognizers"])]
    assert len(recognizers) >= 19
    assert all(p.startswith("(?<!") for p in recognizers)


def test_spec_patterns_include_name_and_transcript_patterns() -> None:
    data = json.loads((REPO_ROOT / "spec" / "recognizers.json").read_text(encoding="utf-8"))
    patterns = quality.spec_patterns(REPO_ROOT / "spec" / "recognizers.json")
    assert set(data["names"]["words"].values()) <= set(patterns)
    assert data["transcript"]["digit_group"] in patterns
    assert {t["digits"] for t in data["transcript"]["targets"]} <= set(patterns)


@pytest.mark.parametrize(
    ("output", "failed"),
    [
        ("", False),
        ("Processed 18 regexes", False),
        ("Redos(starriness=11, ...)\nWorst-case complexity: 11", True),
        ("Vulnerable regex in x.py", True),
        ("Error finding ReDoS: bad", True),
        ("Traceback (most recent call last):", True),
    ],
)
def test_redos_output_is_judged_by_its_markers(output: str, failed: bool) -> None:
    assert quality.redos_failed(output) is failed


def test_console_print_survives_a_narrow_console_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="cp1252", newline=chr(10))
    monkeypatch.setattr(sys, "stdout", stream)
    console_print("pattern मई ok")
    stream.flush()
    assert buffer.getvalue() == b"pattern ?? ok\n"


def test_redos_scan_covers_shipped_code_and_tooling_but_not_test_samples() -> None:
    files = quality.redos_files()
    assert any(f.name == "normalize.py" for f in files)
    assert any(f.name == "tasks.py" for f in files)
    assert not any("tests" in f.parts for f in files)
