"""Person names following an honorific, self-introduction or form label."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import cache
from typing import NamedTuple

from ._regex_check import Parser, check_pattern, width
from ._spec_sections import NameCue, NameRules
from .context import WORD_CHARS, Hit
from .spec import Lexicon, NumberWords, load_spec

_LABEL_END = re.compile(r" {0,2}[:=]")
_FIELD_END = re.compile(r" {0,2}(?:\Z|[\r\n\t,;|\u0085\u2028\u2029।])")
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

    __slots__ = (
        "_cues",
        "_enders",
        "_honorifics",
        "_non_names",
        "_non_person_words",
        "_suffixes",
        "max_span",
    )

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
        self._non_person_words = frozenset(
            w.lower()
            for lexicon in lexicons
            for w in (*lexicon.business_words, *lexicon.place_words)
        )
        self._enders = frozenset(w.lower() for w in (*stopwords, *context, *number_words))
        self._suffixes = frozenset(
            w.lower() for lexicon in lexicons for w in lexicon.place_suffixes
        ) | (self._non_person_words & self._enders)
        cue_lengths = [len(w) for c in rules.cues for w in _cue_words(c, lexicons)]
        name_widths = [
            width(Parser(f"{c.separator}({_name(rules, c.latin)})").parse())[1] for c in rules.cues
        ]
        self.max_span = max(cue_lengths, default=0) + max(name_widths)

    def find(self, text: str, lowered: str, hits: Iterable[Hit]) -> list[NameMatch]:
        """Names in `text`, given its ASCII-lowercased form and its word-scan hits."""
        present, fields = self._name_context(text, hits)
        found: list[NameMatch] = []
        for cue, regex in self._cues:
            if cue.cue not in present:
                continue
            for match in regex.finditer(text if cue.case_sensitive else lowered):
                if cue.capital_first and _lower_case_start(text, match.start()):
                    continue
                start = match.start(1)
                end = self._end_before_stopword(text, start, match.end(1), fields)
                if end and not self._not_a_name(lowered[start:end]):
                    cue_word = match.group().lower()
                    found.append(NameMatch(cue.id, start, end, cue.base_score, cue_word))
        return found

    def _name_context(self, text: str, hits: Iterable[Hit]) -> tuple[set[str], dict[int, str]]:
        """Active name cues and start offsets of context words and form labels."""
        kinds: set[str] = set()
        fields: dict[int, str] = {}
        for hit in hits:
            for key in hit.keys:
                if not key.startswith("#") or key == "#cue:form_fields":
                    fields[hit.start] = hit.word
                if key.startswith("#cue:") and (
                    key != "#cue:honorifics" or text[hit.start : hit.end] in self._honorifics
                ):
                    kinds.add(key[5:])
        return kinds, fields

    def _not_a_name(self, name: str) -> bool:
        """Whether the first word or a term anywhere in the span rules out a person name."""
        words = name.split(" ")
        return words[0] in self._non_names or any(word in self._non_person_words for word in words)

    def _is_label(self, text: str, word: str, after: int, fields: dict[int, str]) -> bool:
        if word not in self._non_person_words:
            return False
        if _LABEL_END.match(text, after):
            return True
        if not text.startswith("  ", after):
            return False
        following = fields.get(after + 2, "").partition(" ")[0]
        return f"{word} {following}" in self._enders

    def _end_before_stopword(self, text: str, start: int, end: int, fields: dict[int, str]) -> int:
        """End of the name before a stopword or field label, or zero for no match."""
        kept, position = 0, start
        for word in text[start:end].split(" "):
            if word:
                after = position + len(word)
                lower = word.lower()
                if kept and lower in self._suffixes and _FIELD_END.match(text, after):
                    return 0
                if position in fields or self._is_label(text, lower, after, fields):
                    break
                if lower in self._enders or word in self._honorifics:
                    break
                kept = after
            position += len(word) + 1
        return kept


@cache
def default_finder() -> NameFinder:
    """The name finder of the packaged spec, built once per process."""
    spec = load_spec()
    return NameFinder(spec.names, spec.lexicons, spec.numbers)
