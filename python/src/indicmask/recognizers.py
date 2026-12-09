"""Pattern recognizers: the spec's built-in ones and custom ones.

Built-in recognizers are compiled once per process. Each declares a trigger;
when the trigger is absent from a text (no digit, no '@', no run of capital
letters) the recognizer is skipped without running its pattern.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache

from ._regex_ast import Atom, Group, Parser
from ._regex_check import (
    check_pattern,
    lookahead_width,
    pattern_alphabet,
    required_count,
    width,
)
from .errors import ConfigurationError, SpecValidationError
from .findings import RawFinding
from .spec import RecognizerSpec, load_spec
from .validators import VALIDATORS, Validator

ENTITY_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,31}")
TRIGGERS = {
    "digits": re.compile(r"[0-9]"),
    "at_sign": re.compile(r"@"),
    "upper_run": re.compile(r"[A-Z]{3}"),
}
_FLAGS = {"IGNORECASE": re.IGNORECASE}
# Every match of a built-in recognizer contains a digit or an '@' and is at most
# `max_len` long, so only windows around those anchors need to be scanned. When
# a pattern cannot consume a space, its window also stops at the nearest spaces.
ANCHORS = {"digit": "0123456789", "at": "@"}
_ANCHOR_RUNS = {"digit": re.compile(r"[0-9]{1,1000}"), "at": re.compile(r"@")}

Window = tuple[int, int, int]
# Windows pay off only when anchors are sparse. In digit-dense text such as
# logs (timestamps, ids, counters) the per-window work costs more than one
# scan of the whole text, which finds exactly the same matches.
DENSE_RUNS_PER_CHAR = 1 / 50


def _add(windows: list[Window], start: int, end: int, count: int) -> None:
    if windows and start <= windows[-1][1]:
        previous = windows[-1]
        windows[-1] = (previous[0], max(previous[1], end), previous[2] + count)
    else:
        windows.append((start, end, count))


def scan_windows(text: str, anchor: str, margin: int) -> dict[bool, list[Window]]:
    """Both kinds of scan window, from one pass over the anchors.

    Key False: windows reaching `margin` around each anchor run, merged.
    Key True: the space-free tokens holding an anchor, for patterns that
    cannot match a space. Each window is (start, end, anchor count).
    """
    spaced: list[Window] = []
    spaceless: list[Window] = []
    size = len(text)
    for match in _ANCHOR_RUNS[anchor].finditer(text):
        first, last = match.span()
        count = last - first
        _add(spaced, max(0, first - margin), min(size, last + margin), count)
        token_end = text.find(" ", last)
        _add(
            spaceless, text.rfind(" ", 0, first) + 1, size if token_end == -1 else token_end, count
        )
    return {False: spaced, True: spaceless}


def dense_anchors(text: str, anchor: str) -> bool:
    """Whether `text` holds so many anchor runs that scanning it whole is cheaper."""
    runs = len(_ANCHOR_RUNS[anchor].findall(text))
    return runs > 0 and runs >= len(text) * DENSE_RUNS_PER_CHAR


def anchor_windows(text: str, anchor: str, margin: int, spaceless: bool) -> list[Window]:
    """One kind of scan window; see scan_windows."""
    return scan_windows(text, anchor, margin)[spaceless]


def hoist_first_char(pattern: str) -> str:
    """Rewrite `(?<![X])C{n,m}...` as the equivalent `C(?<![X]C)C{n-1,m-1}...`.

    Python's regex engine can skip quickly to positions where a match may start
    only when the pattern begins with a character class. The spec keeps the
    readable form; this rewrite is a Python-side speed-up with the same matches.
    """
    if not pattern.startswith("(?<!"):
        return pattern
    parser = Parser(pattern)
    behind = parser.atom()
    behind_end = parser.i
    first = parser.atom() if parser.i < len(pattern) else None
    if not (isinstance(behind, Group) and isinstance(behind.body, Atom)):
        return pattern
    if not isinstance(first, Atom):
        return pattern
    atom = pattern[behind_end : parser.i]
    quantifier_start = parser.i
    bounds = parser.quantifier()
    if bounds is not None and (bounds[0] < 1 or parser.peek() == "?"):
        return pattern
    remainder = ""
    if bounds is not None and bounds[1] > 1:
        low, high = bounds[0] - 1, bounds[1] - 1
        has_range = "," in pattern[quantifier_start : parser.i]
        remainder = f"{atom}{{{low},{high}}}" if has_range else f"{atom}{{{low}}}"
    guard = f"(?<!{pattern[4 : behind_end - 1]}{atom})"
    return atom + guard + remainder + pattern[parser.i :]


def _flags(names: Sequence[str]) -> re.RegexFlag:
    value = re.RegexFlag(0)
    for name in names:
        value |= _FLAGS[name]
    return value


@dataclass(frozen=True)
class CompiledRecognizer:
    """A spec recognizer with its pattern compiled and validator resolved."""

    spec: RecognizerSpec
    regex: re.Pattern[str]
    validator: Validator | None
    reasons: tuple[str, ...]
    order: int
    anchor: str
    min_anchor: int
    spaceless: bool
    lookahead: int
    min_width: int

    def _collect(
        self, text: str, matches: Iterator[re.Match[str]], limit: int, found: list[tuple[int, int]]
    ) -> None:
        validator, group = self.validator, self.spec.group
        for match in matches:
            if match.start() >= limit:
                break
            start, end = match.span(group)
            if start != end and (validator is None or validator(text[start:end])):
                found.append((start, end))

    def find(self, text: str) -> list[tuple[int, int]]:
        """Validated (start, end) spans in normalized text, scanning all of it."""
        found: list[tuple[int, int]] = []
        self._collect(text, self.regex.finditer(text), len(text), found)
        return found

    def find_in(self, text: str, windows: list[Window]) -> list[tuple[int, int]]:
        """Same as find, scanning only windows that hold enough anchors.

        The scan may read `lookahead` characters past a window, as the pattern's
        lookaheads do, but no match may start there.
        """
        found: list[tuple[int, int]] = []
        size = len(text)
        for start, end, count in windows:
            if count >= self.min_anchor and end - start >= self.min_width:
                matches = self.regex.finditer(text, start, min(size, end + self.lookahead))
                self._collect(text, matches, end, found)
        return found


def compile_recognizer(spec: RecognizerSpec, order: int) -> CompiledRecognizer:
    ignore_case = "IGNORECASE" in spec.flags
    check_pattern(spec.pattern, ignore_case=ignore_case)
    reasons: tuple[str, ...] = (f"recognizer:{spec.id}",)
    validator = None
    if spec.validator is not None:
        if spec.validator not in VALIDATORS:
            raise SpecValidationError(f"recognizer {spec.id!r}: unknown validator")
        validator = VALIDATORS[spec.validator]
        reasons += (f"validator:{spec.validator}",)
    regex = re.compile(hoist_first_char(spec.pattern), _flags(spec.flags))
    alphabet = pattern_alphabet(spec.pattern, ignore_case=ignore_case)
    if alphabet is None:
        raise SpecValidationError(f"recognizer {spec.id!r}: use positive character classes")
    spaceless = not alphabet.contains(ord(" "))
    for anchor, chars in ANCHORS.items():
        count = required_count(spec.pattern, chars)
        if count:
            return CompiledRecognizer(
                spec, regex, validator, reasons, order, anchor, count, spaceless,
                lookahead_width(spec.pattern), width(Parser(spec.pattern).parse())[0],
            )  # fmt: skip
    raise SpecValidationError(f"recognizer {spec.id!r}: every match must hold a digit or '@'")


@cache
def builtin_recognizers() -> tuple[CompiledRecognizer, ...]:
    """Every recognizer from the packaged spec, compiled once."""
    return tuple(compile_recognizer(s, i) for i, s in enumerate(load_spec().recognizers))


class PatternRecognizer:
    """A custom regex recognizer, usable as a plugin.

    The pattern must pass the same safety checks as the built-in ones, or
    UnsafePatternError is raised. It runs on normalized text, so Indic digits
    arrive as ASCII digits.
    """

    __slots__ = ("_entity", "_regex", "_score", "entities", "name")

    def __init__(
        self,
        name: str,
        entity: str,
        pattern: str,
        *,
        score: float = 0.6,
        flags: Sequence[str] = (),
    ) -> None:
        if not isinstance(name, str) or not name:
            raise ConfigurationError("custom recognizer name must be a non-empty string")
        if not isinstance(entity, str) or not ENTITY_NAME.fullmatch(entity):
            raise ConfigurationError("custom recognizer entity must look like PHONE or EMPLOYEE_ID")
        if not isinstance(score, int | float) or not 0.0 <= score <= 1.0:
            raise ConfigurationError("custom recognizer score must be between 0 and 1")
        if not set(flags) <= set(_FLAGS):
            raise ConfigurationError("custom recognizer flag must be IGNORECASE")
        check_pattern(pattern, ignore_case="IGNORECASE" in flags)
        self.name = name
        self.entities = (entity,)
        self._entity = entity
        self._score = float(score)
        self._regex = re.compile(pattern, _flags(flags))

    def __repr__(self) -> str:
        return f"PatternRecognizer(name={self.name!r}, entity={self._entity!r})"

    def analyze(self, normalized_text: str) -> Iterator[RawFinding]:
        for match in self._regex.finditer(normalized_text):
            if match.end() > match.start():
                yield RawFinding(
                    self._entity, match.start(), match.end(), self._score, ("pattern",)
                )
