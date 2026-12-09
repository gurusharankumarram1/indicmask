"""Names, found only right after a cue word.

Cues are honorifics ("Mr", "Smt", "श्री"), self-introductions ("my name is",
"mera naam", "मेरा नाम") and form fields on one line ("Name:", "नाम:"). The
cue words come from the language lexicons; the word shapes a name may have
come from the spec. A name has at most a few words, never digits or a danda,
and ends before the first stopword, honorific, context word or number word
("Rahul hai" is "Rahul", "ANIL KUMAR mob 98765 43210" is "ANIL KUMAR").
A listed non-name word as the first word means the cue was not one: "Sri
Lanka" is a country, "Ms Word" a program, "myself Yesterday" a day. A listed
business word anywhere in the name means it names a business: "Shri Sagar
Traders" is a shop. Other words are kept, so "Mr Ravi Lanka" is a name.

Honorifics are case-sensitive ("Mr" yes, "mr" no) and must be followed by a
capitalized name; the other cues accept any case and are matched on the
ASCII-lowercased text, which has the same offsets. A form field must start
with a capital letter ("Name:", "NAME:"): "name:" is usually a key in a
configuration file, not a form.

Each cue kind is one regular expression: the cue words, then the name inside
a lookahead, so that a name never hides the next cue ("Mr Ravi Mr Arun"). It
runs only when the word scan found one of its cue words, so most texts cost
nothing here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import cache
from typing import NamedTuple

from ._regex_check import Parser, check_pattern, width
from ._spec_sections import NameCue, NameRules
from .context import WORD_CHARS, Hit
from .spec import Lexicon, NumberWords, load_spec

_BOUNDARY_AFTER = f"(?:(?<![{WORD_CHARS}])|(?![{WORD_CHARS}]))"


def _lower_case_start(text: str, start: int) -> bool:
    """Whether the cue at `start` begins with a lowercase letter (scripts without case never do)."""
    first = text[start]
    return first != first.upper()


class NameMatch(NamedTuple):
    """A name found after a cue: the cue's id and score, the name's span, the cue word."""

    recognizer_id: str
    start: int
    end: int
    score: float
    cue: str


def _longest_first(words: Iterable[str]) -> list[str]:
    return sorted(set(words), key=lambda w: (-len(w), w))


def _cue_words(cue: NameCue, lexicons: Iterable[Lexicon]) -> list[str]:
    words = (w for lexicon in lexicons for w in getattr(lexicon, cue.cue))
    return _longest_first(w if cue.case_sensitive else w.lower() for w in words)


def _branch(word: str) -> str:
    # The first character leads, so the regex engine can skip straight to
    # places where a cue may start; the word boundary is checked right after it.
    first = re.escape(word[0])
    return f"{first}(?<![{WORD_CHARS}]{first}){re.escape(word[1:])}"


def _name(rules: NameRules, latin: str) -> str:
    more = rules.max_words - 1

    def words(kind: str) -> str:
        one = rules.words[kind]
        return f"{one}(?:{rules.word_separator}{one}){{0,{more}}}" if more else one

    return f"(?:{words(latin)})|(?:{words('devanagari')})"


def name_patterns(rules: NameRules, lexicons: Sequence[Lexicon]) -> dict[str, str]:
    """Pattern per cue id: a cue word, then a lookahead whose group 1 is the name."""
    honorifics = _longest_first(w for lexicon in lexicons for w in lexicon.honorifics)
    titles = "|".join(re.escape(w) for w in honorifics)
    not_title = f"(?!(?:{titles})(?![{WORD_CHARS}]))" if titles else ""
    patterns: dict[str, str] = {}
    for cue in rules.cues:
        words = _cue_words(cue, lexicons)
        if words:
            branches = "|".join(_branch(w) for w in words)
            name = _name(rules, cue.latin)
            patterns[cue.id] = (
                f"(?:{branches}){_BOUNDARY_AFTER}(?={cue.separator}{not_title}({name}){rules.end})"
            )
    return patterns


class NameFinder:
    """Finds names after cue words."""

    __slots__ = ("_business", "_cues", "_enders", "_honorifics", "_non_names", "max_span")

    def __init__(
        self, rules: NameRules, lexicons: Sequence[Lexicon], numbers: Sequence[NumberWords] = ()
    ) -> None:
        patterns = name_patterns(rules, lexicons)
        for pattern in patterns.values():
            check_pattern(pattern)
        self._cues = tuple(
            (cue, re.compile(patterns[cue.id])) for cue in rules.cues if cue.id in patterns
        )
        self._honorifics = frozenset(w for lexicon in lexicons for w in lexicon.honorifics)
        context = (w for lexicon in lexicons for ws in lexicon.context.values() for w in ws)
        number_words = (w for n in numbers for w in (*n.digits, *n.multipliers))
        stopwords = (w for lexicon in lexicons for w in lexicon.stopwords)
        self._non_names = frozenset(w.lower() for lexicon in lexicons for w in lexicon.non_names)
        self._business = frozenset(
            w.lower() for lexicon in lexicons for w in lexicon.business_words
        )
        self._enders = frozenset(
            w.lower() for w in (*stopwords, *context, *number_words) if " " not in w
        )
        cue_lengths = [len(w) for c in rules.cues for w in _cue_words(c, lexicons)]
        name_widths = [
            width(Parser(f"{c.separator}({_name(rules, c.latin)})").parse())[1] for c in rules.cues
        ]
        self.max_span = max(cue_lengths, default=0) + max(name_widths)

    def find(self, text: str, lowered: str, hits: Iterable[Hit]) -> list[NameMatch]:
        """Names in `text`, given its ASCII-lowercased form and its word-scan hits."""
        present = self._cue_kinds(text, hits)
        found: list[NameMatch] = []
        for cue, regex in self._cues:
            if cue.cue not in present:
                continue
            for match in regex.finditer(text if cue.case_sensitive else lowered):
                if cue.capital_first and _lower_case_start(text, match.start()):
                    continue
                start = match.start(1)
                end = self._end_before_stopword(text, start, match.end(1))
                if end and not self._not_a_name(lowered[start:end]):
                    cue_word = match.group().lower()
                    found.append(NameMatch(cue.id, start, end, cue.base_score, cue_word))
        return found

    def _cue_kinds(self, text: str, hits: Iterable[Hit]) -> set[str]:
        """Cue kinds with at least one cue word in the text (honorifics in their exact case)."""
        kinds: set[str] = set()
        for hit in hits:
            for key in hit.keys:
                if key.startswith("#cue:") and (
                    key != "#cue:honorifics" or text[hit.start : hit.end] in self._honorifics
                ):
                    kinds.add(key[5:])
        return kinds

    def _not_a_name(self, name: str) -> bool:
        """A non-name first word ("Lanka"), or a business word anywhere ("Sagar Traders")."""
        words = name.split(" ")
        return words[0] in self._non_names or any(word in self._business for word in words)

    def _end_before_stopword(self, text: str, start: int, end: int) -> int:
        """End of the words before the first word that ends a name; 0 if the first does."""
        kept, position = 0, start
        for word in text[start:end].split(" "):
            if word:
                if word.lower() in self._enders or word in self._honorifics:
                    break
                kept = position + len(word)
            position += len(word) + 1
        return kept


@cache
def default_finder() -> NameFinder:
    """The name finder of the packaged spec, built once per process."""
    spec = load_spec()
    return NameFinder(spec.names, spec.lexicons, spec.numbers)
