"""The Analyzer finds personal data in text.

Pipeline: size guard, normalization, one scan for listed words (context words,
name cues, number words), recognizers whose trigger is present, validators,
names after cues, numbers read from words, context boost, threshold, overlap
resolution, and finally the mapping of every span back to the original text.
Everything that can be prepared (patterns, word lists) is prepared once.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import replace
from typing import Any, NamedTuple

from . import recognizers
from ._options import (
    check_max_input,
    check_plugins,
    check_raw,
    check_threshold,
    check_transcript,
    entity_set,
)
from ._overlaps import resolve_overlaps
from ._spec_sections import TranscriptTarget
from .context import ContextHits, ContextIndex, default_index
from .errors import ConfigurationError, IndicMaskError, InputTooLargeError
from .findings import Finding, RawFinding, RecognizerPlugin
from .names import NameFinder, default_finder
from .normalize import PROFILES, Normalized, Profile, normalize_detailed
from .recognizers import TRIGGERS, CompiledRecognizer, Window, builtin_recognizers, scan_windows
from .spec import Defaults, load_spec
from .transcript import Mode, TranscriptReader, default_reader

STREAM_WINDOW = 65_536
# Longest digit run the paranoid profile may collapse: 40 groups of up to 19
# digits joined by up to 2 separator characters.
_LONGEST_RUN = 19 + 39 * 21
_PLUGIN_ORDER = 1_000
_NAME_ORDER = 900
_TRANSCRIPT_ORDER = 800
NAME = "NAME"


class Zone(NamedTuple):
    """Part of a streamed text: [start, end) and the findings that start there.

    `buffer` holds the text from `buffer_start` on, including the zone itself.
    """

    buffer: str
    buffer_start: int
    start: int
    end: int
    findings: list[Finding]


class _Candidate(NamedTuple):
    start: int
    end: int
    score: float
    order: int
    entity: str
    recognizer_id: str
    reasons: tuple[str, ...]
    context_key: str | None
    needs_context: bool


def _window_margins(recognizers: tuple[CompiledRecognizer, ...]) -> dict[str, int]:
    """Longest match per anchor kind: how far a window must reach."""
    margins: dict[str, int] = {}
    for recognizer in recognizers:
        margins[recognizer.anchor] = max(margins.get(recognizer.anchor, 0), recognizer.spec.max_len)
    return margins


def _run_plugin(plugin: RecognizerPlugin, text: str) -> list[RawFinding] | None:
    """The plugin's findings, or None when it raised; its error may quote the text."""
    try:
        return list(plugin.analyze(text))
    except Exception:
        return None


