"""The transcript generator: seeded spoken numbers in three languages, and negatives."""

from __future__ import annotations

import spoken_numbers as spoken

from indicmask.transcript import spoken_digits
from indicmask.validators import VALIDATORS


def test_generator_is_deterministic() -> None:
    assert spoken.generate(50, seed=7) == spoken.generate(50, seed=7)
    assert spoken.generate(50, seed=7) != spoken.generate(50, seed=8)


def test_generator_mixes_languages_entities_and_negatives() -> None:
    samples = spoken.generate(600, seed=1)
    entities = {e for s in samples for e, _, _ in s.expected}
    assert entities == {"PHONE", "AADHAAR", "CARD", "PINCODE"}
    negatives = [s for s in samples if not s.expected]
    assert 0.2 <= len(negatives) / len(samples) <= 0.4
    assert any("न" <= ch <= "ह" for s in samples for ch in s.text)  # Hindi
    assert any(" hai" in s.text for s in samples)  # Hinglish


def test_generated_positives_are_valid_numbers() -> None:
    checks = {"PHONE": "mobile", "AADHAAR": "aadhaar_verhoeff", "CARD": "luhn"}
    for sample in spoken.generate(300, seed=3):
        for entity, start, end in sample.expected:
            digits = spoken_digits(sample.text[start:end])
            assert digits is not None, sample.text
            if entity in checks:
                assert VALIDATORS[checks[entity]](digits), sample.text
