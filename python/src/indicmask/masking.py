"""Masking: every finding is replaced by a label, a partial value, a placeholder,
a keyed hash or a fake value.

| strategy    | example                 | reversible                      |
|-------------|-------------------------|---------------------------------|
| `redact`    | `[AADHAAR]`             | no                              |
| `partial`   | `XXXX XXXX 0124`        | no                              |
| `pseudonym` | `<AADHAAR_1>`           | inside the issuing Session only |
| `hash`      | `AADHAAR_7c1e9a04d2b3`  | no (HMAC-SHA256 with a secret)  |
| `fake`      | `9575 8597 2141`        | no                              |

Placeholders, hashes and fakes are computed from the canonical value, so the
same value written differently (spaces, `+91`, Devanagari digits, number
words) gets the same replacement.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal, NoReturn, get_args

from ._fakes import FakeInput, fake_value
from ._keys import Key, resolve_secret
from .analyzer import Analyzer
from .errors import ConfigurationError
from .findings import Finding
from .normalize import normalize_detailed
from .session import Session
from .spec import masking_data
from .transcript import spoken_digits
from .validators import date_parts

Strategy = Literal["redact", "partial", "pseudonym", "hash", "fake"]
STRATEGIES: tuple[Strategy, ...] = get_args(Strategy)
DETECT = "detect"
SPOKEN = "transcript:spoken_number"
DIGIT_ENTITIES = frozenset(
    {"PHONE", "AADHAAR", "AADHAAR_VID", "CARD", "PINCODE", "BANK_ACCOUNT", "ABHA"}
)
COMPACT_ENTITIES = frozenset(
    {"PAN", "GSTIN", "IFSC", "VEHICLE", "DRIVING_LICENCE", "VOTER_ID", "PASSPORT"}
)
LOWERCASE_ENTITIES = frozenset({"EMAIL", "UPI"})
_KEYED = frozenset({"hash", "fake"})
_NON_DIGITS = re.compile(r"[^0-9]")
_ID_SEPARATORS = re.compile(r"[ -]")
_MAX_LABEL = 100


def canonical(entity: str, value: str, *, spoken: bool = False) -> str:
    """The form that decides whether two values are the same value."""
    if spoken or entity in DIGIT_ENTITIES:
        digits = _digits(value, spoken)
        return digits[-10:] if entity == "PHONE" else digits
    text = normalize_detailed(value, "strict").text
    if entity in LOWERCASE_ENTITIES:
        return text.strip().lower()
    if entity in COMPACT_ENTITIES:
        return _ID_SEPARATORS.sub("", text).upper()
    if entity == "DOB":
        iso = _iso_date(text)
        if iso:
            return iso
    return " ".join(text.split()).upper()


def _digits(value: str, spoken: bool) -> str:
    if spoken:
        digits = spoken_digits(normalize_detailed(value, "strict").text)
        if digits:
            return digits
    return _NON_DIGITS.sub("", normalize_detailed(value, "paranoid").text)


def _iso_date(text: str) -> str | None:
    parts = date_parts(text)
    if parts is None:
        return None
    try:
        return dt.date(*parts).isoformat()
    except ValueError:
        return None


def partial(entity: str, value: str, *, spoken: bool = False) -> str:
    """The value with most characters replaced by X; separators stay."""
    if spoken:
        return _keep_tail(canonical(entity, value, spoken=True))
    if entity in LOWERCASE_ENTITIES:
        local, at, domain = value.rpartition("@")
        if at:
            return f"{local[:1]}***@{domain}"
    if entity == "NAME":
        return " ".join(f"{word[0]}." for word in value.split())
    return _keep_tail(value)


def _separator(ch: str) -> bool:
    return ch.isspace() or (ch.isascii() and not ch.isalnum())


def _keep_tail(value: str) -> str:
    """Hide all but the last 4 characters (10 or more), else the last 2 (at most half)."""
    chars = [ch for ch in value if unicodedata.category(ch) != "Cf"]
    slots = [i for i, ch in enumerate(chars) if not _separator(ch)]
    keep = min(4 if len(slots) >= 10 else 2, len(slots) // 2)
    hidden = frozenset(slots[: len(slots) - keep])
    return "".join("X" if i in hidden else ch for i, ch in enumerate(chars))


def keyed_hash(key: Key, entity: str, canonical_value: str) -> str:
    """The `hash` strategy's output: ENTITY_ and the start of an HMAC-SHA256 in hex."""
    digest = key.digest(f"hash:{entity}:{canonical_value}").hex()
    return f"{entity}_{digest[: masking_data().hash_hex_chars]}"


