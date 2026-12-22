"""Text normalization with an exact map back to the original offsets.

Detection runs on normalized text; every finding is mapped back to the exact
span of the original text. Steps:

1. Always: digits of nine Indic scripts and full-width digits become ASCII,
   Unicode spaces become plain spaces (one character for one character).
2. Always: invisible format characters (zero-width characters, soft hyphens,
   direction marks, variation selectors) are removed when they sit next to a digit and
   the other side is a digit or a digit separator. Elsewhere they are kept,
   because they are valid inside Indic words.
3. `paranoid`: in mostly-digit runs, look-alike letters become digits.
4. `balanced` and `paranoid`: separators inside a digit run that uses one
   repeated separator are removed when the digit count fits an identifier.

Only steps 2 and 4 remove characters, so the offset map only has to record
removals.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Literal, get_args

from .errors import ConfigurationError

Profile = Literal["strict", "balanced", "paranoid"]
PROFILES: tuple[Profile, ...] = get_args(Profile)

_DIGIT_ZEROS = (0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66, 0xFF10)
_DIGIT_CHARS = "".join(chr(zero + i) for zero in _DIGIT_ZEROS for i in range(10))
_SPACE_CHARS = "\u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u202f\u205f\u3000"
_TRANSLATE = {ord(ch): str(i % 10) for i, ch in enumerate(_DIGIT_CHARS)} | {
    ord(ch): " " for ch in _SPACE_CHARS
}
_TRANSLATABLE = re.compile(f"[{_DIGIT_CHARS}{_SPACE_CHARS}]")
_TRANSLATED_RUNS = (
    (re.compile(f"[{_DIGIT_CHARS}]{{1,1000}}"), "digits"),
    (re.compile(f"[{_SPACE_CHARS}]{{1,1000}}"), "spaces"),
)
_ZW = "\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufe00-\ufe0f\ufeff"
_ZW_NEAR_DIGITS = re.compile(
    f"(?<=[0-9])[{_ZW}]{{1,1000}}(?=[0-9 ./_-])|(?<=[ ./_-])[{_ZW}]{{1,1000}}(?=[0-9])"
)
_HAS_DIGIT = re.compile(r"[0-9]")

HOMOGLYPHS = {"O": "0", "o": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8"}
_HOMOGLYPH_TABLE = str.maketrans(HOMOGLYPHS)
_GLYPH_CLASS = "0-9OoIlSB|"
# Up to two separator characters between digits: ASCII punctuation and blanks,
# except '|', which is read as a look-alike of 1.
_SEP_CLASS = r" \t!-/:-@\[-`{~"
# Maximal runs of at least 6 digits and look-alikes. Separators and run characters do not
# overlap, so the greedy match never backtracks; boundaries are checked after.
_GLYPH_RUN = re.compile(f"[{_GLYPH_CLASS}](?:[{_SEP_CLASS}]{{0,2}}[{_GLYPH_CLASS}]){{5,999}}")
_GLYPH_RUN_CHARS = range(6, 81)
_ALNUM_ASCII = re.compile(r"[A-Za-z0-9]")
_GLYPH_GROUP = re.compile(f"[{_GLYPH_CLASS}]{{1,80}}")
_MIN_DIGIT_SHARE = 0.7

_BALANCED_RUN = re.compile(
    r"(?<![0-9A-Za-z])(?<![0-9][ ./_])[0-9]{1,5}(?:[ ./_][0-9]{1,5}){1,18}"
    r"(?![0-9A-Za-z]|[ ./_][0-9])"
)
_PARANOID_RUN = re.compile(
    f"(?<![0-9A-Za-z])(?<![0-9][{_SEP_CLASS}])(?<![0-9][{_SEP_CLASS}][{_SEP_CLASS}])"
    f"[0-9]{{1,19}}(?:[{_SEP_CLASS}]{{1,2}}[0-9]{{1,19}}){{1,39}}"
    f"(?![0-9A-Za-z]|[{_SEP_CLASS}]{{1,2}}[0-9])"
)
_GROUPS = re.compile(r"[0-9]+|[^0-9]+")
_ID_LENGTHS = frozenset(range(9, 20))
_SPACED_LENGTHS = _ID_LENGTHS | {6}

Edit = tuple[int, int, str]


@dataclass(frozen=True)
class OffsetMap:
    """Maps indices of normalized text to indices of the original text."""

    _points: tuple[int, ...] = ()
    _shifts: tuple[int, ...] = ()

    @classmethod
    def identity(cls) -> OffsetMap:
        return cls()

    @classmethod
    def from_removed(cls, removed: Iterable[tuple[int, int]]) -> OffsetMap:
        """Build the map from sorted, non-overlapping removed original ranges."""
        points: list[int] = []
        shifts: list[int] = []
        total = 0
        for start, end in removed:
            total += end - start
            points.append(end - total)
            shifts.append(total)
        return cls(tuple(points), tuple(shifts))

    def to_original(self, index: int) -> int:
        k = bisect_right(self._points, index) - 1
        return index + self._shifts[k] if k >= 0 else index

    def span_to_original(self, start: int, end: int) -> tuple[int, int]:
        """Original span of normalized text[start:end]; inner removals are included."""
        first = self.to_original(start)
        if end <= start:
            return first, first
        return first, self.to_original(end - 1) + 1


@dataclass(frozen=True)
class Normalized:
    """Normalized text, its offset map and what was changed where."""

    text: str
    offsets: OffsetMap
    edits: tuple[Edit, ...]

    @cached_property
    def _by_start(self) -> tuple[tuple[Edit, ...], list[int], int]:
        ordered = tuple(sorted(self.edits))
        return ordered, [a for a, _, _ in ordered], max((b - a for a, b, _ in ordered), default=0)

    def effects(self, start: int, end: int) -> tuple[str, ...]:
        """Sorted names of the steps that changed the original span [start, end)."""
        ordered, starts, longest = self._by_start
        window = ordered[bisect_left(starts, start - longest) : bisect_left(starts, end)]
        return tuple(sorted({kind for a, b, kind in window if a < end and start < b}))


def _merge(ranges: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _remove(text: str, ranges: Sequence[tuple[int, int]]) -> str:
    parts: list[str] = []
    last = 0
    for start, end in ranges:
        parts.append(text[last:start])
        last = end
    parts.append(text[last:])
    return "".join(parts)


def _translate(text: str) -> tuple[str, list[Edit]]:
    if _TRANSLATABLE.search(text) is None:
        return text, []
    translated = text.translate(_TRANSLATE)
    edits = [
        (m.start(), m.end(), kind) for regex, kind in _TRANSLATED_RUNS for m in regex.finditer(text)
    ]
    return translated, edits


def _field_pipe(text: str, group: tuple[int, int], single_digits: bool) -> bool:
    start, end = group
    if text[start:end] != "|":
        return False
    # Possible digit 1 at either end of a sequence of separated digits.
    return not single_digits or (start > 0 and end < len(text))


def _trim_run(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Run bounds excluding word fragments and standalone field separators."""
    groups = [m.span() for m in _GLYPH_GROUP.finditer(text, start, end)]
    if _ALNUM_ASCII.match(text[start - 1 : start]):
        groups = groups[1:]
    if _ALNUM_ASCII.match(text[end : end + 1]):
        groups = groups[:-1]
    single_digits = all(b - a == 1 for a, b in groups)
    if groups and _field_pipe(text, groups[0], single_digits):
        groups = groups[1:]
    if groups and _field_pipe(text, groups[-1], single_digits):
        groups = groups[:-1]
    return (groups[0][0], groups[-1][1]) if groups else None


