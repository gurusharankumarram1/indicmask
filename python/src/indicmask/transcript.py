"""Transcript mode: identifiers written as number words.

Text transcripts often spell numbers out: "nau aath saat ...", "double nine
triple four", "नौ आठ सात". Number words, multipliers (double, triple) and
digit groups next to each other form a run; one filler (a comma, a dash, "and",
"aur", "फिर") may sit between two tokens. A run longer than the cap is not
read at all, so input size cannot make a run expensive.

Ambiguous words ("do", "ek", "no", "sat", ...) are ordinary words too. They
count only inside a run of at least four number tokens; in a shorter run the
other tokens are read without them. In automatic mode a run must also hold a
few more tokens before it is read, and every run must contain a number word:
plain digit groups are left to the pattern recognizers.

When the digits of a run match a target of the spec (a mobile number, an
Aadhaar, a card or a PIN code) and pass its validator, the run is reported as
that entity, covering the original words.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from functools import cache
from typing import Literal, NamedTuple

from ._regex_check import Parser, check_pattern, width
from ._spec_sections import TranscriptRules, TranscriptTarget
from .context import Hit, default_index
from .recognizers import hoist_first_char
from .spec import NumberWords, load_spec
from .validators import VALIDATORS, Validator

Mode = Literal["auto", "on", "off"]
MODES: tuple[Mode, ...] = ("auto", "on", "off")
_GAP = 3  # spaces allowed on each side of a filler


class Token(NamedTuple):
    start: int
    end: int
    # "digit" (a number word), "group" (digits), "whole" (a complete number), "mul", "fill"
    kind: str
    digits: str
    times: int
    ambiguous: bool


class Spoken(NamedTuple):
    """A run whose digits are an entity."""

    target: TranscriptTarget
    start: int
    end: int


def _word_kinds(numbers: Sequence[NumberWords]) -> dict[str, tuple[str, str, int, bool]]:
    """Word -> (kind, digits, times, ambiguous); a digit beats a multiplier beats a filler."""
    ambiguous = frozenset().union(*(n.ambiguous for n in numbers))
    kinds: dict[str, tuple[str, str, int, bool]] = {}
    for n in numbers:
        for word in n.fillers:
            kinds.setdefault(word.lower(), ("fill", "", 0, False))
    for n in numbers:
        for word, times in n.multipliers.items():
            kinds[word.lower()] = ("mul", "", times, word in ambiguous)
    for n in numbers:
        for word, digit in n.digits.items():
            kinds[word.lower()] = ("digit", digit, 0, word in ambiguous)
    return kinds


class TranscriptReader:
    """Reads runs of number words and digit groups out of a scanned text."""

    __slots__ = (
        "_groups", "_kinds", "_mark_gap", "_rules", "_space_gap", "_targets", "max_span",
    )  # fmt: skip

    def __init__(self, rules: TranscriptRules, numbers: Sequence[NumberWords]) -> None:
        self._rules = rules
        self._kinds = _word_kinds(numbers)
        for pattern in (rules.digit_group, *(t.digits for t in rules.targets)):
            check_pattern(pattern)
        groups = f"(?<![0-9A-Za-z]){rules.digit_group}(?![0-9A-Za-z])"
        self._groups = re.compile(hoist_first_char(groups))
        marks = "".join(re.escape(mark) for mark in rules.filler_marks)
        self._space_gap = re.compile(f" {{0,{_GAP}}}")
        self._mark_gap = re.compile(f" {{0,{_GAP}}}(?:[{marks}] {{0,{_GAP}}})?")
        self._targets: list[tuple[TranscriptTarget, re.Pattern[str], Validator | None]] = [
            (t, re.compile(t.digits), VALIDATORS[t.validator] if t.validator else None)
            for t in rules.targets
        ]
        words = [w for n in numbers for w in (*n.digits, *n.multipliers, *n.fillers)]
        longest = max([width(Parser(rules.digit_group).parse())[1], *map(len, words)])
        self.max_span = rules.max_tokens * (longest + 2 * _GAP + longest + 1)

    def _tokens(self, text: str, hits: Iterable[Hit]) -> list[Token]:
        kinds = self._kinds
        words = [Token(h.start, h.end, *kinds[h.word]) for h in hits if h.word in kinds]
        numbers = [t for t in words if t.kind in ("digit", "mul")]
        starts = {t.start: t for t in words}
        ends = {t.end: t for t in words}
        # One number word alone stands for at most one digit, too few for any
        # target, so the full read is needed only when some word has a neighbor.
        if not any(self._has_neighbor(text, t, starts, ends) for t in numbers):
            return []
        groups = [
            Token(m.start(), m.end(), "whole" if self._complete(m.group()) else "group",
                  m.group(), 0, False)
            for m in self._groups.finditer(text)
        ]  # fmt: skip
        return sorted(words + groups)

    def _complete(self, digits: str) -> bool:
        """Whether a digit group alone is a valid number of a target that has a validator."""
        return any(
            check is not None and regex.fullmatch(digits) is not None and check(digits)
            for _, regex, check in self._targets
        )

    def _has_neighbor(
        self, text: str, word: Token, starts: dict[int, Token], ends: dict[int, Token]
    ) -> bool:
        """Whether a number token may sit right before or after `word` (never misses one)."""
        gap = self._mark_gap.match(text, word.end)
        right = gap.end() if gap else word.end
        after = starts.get(right)
        if after is not None and after.kind == "fill":
            after = starts.get(_skip_spaces(text, after.end, 1))
        if (after is not None and after.kind != "fill") or _digit_at(text, right):
            return True
        left = _skip_spaces(text, word.start, -1)
        if left and text[left - 1] in self._rules.filler_marks:
            left = _skip_spaces(text, left - 1, -1)
        before = ends.get(left)
        if before is not None and before.kind == "fill":
            before = ends.get(_skip_spaces(text, before.start, -1))
        return (before is not None and before.kind != "fill") or _digit_at(text, left - 1)

    def _raw_runs(self, text: str, tokens: list[Token]) -> Iterator[list[Token]]:
        current: list[Token] = []
        filler: Token | None = None
        for token in tokens:
            if token.kind == "whole":  # a complete number on its own: a boundary
                if current:
                    yield current
                current, filler = [], None
                continue
            if token.kind == "fill":
                joins = current and filler is None
                if joins and self._space_gap.fullmatch(text, current[-1].end, token.start):
                    filler = token
                    continue
                if current:
                    yield current
                current, filler = [], None
                continue
            if current:
                gap = self._space_gap if filler else self._mark_gap
                if gap.fullmatch(text, (filler or current[-1]).end, token.start):
                    current.append(token)
                    filler = None
                    continue
                yield current
            current, filler = [token], None
        if current:
            yield current

    def _unambiguous(self, run: list[Token]) -> list[list[Token]]:
        """A short run without its ambiguous words, split where they were."""
        if len(run) >= self._rules.ambiguous_min_tokens:
            return [run]
        parts: list[list[Token]] = [[]]
        for token in run:
            if token.ambiguous:
                parts.append([])
            else:
                parts[-1].append(token)
        return [part for part in parts if part]

    def runs(self, text: str, hits: Iterable[Hit], mode: Mode) -> list[list[Token]]:
        """Runs that the mode reads, in text order."""
        if mode == "off":
            return []
        least = 1 if mode == "on" else self._rules.min_tokens_auto
        found: list[list[Token]] = []
        for run in self._raw_runs(text, self._tokens(text, hits)):
            if len(run) > self._rules.max_tokens:
                continue
            found += [
                part
                for part in self._unambiguous(run)
                if len(part) >= least and any(t.kind != "group" for t in part)
            ]
        return found

    @staticmethod
    def digits(run: Sequence[Token]) -> str | None:
        """The digits a run stands for, or None when a multiplier is misplaced."""
        out: list[str] = []
        times = 0
        for token in run:
            if token.kind == "mul":
                if times:
                    return None
                times = token.times
            elif times:
                if len(token.digits) != 1:
                    return None
                out.append(token.digits * times)
                times = 0
            else:
                out.append(token.digits)
        return None if times else "".join(out)

    def find(
        self, text: str, hits: Iterable[Hit], mode: Mode, entities: Collection[str]
    ) -> list[Spoken]:
        """Runs whose digits are one of the wanted entities."""
        found: list[Spoken] = []
        for run in self.runs(text, hits, mode):
            for part in _variants(run):
                matches = self._match(part, entities)
                if matches:
                    found += matches
                    break
        return found

    def _match(self, run: Sequence[Token], entities: Collection[str]) -> list[Spoken]:
        digits = self.digits(run)
        if digits is None:
            return []
        return [
            Spoken(target, run[0].start, run[-1].end)
            for target, regex, check in self._targets
            if target.entity in entities
            and regex.fullmatch(digits)
            and (check is None or check(digits))
        ]


def _skip_spaces(text: str, pos: int, step: int) -> int:
    """`pos` moved over up to _GAP spaces forwards (step 1) or backwards (step -1)."""
    for _ in range(_GAP):
        nxt = pos if step > 0 else pos - 1
        if not 0 <= nxt < len(text) or text[nxt] != " ":
            break
        pos += step
    return pos


def _digit_at(text: str, pos: int) -> bool:
    return 0 <= pos < len(text) and "0" <= text[pos] <= "9"


def _variants(run: list[Token]) -> Iterator[list[Token]]:
    """The run, then the run without ambiguous words at its edges."""
    yield run
    start, end = 0, len(run)
    while start < end and run[start].ambiguous:
        start += 1
    while end > start and run[end - 1].ambiguous:
        end -= 1
    if 0 < end - start < len(run):
        if start:
            yield run[start:]
        if end < len(run):
            yield run[:end]
        if start and end < len(run):
            yield run[start:end]


@cache
def default_reader() -> TranscriptReader:
    """The reader of the packaged spec, built once per process."""
    spec = load_spec()
    return TranscriptReader(spec.transcript, spec.numbers)


def spoken_digits(text: str) -> str | None:
    """The digits of the first run of number words in normalized `text`, if any."""
    reader = default_reader()
    for run in reader.runs(text, default_index().scan(text).items(), "on"):
        return reader.digits(run)
    return None