@dataclass(frozen=True)
class MaskResult:
    """Masked text, the findings that were masked (spans in the input) and counts per entity."""

    text: str
    findings: list[Finding]
    stats: Mapping[str, int]


def _strategy(value: object) -> Strategy:
    for known in STRATEGIES:
        if value == known and isinstance(value, str):
            return known
    raise ConfigurationError(f"strategy must be one of: {', '.join(STRATEGIES)}")


def _per_entity(value: object, known: list[str]) -> dict[str, Strategy]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ConfigurationError("per_entity must be a mapping of entity to strategy")
    for entity in value:
        if entity not in known:
            raise ConfigurationError(f"per_entity: unknown entity {entity!r}")
    return {entity: _strategy(strategy) for entity, strategy in value.items()}


def _label(value: object) -> str:
    label = masking_data().redact_label if value is None else value
    if not isinstance(label, str) or len(label) > _MAX_LABEL:
        raise ConfigurationError(f"label must be text of at most {_MAX_LABEL} characters")
    return label


def _session(session: object) -> Session:
    if session is None:
        return Session()
    if not isinstance(session, Session):
        raise TypeError("session must be a Session")
    return session


def _field_text(field: str, value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    raise ConfigurationError(f"field {field!r} holds a {type(value).__name__}; mask str or int")


class Masker:
    """Replaces the personal data an Analyzer finds. Immutable and thread-safe."""

    __slots__ = ("_analyzer", "_keep", "_key", "_label", "_per_entity", "_secret", "_strategy")

    _analyzer: Analyzer
    _keep: bool
    _key: Key
    _secret: str | None  # how the key was chosen, for repr: None, "given" or "random"
    _label: str
    _per_entity: Mapping[str, Strategy]
    _strategy: Strategy

    def __init__(
        self,
        analyzer: Analyzer | None = None,
        *,
        strategy: Strategy = "pseudonym",
        per_entity: Mapping[str, Strategy] | None = None,
        secret: str | bytes | None = None,
        label: str | None = None,
        keep_categories: bool = False,
    ) -> None:
        analyzer = Analyzer() if analyzer is None else analyzer
        if not isinstance(analyzer, Analyzer):
            raise ConfigurationError("analyzer must be an Analyzer")
        if not isinstance(keep_categories, bool):
            raise ConfigurationError("keep_categories must be True or False")
        chosen = _strategy(strategy)
        per = _per_entity(per_entity, analyzer.supported_entities)
        key = resolve_secret(secret)
        keyed = secret is not None or bool(_KEYED & {chosen, *per.values()})
        if keyed and key.random:
            warnings.warn(
                "no secret given: hash and fake use a random key for this process only, "
                "so their output changes between runs; pass secret=... or secret='env'",
                UserWarning,
                stacklevel=2,
            )
        settings: dict[str, Any] = {
            "_analyzer": analyzer,
            "_strategy": chosen,
            "_per_entity": MappingProxyType(per),
            "_key": key,
            "_secret": ("random" if key.random else "given") if keyed else None,
            "_label": _label(label),
            "_keep": keep_categories,
        }
        for name, value in settings.items():
            object.__setattr__(self, name, value)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Masker is immutable; create a new one instead")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("Masker is immutable; create a new one instead")

    def __reduce__(self) -> NoReturn:
        raise TypeError("a Masker holds a secret key and cannot be pickled")

    def __repr__(self) -> str:
        return (
            f"Masker(strategy={self._strategy!r}, per_entity={dict(self._per_entity)!r}, "
            f"secret={self._secret!r}{', keep_categories=True' if self._keep else ''})"
        )

    @property
    def analyzer(self) -> Analyzer:
        return self._analyzer

    @property
    def strategy(self) -> Strategy:
        return self._strategy

    @property
    def per_entity(self) -> Mapping[str, Strategy]:
        return self._per_entity

    def strategy_for(self, entity: str) -> Strategy:
        """The strategy used for findings of `entity`."""
        return self._per_entity.get(entity, self._strategy)

    def mask(self, text: str, *, session: Session | None = None) -> MaskResult:
        """`text` with every finding replaced. Pseudonyms go into `session` (or a new one)."""
        if not isinstance(text, str):
            raise TypeError("text must be a str")
        return self._apply(text, self._analyzer.analyze(text), _session(session))

    def mask_record(
        self,
        record: Mapping[str, Any],
        *,
        rules: Mapping[str, str],
        session: Session | None = None,
    ) -> dict[str, Any]:
        """A copy of `record` with the fields named in `rules` masked.

        A rule is an entity name, meaning the whole value is that entity (for
        columns such as a name without any cue), or "detect", meaning the
        field's text is analyzed. Other fields are copied unchanged.
        """
        if not isinstance(record, Mapping):
            raise TypeError("record must be a mapping")
        checked = self._rules(rules)
        store = _session(session)
        texts = {
            field: _field_text(field, record[field])
            for field in checked
            if field in record and record[field] is not None
        }
        for text in texts.values():
            store._reserve(text)
        out = dict(record)
        for field, text in texts.items():
            rule = checked[field]
            if rule == DETECT:
                out[field] = self._apply(text, self._analyzer.analyze(text), store).text
            elif text:
                out[field] = self._replace(rule, text, store, spoken=False)
        return out

    def _rules(self, rules: object) -> dict[str, str]:
        if not isinstance(rules, Mapping):
            raise ConfigurationError("rules must be a mapping of field name to entity or 'detect'")
        known = self._analyzer.supported_entities
        for field, rule in rules.items():
            if not isinstance(field, str):
                raise ConfigurationError("rules: field names must be str")
            if rule != DETECT and rule not in known:
                raise ConfigurationError(f"rules: unknown entity {rule!r}")
        return dict(rules)

    def _apply(self, text: str, findings: list[Finding], session: Session) -> MaskResult:
        session._reserve(text)
        pieces: list[str] = []
        stats: dict[str, int] = {}
        last = 0
        for finding in findings:
            value = text[finding.start : finding.end]
            spoken = SPOKEN in finding.reasons
            pieces += [text[last : finding.start], self._replace(finding.entity, value, session,
                                                                 spoken=spoken)]  # fmt: skip
            last = finding.end
            stats[finding.entity] = stats.get(finding.entity, 0) + 1
        pieces.append(text[last:])
        return MaskResult("".join(pieces), findings, MappingProxyType(stats))

    def _replace(self, entity: str, value: str, session: Session, *, spoken: bool) -> str:
        strategy = self.strategy_for(entity)
        if strategy == "redact":
            return self._label.replace("{entity}", entity)
        if strategy == "partial":
            return partial(entity, value, spoken=spoken)
        canon = canonical(entity, value, spoken=spoken)
        if strategy == "pseudonym":
            return session._issue(entity, canon, value)
        if strategy == "hash":
            return keyed_hash(self._key, entity, canon)
        return fake_value(
            FakeInput(entity, value, canon, spoken),
            self._key,
            canonical_of=lambda fake: canonical(entity, fake),
            keep_categories=self._keep,
        )