def _mostly_digits(run: str) -> bool:
    digits = sum(ch.isdigit() for ch in run)
    glyphs = sum(ch in HOMOGLYPHS for ch in run)
    return (
        glyphs > 0
        and digits + glyphs in _GLYPH_RUN_CHARS
        and digits >= _MIN_DIGIT_SHARE * (digits + glyphs)
    )


def _replace_homoglyphs(text: str) -> tuple[str, list[tuple[int, int]]]:
    parts: list[str] = []
    spans: list[tuple[int, int]] = []
    last = 0
    for match in _GLYPH_RUN.finditer(text):
        span = _trim_run(text, *match.span())
        if span is None or not _mostly_digits(text[span[0] : span[1]]):
            continue
        parts += [text[last : span[0]], text[span[0] : span[1]].translate(_HOMOGLYPH_TABLE)]
        spans.append(span)
        last = span[1]
    if not spans:
        return text, spans
    parts.append(text[last:])
    return "".join(parts), spans


def _is_ipv4(sep: str, groups: Sequence[str]) -> bool:
    return sep == "." and len(groups) == 4 and all(len(g) <= 3 for g in groups)


def _balanced_ok(sep: str, groups: Sequence[str], digits: int) -> bool:
    if sep in (".", "/", "_"):
        return digits in _ID_LENGTHS and all(len(g) <= 5 for g in groups)
    return sep == " " and digits in _SPACED_LENGTHS and all(len(g) == 1 for g in groups)


