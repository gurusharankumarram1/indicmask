"""The no-skip plugin must fail any run that skips or xfails a test."""

from __future__ import annotations

import pytest

PLUGIN_ARGS = ("-p", "_no_skip")


def test_clean_run_passes(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_ok="def test_ok():\n    assert True\n")
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.OK


def test_skip_marker_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_skip=(
            "import pytest\n\n"
            "@pytest.mark.skip(reason='later')\n"
            "def test_a():\n    pass\n\n"
            "def test_b():\n    pass\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*skipped tests are not allowed*", "*test_skip.py::test_a*"])


def test_skip_inside_test_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(test_inner="import pytest\n\ndef test_a():\n    pytest.skip('no')\n")
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_skipif_true_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_cond=(
            "import pytest\n\n@pytest.mark.skipif(True, reason='x')\ndef test_a():\n    pass\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_module_level_skip_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_mod=(
            "import pytest\n\n"
            "pytest.skip('whole module', allow_module_level=True)\n\n"
            "def test_a():\n    pass\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    result.stdout.fnmatch_lines(["*skipped tests are not allowed*"])


def test_importorskip_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_imp=(
            "import pytest\n\n"
            "pytest.importorskip('module_that_does_not_exist_xyz')\n\n"
            "def test_a():\n    pass\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_xfail_fails_run(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_xf=(
            "import pytest\n\n@pytest.mark.xfail(reason='known')\ndef test_a():\n    assert False\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_real_failure_keeps_failed_status(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_mixed=(
            "import pytest\n\n"
            "@pytest.mark.skip\ndef test_a():\n    pass\n\n"
            "def test_b():\n    assert False\n"
        )
    )
    result = pytester.runpytest(*PLUGIN_ARGS)
    assert result.ret == pytest.ExitCode.TESTS_FAILED


def test_deselected_tests_are_not_offenders(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_sel="def test_keep():\n    pass\n\ndef test_drop():\n    pass\n",
    )
    result = pytester.runpytest(*PLUGIN_ARGS, "-k", "keep")
    assert result.ret == pytest.ExitCode.OK
