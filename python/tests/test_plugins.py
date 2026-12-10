"""Plugins and custom pattern recognizers."""

from __future__ import annotations

import traceback
from collections.abc import Iterable

import pytest

from indicmask import Analyzer, PatternRecognizer, RawFinding, RecognizerPlugin
from indicmask.errors import ConfigurationError, IndicMaskError, UnsafePatternError


class TicketPlugin:
    """Finds 'TKT-' followed by six digits in normalized text."""

    name = "tickets"
    entities = ("TICKET",)

    def analyze(self, normalized_text: str) -> Iterable[RawFinding]:
        start = normalized_text.find("TKT-")
        if start >= 0:
            yield RawFinding("TICKET", start, start + 10, 0.9, ("plugin-rule",))


class BadPlugin:
    name = "bad"
    entities = ("TICKET",)

    def __init__(self, finding: RawFinding | None = None, error: Exception | None = None) -> None:
        self.finding = finding
        self.error = error

    def analyze(self, normalized_text: str) -> Iterable[RawFinding]:
        if self.error is not None:
            raise self.error
        assert self.finding is not None
        return [self.finding]


def test_plugin_findings_are_scored_mapped_and_merged() -> None:
    text = "टिकट TKT-१२३४५६ and PAN ABCPE1234F"
    analyzer = Analyzer(plugins=[TicketPlugin()])
    findings = analyzer.analyze(text)
    assert [(f.entity, f.value_in(text)) for f in findings] == [
        ("TICKET", "TKT-१२३४५६"),
        ("PAN", "ABCPE1234F"),
    ]
    ticket = findings[0]
    assert ticket.recognizer_id == "plugin:tickets"
    assert ticket.reasons == ("plugin:tickets", "plugin-rule", "normalized:digits")
    assert "TICKET" in analyzer.supported_entities


def test_plugins_follow_entity_filters() -> None:
    text = "TKT-123456"
    assert Analyzer(plugins=[TicketPlugin()], exclude=["TICKET"]).analyze(text) == []
    assert Analyzer(plugins=[TicketPlugin()], entities=["PAN"]).analyze(text) == []
    assert len(Analyzer(plugins=[TicketPlugin()], entities=["TICKET"]).analyze(text)) == 1
    assert Analyzer(plugins=[TicketPlugin()], threshold=0.95).analyze(text) == []


def test_plugin_protocol_is_runtime_checkable() -> None:
    assert isinstance(TicketPlugin(), RecognizerPlugin)


@pytest.mark.parametrize(
    "finding",
    [
        RawFinding("OTHER", 0, 3, 0.9),
        RawFinding("TICKET", 2, 2, 0.9),
        RawFinding("TICKET", -1, 2, 0.9),
        RawFinding("TICKET", 0, 99, 0.9),
        RawFinding("TICKET", 0, 3, 1.5),
    ],
)
def test_invalid_plugin_output_is_rejected(finding: RawFinding) -> None:
    with pytest.raises(ConfigurationError, match="plugin 'bad'"):
        Analyzer(plugins=[BadPlugin(finding)]).analyze("TKT-123456")


def test_plugin_errors_are_wrapped_without_their_message() -> None:
    plugin = BadPlugin(error=ValueError("leaked 98765 43210"))
    with pytest.raises(IndicMaskError) as info:
        Analyzer(plugins=[plugin]).analyze("98765 43210")
    assert "98765" not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None
    assert "leaked" not in "".join(traceback.format_exception(info.value))


@pytest.mark.parametrize(
    ("name", "entities"),
    [("", ("TICKET",)), ("tickets", ()), ("tickets", ("ticket",)), ("tickets", "TICKET")],
)
def test_invalid_plugin_declarations_are_rejected(name: str, entities: object) -> None:
    plugin = TicketPlugin()
    plugin.name = name
    plugin.entities = entities  # type: ignore[assignment]
    with pytest.raises(ConfigurationError, match="plugin"):
        Analyzer(plugins=[plugin])


def test_object_without_analyze_is_not_a_plugin() -> None:
    with pytest.raises(ConfigurationError, match="plugin"):
        Analyzer(plugins=[object()])  # type: ignore[list-item]


def test_duplicate_plugin_names_are_rejected() -> None:
    with pytest.raises(ConfigurationError, match="duplicate"):
        Analyzer(plugins=[TicketPlugin(), TicketPlugin()])


# --- PatternRecognizer -------------------------------------------------------


def test_pattern_recognizer_finds_matches() -> None:
    rec = PatternRecognizer("emp", "EMPLOYEE_ID", "(?<![A-Z0-9])EMP[0-9]{5}(?![0-9])", score=0.8)
    text = "id EMP12345, EMP1234"
    findings = Analyzer(plugins=[rec]).analyze(text)
    assert [(f.entity, f.value_in(text), f.score) for f in findings] == [
        ("EMPLOYEE_ID", "EMP12345", 0.8)
    ]
    assert findings[0].reasons == ("plugin:emp", "pattern")


def test_pattern_recognizer_ignore_case_flag() -> None:
    rec = PatternRecognizer("emp", "EMPLOYEE_ID", "EMP[0-9]{5}", flags=["IGNORECASE"])
    assert len(Analyzer(plugins=[rec]).analyze("emp12345")) == 1
    assert rec.entities == ("EMPLOYEE_ID",)


@pytest.mark.parametrize("pattern", ["(a+)+$", "(?i)emp", "(x)\\1", "[0-9]+"])
def test_pattern_recognizer_rejects_unsafe_patterns(pattern: str) -> None:
    with pytest.raises(UnsafePatternError):
        PatternRecognizer("emp", "EMPLOYEE_ID", pattern)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"entity": "employee"}, "entity"),
        ({"name": ""}, "name"),
        ({"score": 1.2}, "score"),
        ({"flags": ["MULTILINE"]}, "flag"),
    ],
)
def test_pattern_recognizer_validates_options(kwargs: dict[str, object], message: str) -> None:
    options: dict[str, object] = {"name": "emp", "entity": "EMPLOYEE_ID", "pattern": "EMP[0-9]{5}"}
    options.update(kwargs)
    with pytest.raises(ConfigurationError, match=message):
        PatternRecognizer(**options)  # type: ignore[arg-type]


def test_pattern_recognizer_skips_empty_matches() -> None:
    rec = PatternRecognizer("opt", "OPTIONAL", "x?")
    assert list(rec.analyze("abc")) == []
