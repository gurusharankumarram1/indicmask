"""Findings and the plugin interface.

A Finding records where personal data was found and why, never the data
itself. The value is read from the analyzed text on request, so printing,
logging, comparing or pickling a Finding cannot leak it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class Finding:
    """One piece of personal data: its entity type, span, score and reasons."""

    entity: str
    start: int
    end: int
    score: float
    reasons: tuple[str, ...]
    recognizer_id: str

    def value_in(self, text: str) -> str:
        """The matched value, read from the text that was analyzed."""
        if len(text) < self.end:
            raise ConfigurationError("text is shorter than the finding; pass the analyzed text")
        return text[self.start : self.end]

    def to_dict(self, include_value: bool = False, *, text: str | None = None) -> dict[str, object]:
        """Plain data for JSON output. The value is added only on explicit request."""
        data: dict[str, object] = {
            "entity": self.entity,
            "start": self.start,
            "end": self.end,
            "score": self.score,
            "reasons": list(self.reasons),
            "recognizer_id": self.recognizer_id,
        }
        if include_value:
            if text is None:
                message = "include_value=True needs the analyzed text: pass text=..."
                raise ConfigurationError(message)
            data["value"] = self.value_in(text)
        return data


@dataclass(frozen=True, slots=True)
class RawFinding:
    """A plugin result. Offsets refer to the normalized text the plugin received."""

    entity: str
    start: int
    end: int
    score: float
    reasons: tuple[str, ...] = ()


@runtime_checkable
class RecognizerPlugin(Protocol):
    """Extra recognizer, for example a machine-learning model.

    `analyze` receives normalized text and returns findings for the entities
    listed in `entities`. Scores go through the same context boost, threshold
    and overlap rules as built-in recognizers.
    """

    @property
    def name(self) -> str: ...

    @property
    def entities(self) -> tuple[str, ...]: ...

    def analyze(self, normalized_text: str) -> Iterable[RawFinding]: ...
