"""The shared spec: schema validity, pattern safety and loader error handling."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest
from helpers import REPO_ROOT

from indicmask import spec as spec_module
from indicmask._regex_check import Parser, check_pattern, width
from indicmask.errors import SpecValidationError
from indicmask.spec import Lexicon, load_spec, parse_spec, validator_data
from indicmask.validators import VALIDATORS

SPEC_DIR = REPO_ROOT / "spec"


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


RECOGNIZERS = _json(SPEC_DIR / "recognizers.json")


@pytest.mark.parametrize(
    ("data_file", "schema_file"),
    [
        ("recognizers.json", "recognizers.schema.json"),
        ("validators.json", "validators.schema.json"),
        ("masking.json", "masking.schema.json"),
        *[
            (f"lexicon/{p.name}", "lexicon.schema.json")
            for p in (SPEC_DIR / "lexicon").glob("*.json")
        ],
        *[
            (f"numbers/{p.name}", "numbers.schema.json")
            for p in (SPEC_DIR / "numbers").glob("*.json")
        ],
    ],
)
def test_spec_files_match_their_schema(data_file: str, schema_file: str) -> None:
    schema = _json(SPEC_DIR / schema_file)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(_json(SPEC_DIR / data_file))


@pytest.mark.parametrize("entry", RECOGNIZERS["recognizers"], ids=lambda e: e["id"])
def test_every_pattern_is_safe(entry: dict[str, Any]) -> None:
    check_pattern(entry["pattern"], ignore_case="IGNORECASE" in entry["flags"])


@pytest.mark.parametrize("entry", RECOGNIZERS["recognizers"], ids=lambda e: e["id"])
def test_max_len_covers_the_longest_possible_match(entry: dict[str, Any]) -> None:
    assert width(Parser(entry["pattern"]).parse())[1] <= entry["max_len"]


@pytest.mark.parametrize("entry", RECOGNIZERS["recognizers"], ids=lambda e: e["id"])
def test_numeric_ids_use_explicit_boundaries(entry: dict[str, Any]) -> None:
    assert entry["pattern"].startswith("(?<![A-Za-z0-9")
    assert "(?![A-Za-z0-9" in entry["pattern"]


def test_recognizers_reference_known_validators() -> None:
    names = {e["validator"] for e in RECOGNIZERS["recognizers"]} - {None}
    assert names <= set(VALIDATORS)


def test_context_dependent_recognizers_have_context_words() -> None:
    spec = load_spec()
    keys = {key for lexicon in spec.lexicons for key, words in lexicon.context.items() if words}
    for recognizer in spec.recognizers:
        if recognizer.requires_context:
            assert recognizer.context_key in keys, recognizer.id


def test_every_entity_from_the_entity_list_is_defined() -> None:
    entities = {r.entity for r in load_spec().recognizers}
    assert entities == {
        "AADHAAR", "AADHAAR_VID", "PAN", "GSTIN", "PHONE", "EMAIL", "UPI", "CARD", "IFSC",
        "BANK_ACCOUNT", "VEHICLE", "DRIVING_LICENCE", "VOTER_ID", "PASSPORT", "ABHA",
        "PINCODE", "DOB",
    }  # fmt: skip


def test_loaded_spec_matches_the_repository_copy() -> None:
    spec = load_spec()
    assert [r.id for r in spec.recognizers] == [e["id"] for e in RECOGNIZERS["recognizers"]]
    assert spec.defaults.threshold == RECOGNIZERS["defaults"]["threshold"]
    assert spec.defaults.context_boost == 0.35
    assert (spec.defaults.context_before, spec.defaults.context_after) == (60, 25)
    assert [lexicon.language for lexicon in spec.lexicons] == ["en", "hi", "hinglish"]
    assert [numbers.language for numbers in spec.numbers] == ["en", "hi", "hinglish"]


def test_every_month_name_is_matched_by_the_date_patterns() -> None:
    by_id = {e["id"]: e for e in RECOGNIZERS["recognizers"]}
    day_month = re.compile(by_id["dob.day_month"]["pattern"], re.IGNORECASE)
    month_day = re.compile(by_id["dob.month_day"]["pattern"], re.IGNORECASE)
    for name in validator_data()["months"]:
        for spelling in (name, name.upper()):
            assert day_month.fullmatch(f"12 {spelling} 1990"), name
            assert month_day.fullmatch(f"{spelling} 12, 1990"), name


def test_numeric_date_pattern_shapes() -> None:
    by_id = {e["id"]: e for e in RECOGNIZERS["recognizers"]}
    numeric = re.compile(by_id["dob.numeric"]["pattern"])
    for text in ("12/05/1990", "1/5/1990", "12-05-1990", "12.05.1990", "1990-05-12"):
        assert numeric.fullmatch(text), text
    for text in ("12/05-1990", "12/05/90", "123/05/1990", "1990/05/12"):
        assert not numeric.fullmatch(text), text


# --- loader error handling ---------------------------------------------------


def _bad(mutate: Any) -> dict[str, Any]:
    data: dict[str, Any] = copy.deepcopy(RECOGNIZERS)
    mutate(data)
    return data


def _first(data: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = data["recognizers"][0]
    return entry


BROKEN = [
    (lambda d: d.clear(), "missing field 'recognizers'"),
    (lambda d: d.update(recognizers={}), "wrong type"),
    (lambda d: d["recognizers"].append(7), "must be an object"),
    (lambda d: _first(d).pop("pattern"), "missing field 'pattern'"),
    (lambda d: _first(d).update(group="0"), "wrong type"),
    (lambda d: _first(d).update(max_len=True), "wrong type"),
    (lambda d: _first(d).update(requires_context=1), "wrong type"),
    (lambda d: _first(d).update(flags=["MULTILINE"]), "unknown flag"),
    (lambda d: _first(d).update(trigger="always"), "unknown trigger"),
    (lambda d: _first(d).update(postprocess="trim"), "postprocess"),
    (lambda d: _first(d).update(base_score=1.5), "between 0 and 1"),
    (lambda d: _first(d).update(validator=3), "wrong type"),
    (lambda d: d["recognizers"].append(copy.deepcopy(_first(d))), "unique"),
    (lambda d: d.update(defaults=None), "defaults"),
    (lambda d: d["defaults"].pop("context_after"), "context_after"),
    (lambda d: d["defaults"].update(threshold=-0.1), "between 0 and 1"),
]


@pytest.mark.parametrize(("mutate", "message"), BROKEN)
def test_parse_spec_rejects_broken_data(mutate: Any, message: str) -> None:
    with pytest.raises(SpecValidationError, match=re.escape(message)):
        parse_spec(_bad(mutate), ())


def test_parse_spec_rejects_non_object() -> None:
    with pytest.raises(SpecValidationError, match="top level"):
        parse_spec([], ())


def test_optional_fields_may_be_null() -> None:
    data = _bad(lambda d: _first(d).update(validator=None, context_key=None))
    spec = parse_spec(data, (Lexicon("en", {}),))
    assert spec.recognizers[0].validator is None
    assert spec.recognizers[0].context_key is None
    assert spec.lexicons[0].language == "en"


LEXICON = {
    "language": "xx",
    "review": "approved",
    "context": {"PHONE": ["fon"]},
    "honorifics": ["Sr"],
    "name_cues": {"self_intro": ["mi nombre es"], "form_fields": ["nombre:"]},
    "stopwords": ["y"],
    "non_names": ["lanka"],
    "business_words": ["traders"],
}


def test_optional_place_words() -> None:
    legacy = spec_module._lexicon(LEXICON, "xx.json")
    current = spec_module._lexicon({**LEXICON, "place_words": ["library"]}, "xx.json")
    assert legacy is not None
    assert legacy.place_words == ()
    assert current is not None
    assert current.place_words == ("library",)
    assert legacy.business_words == current.business_words == ("traders",)
    with pytest.raises(SpecValidationError, match="place_words"):
        spec_module._lexicon({**LEXICON, "place_words": "library"}, "xx.json")


def test_lexicon_parsing() -> None:
    approved = LEXICON
    assert spec_module._lexicon(approved, "xx.json") == Lexicon(
        "xx",
        {"PHONE": ("fon",)},
        ("Sr",),
        ("mi nombre es",),
        ("nombre:",),
        ("y",),
        ("lanka",),
        ("traders",),
    )
    assert spec_module._lexicon({**approved, "review": "pending"}, "xx.json") is None
    with pytest.raises(SpecValidationError, match="list of words"):
        spec_module._lexicon({**approved, "context": {"PHONE": [""]}}, "xx.json")
    with pytest.raises(SpecValidationError, match="list of words"):
        spec_module._lexicon({**approved, "context": {"PHONE": "fon"}}, "xx.json")
    with pytest.raises(SpecValidationError, match="must be an object"):
        spec_module._lexicon([], "xx.json")
    with pytest.raises(SpecValidationError, match="list of words"):
        spec_module._lexicon({**approved, "stopwords": ["y", 3]}, "xx.json")
    with pytest.raises(SpecValidationError, match="'non_names' has the wrong type"):
        spec_module._lexicon({**approved, "non_names": "lanka"}, "xx.json")
    with pytest.raises(SpecValidationError, match="list of words"):
        spec_module._lexicon({**approved, "non_names": [""]}, "xx.json")
    with pytest.raises(SpecValidationError, match="'business_words' has the wrong type"):
        spec_module._lexicon({**approved, "business_words": "traders"}, "xx.json")
    with pytest.raises(SpecValidationError, match="missing field 'business_words'"):
        spec_module._lexicon(
            {k: v for k, v in approved.items() if k != "business_words"}, "xx.json"
        )
    with pytest.raises(SpecValidationError, match="name_cues"):
        spec_module._lexicon({**approved, "name_cues": {"self_intro": []}}, "xx.json")
    with pytest.raises(SpecValidationError, match="missing field 'honorifics'"):
        spec_module._lexicon({k: v for k, v in approved.items() if k != "honorifics"}, "xx.json")


DIGIT_WORDS = {str(d): [f"d{d}"] for d in range(10)}
NUMBERS: dict[str, Any] = {
    "language": "xx",
    "review": "approved",
    "digits": DIGIT_WORDS,
    "multipliers": {"2": ["dos"], "3": ["tres"]},
    "ambiguous": ["d1"],
    "fillers": ["y"],
}


def test_number_words_parsing() -> None:
    parsed = spec_module._numbers(NUMBERS, "xx.json")
    assert parsed is not None
    assert parsed.digits["d7"] == "7"
    assert parsed.multipliers == {"dos": 2, "tres": 3}
    assert parsed.ambiguous == frozenset({"d1"})
    assert parsed.fillers == ("y",)
    assert spec_module._numbers({**NUMBERS, "review": "pending"}, "xx.json") is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"digits": {"0": ["a"]}}, "digits 0-9"),
        ({"digits": {**DIGIT_WORDS, "1": "d1"}}, "list of words"),
        ({"multipliers": {"2": ["dos"]}}, "multipliers 2 and 3"),
        ({"ambiguous": ["unknown"]}, "ambiguous"),
        ({"fillers": "y"}, "wrong type"),
    ],
)
def test_number_words_reject_broken_data(change: dict[str, Any], message: str) -> None:
    with pytest.raises(SpecValidationError, match=message):
        spec_module._numbers({**NUMBERS, **change}, "xx.json")


def test_name_and_transcript_sections_are_parsed() -> None:
    spec = load_spec()
    assert spec.names.max_words == 3
    assert [cue.cue for cue in spec.names.cues] == ["honorifics", "self_intro", "form_fields"]
    assert spec.transcript.max_tokens == 40
    assert spec.transcript.min_tokens_auto == 6
    assert spec.transcript.ambiguous_min_tokens == 4
    assert [t.entity for t in spec.transcript.targets] == ["PHONE", "AADHAAR", "CARD", "PINCODE"]


def test_transcript_targets_are_consistent() -> None:
    spec = load_spec()
    keys = {key for lexicon in spec.lexicons for key in lexicon.context}
    entities = {r.entity for r in spec.recognizers}
    for target in spec.transcript.targets:
        check_pattern(target.digits)
        assert target.validator is None or target.validator in VALIDATORS
        assert target.context_key in keys
        assert target.entity in entities


def test_every_language_has_number_words_and_name_cues() -> None:
    spec = load_spec()
    for numbers in spec.numbers:
        assert set(numbers.digits.values()) == set("0123456789"), numbers.language
    cues = {lex.language: lex.self_intro for lex in spec.lexicons}
    assert all(cues.values())


SECTION_BROKEN = [
    (lambda d: d.pop("names"), "missing field 'names'"),
    (lambda d: d["names"].update(max_words=0), "max_words"),
    (lambda d: d["names"]["cues"][0].update(cue="nickname"), "unknown cue"),
    (lambda d: d["names"]["cues"][0].update(latin="title"), "unknown word kind"),
    (lambda d: d["names"]["cues"].append(copy.deepcopy(d["names"]["cues"][0])), "unique"),
    (lambda d: d["names"]["words"].pop("devanagari"), "devanagari"),
    (lambda d: d.pop("transcript"), "missing field 'transcript'"),
    (lambda d: d["transcript"].update(max_tokens=0), "max_tokens"),
    (lambda d: d["transcript"]["targets"][0].update(base_score=2), "between 0 and 1"),
    (lambda d: d["transcript"]["targets"].append(7), "must be an object"),
    (lambda d: d["transcript"].update(filler_marks=""), "filler_marks"),
]


@pytest.mark.parametrize(("mutate", "message"), SECTION_BROKEN)
def test_parse_spec_rejects_broken_sections(mutate: Any, message: str) -> None:
    with pytest.raises(SpecValidationError, match=re.escape(message)):
        parse_spec(_bad(mutate), ())


def test_unreadable_spec_file_raises_spec_error() -> None:
    with pytest.raises(SpecValidationError, match="cannot read spec file"):
        spec_module._read_json("missing.json")


def test_validator_data_requires_a_data_object(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(spec_module, "_read_json", lambda _name: {"validators": {}})
    spec_module.validator_data.cache_clear()
    try:
        with pytest.raises(SpecValidationError, match="data"):
            spec_module.validator_data()
    finally:
        monkeypatch.undo()
        spec_module.validator_data.cache_clear()
    assert spec_module.validator_data()["pan_holder_types"]
