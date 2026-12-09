"""Pytest plugin that fails the run when any test is skipped or xfailed.

Skipped tests hide missing coverage, so a run that skips anything is a failed
run. Deselecting tests with ``-k`` or ``-m`` is not a skip and stays allowed.
"""

from __future__ import annotations

import pytest

PLUGIN_NAME = "indicmask-no-skip"


class NoSkipPlugin:
    """Collects skipped or xfailed items and turns them into a failed run."""

    def __init__(self) -> None:
        self.offenders: list[str] = []

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.skipped:
            self.offenders.append(f"{report.nodeid} (skipped during collection)")

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if hasattr(report, "wasxfail"):
            self.offenders.append(f"{report.nodeid} (xfail)")
        elif report.skipped:
            self.offenders.append(f"{report.nodeid} (skipped)")

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        passing = (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED)
        if self.offenders and exitstatus in passing:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        if not self.offenders:
            return
        terminalreporter.write_sep("=", "skipped tests are not allowed", red=True)
        for offender in self.offenders:
            terminalreporter.write_line(offender)


def pytest_configure(config: pytest.Config) -> None:
    if not config.pluginmanager.has_plugin(PLUGIN_NAME):
        config.pluginmanager.register(NoSkipPlugin(), PLUGIN_NAME)
