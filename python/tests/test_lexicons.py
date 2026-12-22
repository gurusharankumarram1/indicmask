"""English, Hindi and Hinglish word lists: context words work the same in every language."""

from __future__ import annotations

import json
from typing import Any

import pytest
from helpers import REPO_ROOT

from indicmask import Analyzer
from indicmask.spec import load_spec

LEXICON_DIR = REPO_ROOT / "spec" / "lexicon"
ANALYZER = Analyzer()


def _lexicon(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((LEXICON_DIR / f"{name}.json").read_text(encoding="utf-8"))
    return data


def test_three_languages_ship_and_load() -> None:
    assert sorted(p.stem for p in LEXICON_DIR.glob("*.json")) == ["en", "hi", "hinglish"]
    assert [lexicon.language for lexicon in load_spec().lexicons] == ["en", "hi", "hinglish"]


@pytest.mark.parametrize("name", ["en", "hi"])
def test_every_context_key_has_words_in_english_and_hindi(name: str) -> None:
    keys = {r.context_key for r in load_spec().recognizers} - {None}
    assert keys <= set(_lexicon(name)["context"])


def test_hindi_words_are_devanagari_and_hinglish_words_are_latin() -> None:
    for words in _lexicon("hi")["context"].values():
        assert all(any("\u0900" <= ch <= "\u097f" for ch in w) for w in words), words
    for words in _lexicon("hinglish")["context"].values():
        assert all(w.isascii() for w in words), words


def test_word_lists_are_lowercase_where_case_does_not_matter() -> None:
    for name in ("en", "hi", "hinglish"):
        data = _lexicon(name)
        for words in data["context"].values():
            assert all(w == w.lower() for w in words)
        assert all(w == w.lower() for w in data["stopwords"])
        assert all(w == w.lower() for w in data["non_names"])
        assert all(w == w.lower() for w in data["business_words"])
        assert all(w == w.lower() for w in data.get("place_suffixes", ()))
        assert all(w == w.lower() for w in data.get("place_words", ()))
        assert not set(data["non_names"]) & {*data["business_words"], *data.get("place_words", ())}


@pytest.mark.parametrize(("language", "venue"), [("en", "library"), ("hi", "पुस्तकालय")])
def test_place_words_are_separate_from_business_words(language: str, venue: str) -> None:
    data = _lexicon(language)
    assert venue in data["place_words"]
    assert set(data["place_words"]).isdisjoint(data["business_words"])


def test_surnames_are_not_name_exclusions() -> None:
    # "Smt Kamla Nagar": nagar is a real surname, so it must not cancel a name.
    for name in ("en", "hi", "hinglish"):
        data = _lexicon(name)
        assert not {"nagar", "नगर"} & {
            *data["non_names"],
            *data["business_words"],
            *data.get("place_words", ()),
        }
        cues = data["name_cues"]
        assert all(w == w.lower() for w in cues["self_intro"] + cues["form_fields"])


@pytest.mark.parametrize(
    ("text", "entity", "word"),
    [
        ("आधार 2345 6789 0124", "AADHAAR", "आधार"),
        ("मेरा फ़ोन 98765 43210", "PHONE", "फ़ोन"),
        ("मेरा फोन 98765 43210", "PHONE", "फोन"),
        ("पैन ABCPE1234F", "PAN", "पैन"),
        ("जन्मतिथि 12/05/1990", "DOB", "जन्मतिथि"),
        ("खाता संख्या 123456789012", "BANK_ACCOUNT", "खाता संख्या"),
        ("पिनकोड 560001", "PINCODE", "पिनकोड"),
        ("पासपोर्ट J1234567", "PASSPORT", "पासपोर्ट"),
        ("मतदाता पहचान पत्र ABC1234567", "VOTER_ID", "मतदाता पहचान पत्र"),
    ],
)
def test_hindi_context_words(text: str, entity: str, word: str) -> None:
    (finding,) = ANALYZER.analyze(text)
    assert finding.entity == entity
    assert f"context:{word}" in finding.reasons


@pytest.mark.parametrize(
    ("text", "entity", "word"),
    [
        ("aadhar card 2345 6789 0124 hai", "AADHAAR", "aadhar card"),
        ("mera number 98765 43210 hai", "PHONE", "mera number"),
        ("khata number 123456789012 hai", "BANK_ACCOUNT", "khata number"),
        ("janam tithi 12/05/1990", "DOB", "janam tithi"),
        ("gaadi MH 12 AB 1234 hai", "VEHICLE", "gaadi"),
        ("matdata ABC1234567", "VOTER_ID", "matdata"),
    ],
)
def test_hinglish_context_words(text: str, entity: str, word: str) -> None:
    (finding,) = ANALYZER.analyze(text)
    assert finding.entity == entity
    assert f"context:{word}" in finding.reasons


@pytest.mark.parametrize(
    "text",
    [
        "पिनकोडवाला 560001",  # not a whole token
        "मेरापिनकोड 560001",
        "khatabook 123456789012",
    ],
)
def test_context_words_match_whole_tokens_only(text: str) -> None:
    assert ANALYZER.analyze(text) == []


@pytest.mark.parametrize("cue", ["epic", "epic number", "epic no"])
def test_epic_voter_context(cue: str) -> None:
    (finding,) = ANALYZER.analyze(f"{cue.upper()} ABC1234567")
    assert finding.entity == "VOTER_ID"
    assert f"context:{cue}" in finding.reasons
