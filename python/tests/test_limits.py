"""Code-size limits: files at most 400 lines, functions at most 50 lines."""

from __future__ import annotations

from pathlib import Path

import check_limits
import pytest


def _function(name: str, body_lines: int, indent: str = "") -> str:
    body = "".join(f"{indent}    x{i} = {i}\n" for i in range(body_lines))
    return f"{indent}def {name}():\n{body}"


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "mod.py"
    path.write_text(text, encoding="utf-8")
    return path


def test_small_file_has_no_violations(tmp_path: Path) -> None:
    assert check_limits.file_violations(_write(tmp_path, _function("f", 3))) == []


def test_file_of_400_lines_is_allowed(tmp_path: Path) -> None:
    assert check_limits.file_violations(_write(tmp_path, "x = 1\n" * 400)) == []


def test_file_over_400_lines_is_flagged(tmp_path: Path) -> None:
    violations = check_limits.file_violations(_write(tmp_path, "x = 1\n" * 401))
    assert [v.kind for v in violations] == ["file"]
    assert violations[0].line == 1


def test_function_of_50_lines_is_allowed(tmp_path: Path) -> None:
    assert check_limits.file_violations(_write(tmp_path, _function("f", 49))) == []


def test_function_over_50_lines_is_flagged(tmp_path: Path) -> None:
    text = "import os\n\n" + _function("too_long", 50)
    violations = check_limits.file_violations(_write(tmp_path, text))
    assert len(violations) == 1
    assert violations[0].kind == "function"
    assert violations[0].line == 3
    assert "too_long" in violations[0].message


@pytest.mark.parametrize(
    "text",
    [
        "class C:\n" + _function("method", 50, indent="    "),
        "async " + _function("coro", 50),
        "def outer():\n" + _function("inner", 50, indent="    "),
    ],
)
def test_methods_async_and_nested_functions_are_checked(tmp_path: Path, text: str) -> None:
    kinds = [v.kind for v in check_limits.file_violations(_write(tmp_path, text))]
    assert "function" in kinds


def test_decorators_count_towards_function_length(tmp_path: Path) -> None:
    text = "import functools\n\n@functools.cache\n" + _function("f", 49)
    violations = check_limits.file_violations(_write(tmp_path, text))
    assert [v.kind for v in violations] == ["function"]


def test_main_reports_and_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = _write(tmp_path, _function("too_long", 60))
    assert check_limits.main([str(bad)]) == 1
    assert "too_long" in capsys.readouterr().out


def test_main_passes_on_clean_tree(tmp_path: Path) -> None:
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    assert check_limits.main([str(tmp_path)]) == 0


def test_repository_python_code_is_within_limits() -> None:
    assert check_limits.main([]) == 0
