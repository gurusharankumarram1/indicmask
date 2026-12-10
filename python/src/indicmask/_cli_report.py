"""Report formats of `indicmask scan`: text, JSON and SARIF 2.1.0.

Every format is written while scanning, so memory does not grow with the
number of findings. A finding is shown with its position and a partial
preview (`XXXXX X3210`); the value itself is never written. Lines and
columns start at 1 and count Unicode code points; end columns point just
past the finding.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import BinaryIO, Protocol
from urllib.parse import quote

from . import __version__
from ._cli_files import STDIN, Problem
from ._cli_io import encode, printable
from .findings import Finding

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"


@dataclass(frozen=True)
class Hit:
    """A finding located in an input."""

    display: str
    line: int
    column: int
    end_line: int
    end_column: int
    finding: Finding
    preview: str
    fails: bool


class Report(Protocol):
    def hit(self, hit: Hit) -> None: ...

    def close(self, problems: Sequence[Problem]) -> None: ...


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


class TextReport:
    """`path:line:column: ENTITY score preview`, one finding per line."""

    def __init__(self, out: BinaryIO) -> None:
        self._out = out

    def hit(self, hit: Hit) -> None:
        f = hit.finding
        shown = printable(hit.display)
        line = f"{shown}:{hit.line}:{hit.column}: {f.entity} {f.score:.2f} {hit.preview}\n"
        self._out.write(encode(line))

    def close(self, problems: Sequence[Problem]) -> None:
        self._out.flush()


class JsonReport:
    """One JSON document: tool, version, findings and problems."""

    def __init__(self, out: BinaryIO) -> None:
        self._out = out
        self._first = True
        head = f'{{"tool": "indicmask", "version": {_dumps(__version__)}, "findings": ['
        out.write(encode(head))

    def hit(self, hit: Hit) -> None:
        f = hit.finding
        item = {
            "path": hit.display,
            "line": hit.line,
            "column": hit.column,
            "end_line": hit.end_line,
            "end_column": hit.end_column,
            "start": f.start,
            "end": f.end,
            "entity": f.entity,
            "score": f.score,
            "recognizer_id": f.recognizer_id,
            "reasons": list(f.reasons),
            "preview": hit.preview,
            "fails": hit.fails,
        }
        self._out.write(encode(("" if self._first else ", ") + _dumps(item)))
        self._first = False

    def close(self, problems: Sequence[Problem]) -> None:
        listed = [{"path": p.display, "reason": p.reason} for p in problems]
        self._out.write(encode(f'], "problems": {_dumps(listed)}}}\n'))
        self._out.flush()


def artifact_uri(display: str) -> str:
    """A SARIF artifact URI for a displayed path; standard input is 'stdin'."""
    if display == STDIN:
        return "stdin"
    path = PurePath(display)
    if path.is_absolute():
        return Path(display).as_uri()
    return quote(path.as_posix(), errors="surrogatepass")


class SarifReport:
    """A SARIF 2.1.0 log with one run, one rule per entity and one result per finding."""

    def __init__(self, out: BinaryIO, entities: Sequence[str]) -> None:
        self._out = out
        self._rules = {entity: index for index, entity in enumerate(entities)}
        self._first = True
        rules = [
            {
                "id": entity,
                "name": entity,
                "shortDescription": {"text": f"Personal data: {entity}"},
            }
            for entity in entities
        ]
        driver = {"name": "indicmask", "version": __version__, "rules": rules}
        head = (
            f'{{"$schema": {_dumps(SARIF_SCHEMA)}, "version": "2.1.0", "runs": [{{'
            f'"tool": {{"driver": {_dumps(driver)}}}, "columnKind": "unicodeCodePoints", '
            '"results": ['
        )
        out.write(encode(head))

    def hit(self, hit: Hit) -> None:
        f = hit.finding
        region = {
            "startLine": hit.line,
            "startColumn": hit.column,
            "endLine": hit.end_line,
            "endColumn": hit.end_column,
        }
        result = {
            "ruleId": f.entity,
            "ruleIndex": self._rules[f.entity],
            "level": "error" if hit.fails else "warning",
            "message": {"text": f"{f.entity} (score {f.score:.2f}): {hit.preview}"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": artifact_uri(hit.display)},
                        "region": region,
                    }
                }
            ],
        }
        self._out.write(encode(("" if self._first else ", ") + _dumps(result)))
        self._first = False

    def close(self, problems: Sequence[Problem]) -> None:
        notes = [
            {"level": "error", "message": {"text": f"{p.display}: {p.reason}"}} for p in problems
        ]
        invocation = {"executionSuccessful": not problems, "toolExecutionNotifications": notes}
        self._out.write(encode(f'], "invocations": [{_dumps(invocation)}]}}]}}\n'))
        self._out.flush()
