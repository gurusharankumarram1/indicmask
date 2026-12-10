"""`indicmask scan`: find personal data in files, folders or standard input."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path
from typing import BinaryIO, NamedTuple, TextIO

from ._allowlist import ALLOWLIST_FILE, Allowlist, allowlist_text, parse_allowlist
from ._cli_files import Problem, Target, scan_targets
from ._cli_io import decoded_blocks, printable
from ._cli_report import Hit, JsonReport, Report, SarifReport, TextReport
from ._keys import KEY_ENV, resolve_secret
from .analyzer import Analyzer
from .errors import ConfigurationError
from .masking import SPOKEN, partial


class Lines:
    """Line and column of increasing positions in a streamed text."""

    __slots__ = ("line", "line_start", "position")

    def __init__(self) -> None:
        self.position, self.line, self.line_start = 0, 1, 0

    def locate(self, buffer: str, buffer_start: int, position: int) -> tuple[int, int]:
        """(line, column) of `position`; positions must not decrease."""
        segment = buffer[self.position - buffer_start : position - buffer_start]
        newlines = segment.count("\n")
        if newlines:
            self.line += newlines
            self.line_start = self.position + segment.rfind("\n") + 1
        self.position = position
        return self.line, position - self.line_start + 1


def _end(line: int, column: int, value: str) -> tuple[int, int]:
    if "\n" not in value:
        return line, column + len(value)
    return line + value.count("\n"), len(value) - value.rfind("\n")


def hits(
    analyzer: Analyzer,
    blocks: Iterable[str],
    display: str,
    fail_on: Collection[str] | None,
    allowlist: Allowlist | None,
) -> Iterator[Hit]:
    """The findings of one input, located and previewed, without allowed values."""
    lines = Lines()
    for zone in analyzer._zones(blocks):
        buffer, start = zone.buffer, zone.buffer_start
        for finding in zone.findings:
            value = buffer[finding.start - start : finding.end - start]
            spoken = SPOKEN in finding.reasons
            if allowlist is not None and allowlist.allows(finding.entity, value, spoken=spoken):
                continue
            line, column = lines.locate(buffer, start, finding.start)
            end_line, end_column = _end(line, column, value)
            fails = fail_on is None or finding.entity in fail_on
            preview = partial(finding.entity, value, spoken=spoken)
            yield Hit(display, line, column, end_line, end_column, finding, preview, fails)
        lines.locate(buffer, start, zone.end)


def load_allowlist(folder: Path, variable: str | None = None) -> Allowlist | None:
    """The allowlist in `folder`, keyed by the secret in `variable` (default INDICMASK_SECRET)."""
    text = allowlist_text(folder)
    if text is None:
        return None
    variable = variable or KEY_ENV
    secret = os.environ.get(variable)
    if not secret:
        raise ConfigurationError(f"{ALLOWLIST_FILE} needs the key in {variable}")
    return parse_allowlist(text, resolve_secret(secret))


def make_report(kind: str, out: BinaryIO, entities: list[str]) -> Report:
    if kind == "json":
        return JsonReport(out)
    if kind == "sarif":
        return SarifReport(out, entities)
    return TextReport(out)


@contextlib.contextmanager
def opened(target: Target, stdin: BinaryIO) -> Iterator[BinaryIO]:
    if target.path is None:
        yield stdin
        return
    with open(target.path, "rb") as handle:
        yield handle


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


class ScanOptions(NamedTuple):
    """What `scan` reads and reports, besides the analyzer settings."""

    paths: list[str]
    kind: str
    fail_on: Collection[str] | None
    secret_env: str | None
    max_bytes: int
    use_gitignore: bool = True


def run_scan(
    analyzer: Analyzer, options: ScanOptions, stdin: BinaryIO, stdout: BinaryIO, stderr: TextIO
) -> int:
    """Scan the given paths; return the exit code (0, 1 or 3)."""
    paths, kind, fail_on = options.paths, options.kind, options.fail_on
    allowlist = load_allowlist(Path.cwd(), options.secret_env)
    report = make_report(kind, stdout, analyzer.supported_entities)
    problems: list[Problem] = []
    found = inputs = 0
    failing = False

    def problem(item: Problem) -> None:
        problems.append(item)
        stderr.write(f"indicmask: {printable(item.display)}: {item.reason}\n")

    for target in scan_targets(paths, options.max_bytes, options.use_gitignore):
        if isinstance(target, Problem):
            problem(target)
            continue
        inputs += 1
        try:
            with opened(target, stdin) as stream:
                blocks = decoded_blocks(stream, detect_bom=True)
                for hit in hits(analyzer, blocks, target.display, fail_on,
                                allowlist):  # fmt: skip
                    report.hit(hit)
                    found += 1
                    failing |= hit.fails
        except OSError:
            problem(Problem(target.path, target.display, "cannot be read"))
    report.close(problems)
    stderr.write(f"indicmask: {_plural(found, 'finding')} in {_plural(inputs, 'input')}\n")
    if problems:
        return 3
    return 1 if failing else 0
