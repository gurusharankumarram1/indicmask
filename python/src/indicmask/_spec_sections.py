"""The spec's `names` and `transcript` sections, and the masking data.

Names are found after cue words (honorifics, self-introductions, form fields);
the section holds the word shapes a name may have and a score per cue kind.
Transcript targets say which digit strings, read from number words, are which
entity. The masking data holds the proxy's placeholder instruction, the
default redact label and the word lists fake values are made from.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ._spec_reading import count, get, optional_str, score, words
from .errors import SpecValidationError

CUE_KINDS = ("honorifics", "self_intro", "form_fields")
WORD_KINDS = ("capitalized", "any_case", "devanagari")


@dataclass(frozen=True)
class NameCue:
    """One kind of cue and how the name after it looks."""

    id: str
    cue: str
    case_sensitive: bool
    capital_first: bool
    separator: str
    latin: str
    base_score: float


@dataclass(frozen=True)
class NameRules:
    max_words: int
    word_separator: str
    end: str
    words: Mapping[str, str]
    cues: tuple[NameCue, ...]


@dataclass(frozen=True)
class TranscriptTarget:
    """An entity that can be read from spoken digits."""

    id: str
    entity: str
    digits: str
    validator: str | None
    base_score: float
    context_key: str | None
    requires_context: bool


@dataclass(frozen=True)
class TranscriptRules:
    min_tokens_auto: int
    ambiguous_min_tokens: int
    max_tokens: int
    digit_group: str
    filler_marks: str
    targets: tuple[TranscriptTarget, ...]


def _cue(entry: Any, index: int) -> NameCue:
    where = f"names cue #{index}"
    if not isinstance(entry, dict):
        raise SpecValidationError(f"{where}: must be an object")
    cue = get(entry, "cue", str, where)
    if cue not in CUE_KINDS:
        raise SpecValidationError(f"{where}: unknown cue")
    latin = get(entry, "latin", str, where)
    if latin not in WORD_KINDS[:2]:
        raise SpecValidationError(f"{where}: unknown word kind")
    return NameCue(
        id=get(entry, "id", str, where),
        cue=cue,
        case_sensitive=get(entry, "case_sensitive", bool, where),
        capital_first=get(entry, "capital_first", bool, where),
        separator=get(entry, "separator", str, where),
        latin=latin,
        base_score=score(entry, "base_score", where),
    )


def names_section(data: Mapping[str, Any]) -> NameRules:
    """Parse and check the `names` section."""
    where = "names"
    words = get(data, "words", dict, where)
    patterns = {kind: get(words, kind, str, f"{where} words") for kind in WORD_KINDS}
    cues = tuple(_cue(entry, i) for i, entry in enumerate(get(data, "cues", list, where)))
    if len({c.id for c in cues}) != len(cues):
        raise SpecValidationError(f"{where}: cue ids must be unique")
    return NameRules(
        max_words=count(data, "max_words", where, 1, 5),
        word_separator=get(data, "word_separator", str, where),
        end=get(data, "end", str, where),
        words=patterns,
        cues=cues,
    )


def _target(entry: Any, index: int) -> TranscriptTarget:
    where = f"transcript target #{index}"
    if not isinstance(entry, dict):
        raise SpecValidationError(f"{where}: must be an object")
    return TranscriptTarget(
        id=get(entry, "id", str, where),
        entity=get(entry, "entity", str, where),
        digits=get(entry, "digits", str, where),
        validator=optional_str(entry, "validator", where),
        base_score=score(entry, "base_score", where),
        context_key=optional_str(entry, "context_key", where),
        requires_context=get(entry, "requires_context", bool, where),
    )


def transcript_section(data: Mapping[str, Any]) -> TranscriptRules:
    """Parse and check the `transcript` section."""
    where = "transcript"
    marks = get(data, "filler_marks", str, where)
    if not marks:
        raise SpecValidationError(f"{where}: filler_marks must not be empty")
    targets = get(data, "targets", list, where)
    return TranscriptRules(
        min_tokens_auto=count(data, "min_tokens_auto", where, 1, 40),
        ambiguous_min_tokens=count(data, "ambiguous_min_tokens", where, 1, 40),
        max_tokens=count(data, "max_tokens", where, 1, 100),
        digit_group=get(data, "digit_group", str, where),
        filler_marks=marks,
        targets=tuple(_target(entry, i) for i, entry in enumerate(targets)),
    )


@dataclass(frozen=True)
class MaskingData:
    """Texts and word lists shared by both engines' maskers."""

    placeholder_instruction: str
    redact_label: str
    hash_hex_chars: int
    local_prefix: str
    local_digits: int
    email_domain: str
    upi_provider: str
    birth_year_min: int
    birth_year_max: int
    licence_year_min: int
    licence_year_max: int
    bharat_year_min: int
    bharat_year_max: int
    latin_first: tuple[str, ...]
    latin_last: tuple[str, ...]
    devanagari_first: tuple[str, ...]
    devanagari_last: tuple[str, ...]


def _name_lists(names: Mapping[str, Any], script: str) -> tuple[tuple[str, ...], ...]:
    where = f"masking fake names {script}"
    lists = get(names, script, dict, "masking fake names")
    found = tuple(words(get(lists, kind, list, where), where, kind) for kind in ("first", "last"))
    if not all(found):
        raise SpecValidationError(f"{where}: first and last must not be empty")
    return found


def _years(fake: Mapping[str, Any], key: str, low: int, high: int) -> tuple[int, int]:
    where = f"masking fake {key}"
    years = get(fake, key, dict, "masking fake")
    first = count(years, "min", where, low, high)
    return first, count(years, "max", where, first, high)


def masking_section(data: Any) -> MaskingData:
    """Parse and check `masking.json`."""
    where = "masking"
    if not isinstance(data, dict):
        raise SpecValidationError(f"{where}: must be an object")
    label = get(data, "redact_label", str, where)
    if "{entity}" not in label:
        raise SpecValidationError(f"{where}: redact_label needs {{entity}}")
    fake = get(data, "fake", dict, where)
    low, high = _years(fake, "birth_years", 1900, 2100)
    licence = _years(fake, "licence_years", 1950, 2100)
    bharat = _years(fake, "bharat_years", 21, 99)
    names = get(fake, "names", dict, "masking fake")
    latin, devanagari = _name_lists(names, "latin"), _name_lists(names, "devanagari")
    return MaskingData(
        placeholder_instruction=get(data, "placeholder_instruction", str, where),
        redact_label=label,
        hash_hex_chars=count(data, "hash_hex_chars", where, 8, 64),
        local_prefix=get(fake, "local_prefix", str, "masking fake"),
        local_digits=count(fake, "local_digits", "masking fake", 4, 12),
        email_domain=get(fake, "email_domain", str, "masking fake"),
        upi_provider=get(fake, "upi_provider", str, "masking fake"),
        birth_year_min=low,
        birth_year_max=high,
        licence_year_min=licence[0],
        licence_year_max=licence[1],
        bharat_year_min=bharat[0],
        bharat_year_max=bharat[1],
        latin_first=latin[0],
        latin_last=latin[1],
        devanagari_first=devanagari[0],
        devanagari_last=devanagari[1],
    )
