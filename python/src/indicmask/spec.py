"""Load the rule spec shipped inside the package.

The JSON files under `_spec/` are generated copies of the repository's shared
spec. They are read once per process and checked for structure; a broken copy
raises SpecValidationError instead of failing later in a confusing way.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from ._spec_reading import get as _get
from ._spec_reading import optional_str as _optional_str
from ._spec_reading import score as _score
from ._spec_reading import words as _words
from ._spec_sections import (
    MaskingData,
    NameRules,
    TranscriptRules,
    masking_section,
    names_section,
    transcript_section,
)
from .errors import SpecValidationError

TRIGGERS = frozenset({"digits", "at_sign", "upper_run"})
FLAGS = frozenset({"IGNORECASE"})


@dataclass(frozen=True)
class Defaults:
    """Scoring settings shared by both engines."""

    threshold: float
    context_boost: float
    context_before: int
    context_after: int


@dataclass(frozen=True)
class RecognizerSpec:
    """One pattern-based recognizer, as written in the spec."""

    id: str
    entity: str
    pattern: str
    flags: tuple[str, ...]
    group: int
    trigger: str
    base_score: float
    validator: str | None
    context_key: str | None
    max_len: int
    requires_context: bool


@dataclass(frozen=True)
class Lexicon:
    """Words of one language: context words per context key, and name cues."""

    language: str
    context: Mapping[str, tuple[str, ...]]
    honorifics: tuple[str, ...] = ()
    self_intro: tuple[str, ...] = ()
    form_fields: tuple[str, ...] = ()
    stopwords: tuple[str, ...] = ()
    non_names: tuple[str, ...] = ()
    business_words: tuple[str, ...] = ()
    place_suffixes: tuple[str, ...] = ()
    place_words: tuple[str, ...] = ()


@dataclass(frozen=True)
class NumberWords:
    """Number words of one language, as word -> digit and word -> repeat count."""

    language: str
    digits: Mapping[str, str]
    multipliers: Mapping[str, int]
    ambiguous: frozenset[str]
    fillers: tuple[str, ...]


@dataclass(frozen=True)
class Spec:
    defaults: Defaults
    recognizers: tuple[RecognizerSpec, ...]
    lexicons: tuple[Lexicon, ...]
    names: NameRules
    transcript: TranscriptRules
    numbers: tuple[NumberWords, ...] = ()


def _spec_root() -> Any:
    return resources.files(__package__).joinpath("_spec")


def _read_json(relative: str) -> Any:
    try:
        return json.loads(_spec_root().joinpath(relative).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SpecValidationError(f"cannot read spec file {relative}: {exc}") from None


def _recognizer(entry: Any, index: int) -> RecognizerSpec:
    where = f"recognizer #{index}"
    if not isinstance(entry, dict):
        raise SpecValidationError(f"{where}: must be an object")
    where = f"recognizer {entry.get('id', index)!r}"
    flags = tuple(_get(entry, "flags", list, where))
    if not set(flags) <= FLAGS:
        raise SpecValidationError(f"{where}: unknown flag")
    trigger = _get(entry, "trigger", str, where)
    if trigger not in TRIGGERS:
        raise SpecValidationError(f"{where}: unknown trigger")
    if entry.get("postprocess") is not None:
        raise SpecValidationError(f"{where}: unknown postprocess step")
    return RecognizerSpec(
        id=_get(entry, "id", str, where),
        entity=_get(entry, "entity", str, where),
        pattern=_get(entry, "pattern", str, where),
        flags=flags,
        group=_get(entry, "group", int, where),
        trigger=trigger,
        base_score=_score(entry, "base_score", where),
        validator=_optional_str(entry, "validator", where),
        context_key=_optional_str(entry, "context_key", where),
        max_len=_get(entry, "max_len", int, where),
        requires_context=_get(entry, "requires_context", bool, where),
    )


def _defaults(data: Any) -> Defaults:
    where = "defaults"
    if not isinstance(data, dict):
        raise SpecValidationError("defaults: must be an object")
    return Defaults(
        threshold=_score(data, "threshold", where),
        context_boost=_score(data, "context_boost", where),
        context_before=_get(data, "context_before", int, where),
        context_after=_get(data, "context_after", int, where),
    )


def _lexicon(data: Any, name: str) -> Lexicon | None:
    where = f"lexicon {name}"
    if not isinstance(data, dict):
        raise SpecValidationError(f"{where}: must be an object")
    if _get(data, "review", str, where) != "approved":
        return None
    context = _get(data, "context", dict, where)
    words = {key: _words(values, where, f"context {key!r}") for key, values in context.items()}
    cues = _get(data, "name_cues", dict, where)
    if set(cues) != {"self_intro", "form_fields"}:
        raise SpecValidationError(f"{where}: name_cues needs self_intro and form_fields")
    return Lexicon(
        language=_get(data, "language", str, where),
        context=words,
        honorifics=_words(_get(data, "honorifics", list, where), where, "honorifics"),
        self_intro=_words(cues["self_intro"], where, "self_intro"),
        form_fields=_words(cues["form_fields"], where, "form_fields"),
        stopwords=_words(_get(data, "stopwords", list, where), where, "stopwords"),
        non_names=_words(_get(data, "non_names", list, where), where, "non_names"),
        business_words=_words(_get(data, "business_words", list, where), where, "business_words"),
        place_suffixes=_words(data.get("place_suffixes", []), where, "place_suffixes"),
        place_words=_words(data.get("place_words", []), where, "place_words"),
    )


def _numbers(data: Any, name: str) -> NumberWords | None:
    where = f"numbers {name}"
    if not isinstance(data, dict):
        raise SpecValidationError(f"{where}: must be an object")
    if _get(data, "review", str, where) != "approved":
        return None
    digits = _get(data, "digits", dict, where)
    if sorted(digits) != list("0123456789"):
        raise SpecValidationError(f"{where}: digits 0-9 must each have words")
    multipliers = _get(data, "multipliers", dict, where)
    if sorted(multipliers) != ["2", "3"]:
        raise SpecValidationError(f"{where}: multipliers 2 and 3 must each have words")
    digit_of = {w: d for d, ws in digits.items() for w in _words(ws, where, f"digit {d}")}
    times = {w: int(n) for n, ws in multipliers.items() for w in _words(ws, where, f"x{n}")}
    ambiguous = frozenset(_words(_get(data, "ambiguous", list, where), where, "ambiguous"))
    if not ambiguous <= set(digit_of) | set(times):
        raise SpecValidationError(f"{where}: ambiguous words must be number words")
    return NumberWords(
        language=_get(data, "language", str, where),
        digits=digit_of,
        multipliers=times,
        ambiguous=ambiguous,
        fillers=_words(_get(data, "fillers", list, where), where, "fillers"),
    )


def _folder(folder: str, parse: Any) -> tuple[Any, ...]:
    root = _spec_root().joinpath(folder)
    names = sorted(item.name for item in root.iterdir() if item.name.endswith(".json"))
    loaded = (parse(_read_json(f"{folder}/{name}"), name) for name in names)
    return tuple(item for item in loaded if item is not None)


def parse_spec(
    data: Any, lexicons: tuple[Lexicon, ...], numbers: tuple[NumberWords, ...] = ()
) -> Spec:
    """Check the structure of a decoded `recognizers.json` and build a Spec."""
    if not isinstance(data, dict):
        raise SpecValidationError("recognizers: top level must be an object")
    entries = _get(data, "recognizers", list, "recognizers")
    recognizers = tuple(_recognizer(entry, i) for i, entry in enumerate(entries))
    ids = [r.id for r in recognizers]
    if len(set(ids)) != len(ids):
        raise SpecValidationError("recognizers: ids must be unique")
    return Spec(
        _defaults(data.get("defaults")),
        recognizers,
        lexicons,
        names_section(_get(data, "names", dict, "recognizers")),
        transcript_section(_get(data, "transcript", dict, "recognizers")),
        numbers,
    )


@cache
def load_spec() -> Spec:
    """The packaged spec, parsed once per process."""
    return parse_spec(
        _read_json("recognizers.json"), _folder("lexicon", _lexicon), _folder("numbers", _numbers)
    )


@cache
def validator_data() -> Mapping[str, Any]:
    """Shared data used by the validators (state codes, month names, ...)."""
    data = _read_json("validators.json")
    if not isinstance(data, dict) or not isinstance(data.get("data"), dict):
        raise SpecValidationError("validators: missing data object")
    result: Mapping[str, Any] = data["data"]
    return result


@cache
def masking_data() -> MaskingData:
    """Placeholder instruction, redact label and fake-value word lists."""
    return masking_section(_read_json("masking.json"))
