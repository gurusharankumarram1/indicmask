"""The masking data of the spec: placeholder text, labels and fake-value word lists."""

from __future__ import annotations

import copy
import json
import re
from typing import Any

import pytest
from helpers import REPO_ROOT

from indicmask._spec_sections import masking_section
from indicmask.errors import SpecValidationError
from indicmask.spec import load_spec, masking_data

DATA = json.loads((REPO_ROOT / "spec" / "masking.json").read_text(encoding="utf-8"))


def test_packaged_masking_data_loads() -> None:
    data = masking_data()
    assert "<PHONE_1>" in data.placeholder_instruction
    assert data.redact_label == "[{entity}]"
    assert data.hash_hex_chars == 12
    assert data.local_prefix == "user"
    assert data.local_digits == 6
    assert data.email_domain == "example.com"
    assert data.upi_provider == "example"
    assert (data.birth_year_min, data.birth_year_max) == (1950, 2005)
    assert (data.licence_year_min, data.licence_year_max) == (1990, 2020)
    assert (data.bharat_year_min, data.bharat_year_max) == (21, 24)
    assert len(data.latin_first) >= 8
    assert len(data.devanagari_last) >= 8


def test_fake_names_are_names_the_analyzer_would_keep() -> None:
    spec = load_spec()
    data = masking_data()
    words = spec.names.words
    enders = {
        w.lower()
        for lexicon in spec.lexicons
        for w in (
            *lexicon.stopwords,
            *lexicon.non_names,
            *lexicon.business_words,
            *lexicon.place_words,
            *lexicon.place_suffixes,
            *lexicon.honorifics,
        )
    }
    for name in (*data.latin_first, *data.latin_last):
        assert re.fullmatch(words["capitalized"], name), name
        assert name.lower() not in enders, name
    for name in (*data.devanagari_first, *data.devanagari_last):
        assert re.fullmatch(words["devanagari"], name), name
        assert name not in enders, name


def _broken(change: Any) -> dict[str, Any]:
    data: dict[str, Any] = copy.deepcopy(DATA)
    change(data)
    return data


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(redact_label="[ENTITY]"), "redact_label"),
        (lambda d: d.update(hash_hex_chars=4), "hash_hex_chars"),
        (lambda d: d.update(hash_hex_chars=65), "hash_hex_chars"),
        (lambda d: d.update(placeholder_instruction=3), "placeholder_instruction"),
        (lambda d: d["fake"]["birth_years"].update(min=2010), "birth_years"),
        (lambda d: d["fake"]["licence_years"].update(max=1980), "licence_years"),
        (lambda d: d["fake"]["bharat_years"].update(min=20), "bharat_years"),
        (lambda d: d["fake"]["names"]["latin"].update(first=[]), "first"),
        (lambda d: d["fake"]["names"].pop("devanagari"), "devanagari"),
        (lambda d: d["fake"].update(local_digits=2), "local_digits"),
        (lambda d: d.pop("fake"), "fake"),
    ],
)
def test_broken_masking_data_is_rejected(change: Any, message: str) -> None:
    with pytest.raises(SpecValidationError, match=message):
        masking_section(_broken(change))


def test_masking_data_must_be_an_object() -> None:
    with pytest.raises(SpecValidationError, match="must be an object"):
        masking_section([])
