"""One scan finds every listed word: context words, name cues and number words.

All approved languages share one combined regular expression per script,
compiled once: one for ASCII words and one for the others, which runs only
when the text holds a character that one of those words starts with. Scanning
a text yields the sorted positions of all listed words with their
kinds. A candidate finds nearby context words with a binary search instead of
rescanning its surroundings; name and transcript detection read the same hits.

Kinds are context keys ("PHONE") and internal kinds that start with '#':
`#cue:honorifics`, `#cue:self_intro`, `#cue:form_fields`, `#digit:7`,
`#mul:2` and `#fill`.

Words match whole tokens: Latin words are not part of a longer Latin word, and
Indic words are not followed or preceded by another letter or vowel sign of an
Indic script. Digits next to a word do not break it ("mobile9876543210"). A
word that ends in punctuation ("name:") may be followed by anything.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from functools import cache
from typing import NamedTuple

from .spec import Lexicon, NumberWords, load_spec

# Letters, Indic letters and signs. The danda (U+0964, U+0965), Devanagari
# digits and the underscore of snake_case keys ("account_number") separate words.
WORD_CHARS = "A-Za-z\u0900-\u0963\u0971-\u0dff"
_FIELD_BREAK = re.compile(r"[0-9,;|\t\r\n\u0085\u2028\u2029।]")
_NEXT_VALUE = re.compile(r"(?:_(?:no|number))?\.?[ \t]{0,8}[:=0-9]")

_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_Trie = dict[str, "_Trie"]


def _trie_body(node: _Trie) -> str:
    branches = [re.escape(ch) + _trie_body(child) for ch, child in sorted(node.items()) if ch]
    if not branches:
        return ""
    body = branches[0] if len(branches) == 1 else "(?:" + "|".join(branches) + ")"
    if "" not in node:
        return body
    return f"(?:{body})?" if len(branches) == 1 else f"{body}?"


def trie_pattern(words: Sequence[str]) -> str:
    """One regex for many words, shaped as a prefix tree.

    Each position tests a handful of first characters instead of every word,
    and a longer word is preferred over a shorter one with the same start.
    """
    root: _Trie = {}
    for word in words:
        node = root
        for ch in word:
            node = node.setdefault(ch, {})
        node[""] = {}
    return _trie_body(root)


def _compile(words: Sequence[str]) -> re.Pattern[str]:
    # Matching runs on ASCII-lowercased text (same length, same offsets), which
    # is much faster than a case-insensitive pattern.
    w = WORD_CHARS
    return re.compile(f"(?<![{w}])(?:{trie_pattern(words)})(?:(?<![{w}])|(?![{w}]))")


class Hit(NamedTuple):
    """One listed word in a text: its span, its lowercased form and its kinds."""

    start: int
    end: int
    word: str
    keys: frozenset[str]


class ContextHits:
    """Positions of listed words in one text."""

    __slots__ = ("_ends", "_hits", "_keys", "_longest", "_starts", "_words", "lowered")

    def __init__(self, hits: list[Hit], longest: int, lowered: str = "") -> None:
        hits.sort()
        self.lowered = lowered  # the scanned text with ASCII letters lowercased
        self._hits = hits
        self._longest = longest
        self._starts: list[int] = []  # filled on first lookup; most texts never need it

    def _index(self) -> None:
        hits = self._hits
        self._starts = [h[0] for h in hits]
        self._ends = [h[1] for h in hits]
        self._words = [h[2] for h in hits]
        self._keys = [h[3] for h in hits]

    def items(self) -> list[Hit]:
        """Every hit, sorted by position."""
        return self._hits

    def _gap(self, i: int, start: int, end: int, before: int, after: int) -> int | None:
        if self._ends[i] <= start:
            gap = start - self._ends[i]
            return gap if gap <= before else None
        if self._starts[i] >= end:
            gap = self._starts[i] - end
            return gap if gap <= after else None
        return None

    def _window(self, start: int, end: int, before: int, after: int) -> range:
        if len(self._starts) != len(self._hits):
            self._index()
        lo = bisect_left(self._starts, start - before - self._longest)
        hi = bisect_right(self._starts, end + after)
        return range(lo, hi)

    def _same_field(self, hit: Hit, start: int, end: int) -> bool:
        if hit.end <= start:
            return not _FIELD_BREAK.search(self.lowered, hit.end, start)
        return not (
            _FIELD_BREAK.search(self.lowered, end, hit.start)
            or _NEXT_VALUE.match(self.lowered, hit.end)
        )

    def bank_account_priority(self, start: int, end: int, before: int, after: int) -> bool:
        """A preceding bank cue and no Aadhaar or card cue in the same field."""
        account = False
        for i in self._window(start, end, before, after):
            hit = self._hits[i]
            if self._gap(i, start, end, before, after) is None:
                continue
            if not self._same_field(hit, start, end):
                continue
            if "AADHAAR" in hit.keys or "CARD" in hit.keys:
                return False
            if hit.end <= start and "BANK_ACCOUNT" in hit.keys:
                account = True
        return account

    def word_near(self, key: str, start: int, end: int, before: int, after: int) -> str | None:
        """The nearest word for `key` within the window around [start, end), if any."""
        best: tuple[int, str] | None = None
        for i in self._window(start, end, before, after):
            if key not in self._keys[i]:
                continue
            gap = self._gap(i, start, end, before, after)
            if gap is not None and (best is None or gap < best[0]):
                best = (gap, self._words[i])
        return best[1] if best else None


def _kinds(lexicons: Iterable[Lexicon], numbers: Iterable[NumberWords]) -> dict[str, set[str]]:
    kinds: dict[str, set[str]] = {}

    def add(words: Iterable[str], kind: str) -> None:
        for word in words:
            kinds.setdefault(word.lower(), set()).add(kind)

    for lexicon in lexicons:
        for key, values in lexicon.context.items():
            add(values, key)
        add(lexicon.honorifics, "#cue:honorifics")
        add(lexicon.self_intro, "#cue:self_intro")
        add(lexicon.form_fields, "#cue:form_fields")
    for number in numbers:
        for word, digit in number.digits.items():
            add((word,), f"#digit:{digit}")
        for word, times in number.multipliers.items():
            add((word,), f"#mul:{times}")
        add(number.fillers, "#fill")
    return kinds


class ContextIndex:
    """Compiled listed words of all loaded languages."""

    __slots__ = ("_gate", "_keys", "_longest", "_other", "_plain")

    def __init__(self, lexicons: Sequence[Lexicon], numbers: Sequence[NumberWords] = ()) -> None:
        kinds = _kinds(lexicons, numbers)
        self._keys = {word: frozenset(k) for word, k in kinds.items()}
        self._longest = max((len(w) for w in self._keys), default=0)
        plain = sorted(w for w in self._keys if w.isascii())
        other = sorted(w for w in self._keys if not w.isascii())
        self._plain = _compile(plain) if plain else None
        self._other = _compile(other) if other else None
        firsts = "".join(sorted({re.escape(w[0]) for w in other}))
        self._gate = re.compile(f"[{firsts}]") if other else None

    def scan(self, text: str) -> ContextHits:
        # For pure-ASCII text str.lower() is the same as the ASCII table, and
        # much faster; such text cannot hold a word of the other scripts.
        plain_text = text.isascii()
        lowered = text.lower() if plain_text else text.translate(_ASCII_LOWER)
        keys = self._keys
        hits: list[Hit] = []
        for regex in (self._plain, self._other):
            if regex is None or (regex is self._other and not self._gate_open(lowered, plain_text)):
                continue
            hits += [
                Hit(m.start(), m.end(), word, keys[word])
                for m in regex.finditer(lowered)
                for word in (m.group(),)
            ]
        return ContextHits(hits, self._longest, lowered)

    def _gate_open(self, lowered: str, plain_text: bool) -> bool:
        if plain_text or self._gate is None:
            return False
        return self._gate.search(lowered) is not None


@cache
def default_index() -> ContextIndex:
    """The index of the packaged spec, built once per process."""
    spec = load_spec()
    return ContextIndex(spec.lexicons, spec.numbers)