class Analyzer:
    """Finds Indian personal data in text. Immutable and thread-safe once built."""

    __slots__ = (
        "_context", "_defaults", "_entities", "_margins", "_max_input_chars", "_names",
        "_overlap", "_plugins", "_profile", "_reader", "_recognizers", "_require",
        "_threshold", "_transcript",
    )  # fmt: skip

    _context: ContextIndex
    _defaults: Defaults
    _entities: frozenset[str]
    _margins: dict[str, int]
    _max_input_chars: int
    _names: NameFinder | None
    _overlap: int
    _plugins: tuple[RecognizerPlugin, ...]
    _profile: Profile
    _reader: TranscriptReader
    _recognizers: tuple[CompiledRecognizer, ...]
    _require: frozenset[str]
    _threshold: float
    _transcript: Mode

    def __init__(  # noqa: PLR0913 - the documented keyword options
        self,
        *,
        threshold: float = 0.5,
        profile: Profile = "balanced",
        transcript: Mode = "auto",
        entities: Iterable[str] | None = None,
        exclude: Iterable[str] = (),
        require_context: Iterable[str] = (),
        plugins: Iterable[RecognizerPlugin] = (),
        max_input_chars: int = 10_000_000,
    ) -> None:
        if profile not in PROFILES:
            raise ConfigurationError(f"unknown profile; use one of {', '.join(PROFILES)}")
        checked_plugins = check_plugins(plugins)
        builtins = builtin_recognizers()
        names, reader, spec = default_finder(), default_reader(), load_spec()
        known = frozenset((*(r.spec.entity for r in builtins), NAME)).union(
            *(p.entities for p in checked_plugins)
        )
        wanted = known if entities is None else entity_set(entities, "entities", known)
        active = wanted - entity_set(exclude, "exclude", known)
        longest = max(*(3 * r.spec.max_len for r in builtins), _LONGEST_RUN)
        settings: dict[str, Any] = {
            "_threshold": check_threshold(threshold),
            "_profile": profile,
            "_transcript": check_transcript(transcript),
            "_max_input_chars": check_max_input(max_input_chars),
            "_plugins": checked_plugins,
            "_entities": active,
            "_require": entity_set(require_context, "require_context", known),
            "_recognizers": tuple(r for r in builtins if r.spec.entity in active),
            "_names": names if NAME in active else None,
            "_reader": reader,
            "_margins": _window_margins(builtins),
            "_context": default_index(),
            "_defaults": spec.defaults,
            "_overlap": max(longest, names.max_span, reader.max_span)
            + 2 * (spec.defaults.context_before + spec.defaults.context_after),
        }
        for name, value in settings.items():
            object.__setattr__(self, name, value)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Analyzer is immutable; create a new one instead")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("Analyzer is immutable; create a new one instead")

    def __repr__(self) -> str:
        return (
            f"Analyzer(profile={self._profile!r}, threshold={self._threshold}, "
            f"transcript={self._transcript!r}, "
            f"entities={len(self._entities)}, plugins={len(self._plugins)})"
        )

    @property
    def threshold(self) -> float:
        return self._threshold

    @property
    def profile(self) -> Profile:
        return self._profile

    @property
    def transcript(self) -> Mode:
        return self._transcript

    @property
    def max_input_chars(self) -> int:
        return self._max_input_chars

    @property
    def supported_entities(self) -> list[str]:
        return sorted(self._entities)

    def analyze(self, text: str) -> list[Finding]:
        """All findings in `text`, sorted by position. Spans refer to `text` itself."""
        if not isinstance(text, str):
            raise TypeError("text must be a str")
        if len(text) > self._max_input_chars:
            raise InputTooLargeError(
                f"input has {len(text)} characters; the limit is {self._max_input_chars}. "
                "Use analyze_stream for longer input."
            )
        return self._analyze(text)

    def analyze_stream(self, chunks: Iterable[str]) -> Iterator[Finding]:
        """Findings of a text given in chunks, with offsets into the joined text.

        Memory stays bounded: the text is analyzed in windows that overlap by
        more than the longest finding plus its context.
        """
        for zone in self._zones(chunks):
            yield from zone.findings

    def _zones(self, chunks: Iterable[str]) -> Iterator[Zone]:
        """Consecutive zones of the joined text, each with the findings that start in it."""
        window, overlap = STREAM_WINDOW, self._overlap
        pending: list[str] = []
        pending_size = 0
        buffer, buffer_start, zone_start = "", 0, 0
        for chunk in chunks:
            if not isinstance(chunk, str):
                raise TypeError("chunks must be str")
            pending.append(chunk)
            pending_size += len(chunk)
            needed = zone_start - buffer_start + window + overlap
            if len(buffer) + pending_size < needed:
                continue
            buffer += "".join(pending)
            pending, pending_size = [], 0
            while len(buffer) >= zone_start - buffer_start + window + overlap:
                yield self._zone(buffer, buffer_start, zone_start, zone_start + window)
                zone_start += window
                drop = max(0, zone_start - overlap - buffer_start)
                buffer, buffer_start = buffer[drop:], buffer_start + drop
        buffer += "".join(pending)
        yield self._zone(buffer, buffer_start, zone_start, buffer_start + len(buffer))

    def _zone(self, buffer: str, buffer_start: int, zone_start: int, zone_end: int) -> Zone:
        # Findings that start in the zone need at most `overlap` characters after it.
        window = buffer[: zone_end - buffer_start + self._overlap]
        found = [
            replace(f, start=f.start + buffer_start, end=f.end + buffer_start)
            for f in self._analyze(window)
            if zone_start <= f.start + buffer_start < zone_end
        ]
        return Zone(buffer, buffer_start, zone_start, zone_end, found)

    def _analyze(self, text: str) -> list[Finding]:
        normalized = normalize_detailed(text, self._profile)
        hits = self._context.scan(normalized.text)
        candidates = self._candidates(normalized.text) + self._worded(normalized.text, hits)
        if not candidates:
            return []
        kept = resolve_overlaps(self._scored(hits, candidates))
        return [self._finding(c, normalized) for c in kept]

    def _worded(self, text: str, hits: ContextHits) -> list[_Candidate]:
        """Names after cues and numbers read from words."""
        found: list[_Candidate] = []
        if self._names is not None:
            found += [
                _Candidate(n.start, n.end, n.score, _NAME_ORDER, NAME, n.recognizer_id,
                           (f"recognizer:{n.recognizer_id}", f"cue:{n.cue}"), None, False)
                for n in self._names.find(text, hits.lowered, hits.items())
            ]  # fmt: skip
        spoken = self._reader.find(text, hits.items(), self._transcript, self._entities)
        return found + [self._spoken(s.target, s.start, s.end) for s in spoken]

    def _spoken(self, target: TranscriptTarget, start: int, end: int) -> _Candidate:
        reasons: tuple[str, ...] = (f"recognizer:{target.id}", "transcript:spoken_number")
        if target.validator:
            reasons += (f"validator:{target.validator}",)
        return _Candidate(
            start, end, target.base_score, _TRANSCRIPT_ORDER, target.entity, target.id, reasons,
            target.context_key, target.requires_context or target.entity in self._require,
        )  # fmt: skip

    def _candidates(self, text: str) -> list[_Candidate]:
        found: list[_Candidate] = []
        present: dict[str, bool] = {}
        windows: dict[str, dict[bool, list[Window]] | None] = {}
        for recognizer in self._recognizers:
            trigger, anchor = recognizer.spec.trigger, recognizer.anchor
            if trigger not in present:
                present[trigger] = TRIGGERS[trigger].search(text) is not None
            if not present[trigger]:
                continue
            if anchor not in windows:
                dense = recognizers.dense_anchors(text, anchor)
                windows[anchor] = (
                    None if dense else scan_windows(text, anchor, self._margins[anchor])
                )
            kinds = windows[anchor]
            spans = (
                recognizer.find(text)
                if kinds is None
                else recognizer.find_in(text, kinds[recognizer.spaceless])
            )
            found += [self._builtin(recognizer, s, e) for s, e in spans]
        return found + self._plugin_candidates(text)

    def _builtin(self, recognizer: CompiledRecognizer, start: int, end: int) -> _Candidate:
        spec = recognizer.spec
        return _Candidate(
            start, end, spec.base_score, recognizer.order, spec.entity, spec.id,
            recognizer.reasons, spec.context_key,
            spec.requires_context or spec.entity in self._require,
        )  # fmt: skip

    def _plugin_candidates(self, text: str) -> list[_Candidate]:
        found: list[_Candidate] = []
        for index, plugin in enumerate(self._plugins):
            results = _run_plugin(plugin, text)
            if results is None:
                raise IndicMaskError(f"plugin {plugin.name!r} raised an error")
            for item in results:
                raw = check_raw(plugin, item, len(text))
                if raw.entity not in self._entities:
                    continue
                label = f"plugin:{plugin.name}"
                found.append(
                    _Candidate(
                        raw.start,
                        raw.end,
                        raw.score,
                        _PLUGIN_ORDER + index,
                        raw.entity,
                        label,
                        (label, *raw.reasons),
                        raw.entity,
                        raw.entity in self._require,
                    )
                )
        return found

    def _scored(self, hits: ContextHits, candidates: list[_Candidate]) -> list[_Candidate]:
        before, after = self._defaults.context_before, self._defaults.context_after
        scored: list[_Candidate] = []
        for cand in candidates:
            word = None
            if cand.context_key is not None:
                word = hits.word_near(cand.context_key, cand.start, cand.end, before, after)
            if word is None and cand.needs_context:
                continue
            score, reasons = cand.score, cand.reasons
            if word is not None:
                score = min(1.0, score + self._defaults.context_boost)
                reasons += (f"context:{word}",)
            score = round(score, 2)
            if score >= self._threshold:
                scored.append(cand._replace(score=score, reasons=reasons))
        accounts = {
            (c.start, c.end)
            for c in scored
            if c.recognizer_id == "bank_account.default"
            and hits.bank_account_priority(c.start, c.end, before, after)
        }
        if not accounts:
            return scored
        return [
            c
            for c in scored
            if c.recognizer_id not in {"aadhaar.default", "card.default"}
            or (c.start, c.end) not in accounts
        ]

    @staticmethod
    def _finding(cand: _Candidate, normalized: Normalized) -> Finding:
        start, end = normalized.offsets.span_to_original(cand.start, cand.end)
        effects = tuple(f"normalized:{e}" for e in normalized.effects(start, end))
        return Finding(
            cand.entity, start, end, cand.score, cand.reasons + effects, cand.recognizer_id
        )
