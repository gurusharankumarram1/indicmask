"""Finding: the raw value is only reachable through value_in or to_dict(include_value=True)."""

from __future__ import annotations

import dataclasses
import pickle

import pytest

from indicmask import Analyzer, Finding
from indicmask.errors import ConfigurationError

TEXT = "mob 98765 43210"


def _finding() -> Finding:
    (finding,) = Analyzer().analyze(TEXT)
    return finding


def test_fields_and_value_in() -> None:
    finding = _finding()
    assert (finding.entity, finding.start, finding.end) == ("PHONE", 4, 15)
    assert finding.recognizer_id == "phone.default"
    assert finding.value_in(TEXT) == "98765 43210"


def test_finding_is_frozen() -> None:
    finding = _finding()
    with pytest.raises(dataclasses.FrozenInstanceError):
        finding.start = 0  # type: ignore[misc]


def test_to_dict_leaves_out_the_value_by_default() -> None:
    assert _finding().to_dict() == {
        "entity": "PHONE",
        "start": 4,
        "end": 15,
        "score": 1.0,
        "reasons": ["recognizer:phone.default", "validator:mobile", "context:mob"],
        "recognizer_id": "phone.default",
    }


def test_to_dict_with_value_needs_the_text() -> None:
    finding = _finding()
    assert finding.to_dict(include_value=True, text=TEXT)["value"] == "98765 43210"
    assert "value" not in finding.to_dict(text=TEXT)
    with pytest.raises(ConfigurationError, match="text"):
        finding.to_dict(include_value=True)


def test_to_dict_without_text_explains_the_fix_and_leaks_no_value() -> None:
    finding = _finding()
    with pytest.raises(ConfigurationError) as caught:
        finding.to_dict(include_value=True)
    message = str(caught.value)
    assert message == "include_value=True needs the analyzed text: pass text=..."
    for leaked in ("98765", "43210", TEXT):
        assert leaked not in message
        assert leaked not in repr(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_value_in_checks_the_text_is_long_enough() -> None:
    with pytest.raises(ConfigurationError, match="text"):
        _finding().value_in("short")


def test_equality_hash_and_pickle_do_not_involve_the_value() -> None:
    first = _finding()
    same_span_other_text = Analyzer().analyze("mob 91234 56789")[0]
    assert first == same_span_other_text
    assert hash(first) == hash(same_span_other_text)
    assert pickle.loads(pickle.dumps(first)) == first