def _paranoid_ok(sep: str, groups: Sequence[str], digits: int) -> bool:
    standard = sep in (" ", "-") and all(len(g) >= 4 for g in groups)
    return digits in _SPACED_LENGTHS and not standard


def _collapsible(run: str, profile: Profile) -> bool:
    pieces = _GROUPS.findall(run)
    groups, seps = pieces[0::2], set(pieces[1::2])
    if len(seps) != 1:
        return False
    sep = seps.pop()
    digits = sum(len(g) for g in groups)
    if _is_ipv4(sep, groups):
        return False
    if _balanced_ok(sep, groups, digits):
        return True
    return profile == "paranoid" and _paranoid_ok(sep, groups, digits)


def _collapse(text: str, profile: Profile) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Return (separator ranges to remove, collapsed run spans)."""
    regex = _PARANOID_RUN if profile == "paranoid" else _BALANCED_RUN
    removed: list[tuple[int, int]] = []
    runs: list[tuple[int, int]] = []
    for match in regex.finditer(text):
        if not _collapsible(match.group(), profile):
            continue
        runs.append(match.span())
        base = match.start()
        removed += [
            (base + m.start(), base + m.end())
            for m in _GROUPS.finditer(match.group())
            if not m.group()[0].isdigit()
        ]
    return removed, runs


def _check_input(text: str, profile: str) -> None:
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if profile not in PROFILES:
        raise ConfigurationError(f"unknown profile; use one of {', '.join(PROFILES)}")


def normalize_detailed(text: str, profile: Profile = "balanced") -> Normalized:
    """Normalize `text` and keep a record of every change."""
    _check_input(text, profile)
    edits: list[Edit] = []
    removed: list[tuple[int, int]] = []
    if not text.isascii():
        text_1, edits = _translate(text)
        removed = [m.span() for m in _ZW_NEAR_DIGITS.finditer(text_1)]
        edits += [(a, b, "zero_width") for a, b in removed]
        text_2 = _remove(text_1, removed)
    else:
        text_2 = text
    first_map = OffsetMap.from_removed(removed)
    if profile == "strict" or not _HAS_DIGIT.search(text_2):
        return Normalized(text_2, first_map, tuple(edits))
    if profile == "paranoid":
        text_2, glyph_spans = _replace_homoglyphs(text_2)
        edits += [(*first_map.span_to_original(a, b), "homoglyphs") for a, b in glyph_spans]
    separators, runs = _collapse(text_2, profile)
    if not separators:
        return Normalized(text_2, first_map, tuple(edits))
    edits += [(*first_map.span_to_original(a, b), "separators") for a, b in runs]
    original = [first_map.to_original(i) for a, b in separators for i in range(a, b)]
    all_removed = _merge(removed + [(i, i + 1) for i in original])
    final = _remove(text_2, separators)
    return Normalized(final, OffsetMap.from_removed(all_removed), tuple(edits))


def normalize(text: str, profile: Profile = "balanced") -> tuple[str, OffsetMap]:
    """Return the normalized text and the map back to original offsets."""
    result = normalize_detailed(text, profile)
    return result.text, result.offsets
