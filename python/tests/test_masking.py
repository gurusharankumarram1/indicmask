"""Masking strategies, canonical values, keys and records."""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from indicmask import Analyzer, ConfigurationError, Masker, MaskResult, Session
from indicmask.masking import STRATEGIES, canonical, partial

SECRET = "test-secret-for-unit-tests-only-0123456789"
SPOKEN_PHONE = "nau aath saat chhe paanch chaar teen do ek shunya"
ANALYZER = Analyzer()


def masker(strategy: str = "pseudonym", **kwargs: object) -> Masker:
    return Masker(ANALYZER, strategy=strategy, secret=SECRET, **kwargs)  # type: ignore[arg-type]


def masked(text: str, strategy: str = "pseudonym", **kwargs: object) -> str:
    return masker(strategy, **kwargs).mask(text).text


# --- canonical values -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("entity", "value", "expected"),
    [
        ("PHONE", "98765 43210", "9876543210"),
        ("PHONE", "+91-98765 43210", "9876543210"),
        ("PHONE", "098765 43210", "9876543210"),
        ("PHONE", "९८७६५४३२१०", "9876543210"),
        ("PHONE", "98765 432I0", "9876543210"),  # look-alike letter
        ("PHONE", "98765 43210", "9876543210"),
        ("AADHAAR", "2345-6789-0124", "234567890124"),
        ("AADHAAR", "४९८७ १२३४ ५६७९", "498712345679"),
        ("CARD", "4111 1111 1111 1111", "4111111111111111"),
        ("PINCODE", "560 001", "560001"),
        ("BANK_ACCOUNT", "1234 5678 90", "1234567890"),
        ("ABHA", "12-3456-7890-1234", "12345678901234"),
        ("AADHAAR_VID", "9876 5432 1012 3456", "9876543210123456"),
        ("EMAIL", " Ravi.Kumar@Example.COM ", "ravi.kumar@example.com"),
        ("UPI", "Ravi@OKAXIS", "ravi@okaxis"),
        ("PAN", "abcpe 1234f", "ABCPE1234F"),
        ("GSTIN", "27aapfu0939f-1zv", "27AAPFU0939F1ZV"),
        ("IFSC", "sbin 0001234", "SBIN0001234"),
        ("VEHICLE", "mh-12-ab-1234", "MH12AB1234"),
        ("VEHICLE", "MH 12 AB 1234", "MH12AB1234"),
        ("DRIVING_LICENCE", "MH12 2015 0012345", "MH122015 0012345".replace(" ", "")),
        ("VOTER_ID", "abc 1234567", "ABC1234567"),
        ("PASSPORT", "k-1234567", "K1234567"),
        ("DOB", "12/05/1990", "1990-05-12"),
        ("DOB", "12-5-1990", "1990-05-12"),
        ("DOB", "12 May 1990", "1990-05-12"),
        ("DOB", "May 12th, 1990", "1990-05-12"),
        ("DOB", "१२ मई १९९०", "1990-05-12"),
        ("DOB", "31/02/1990", "31/02/1990"),  # not a real date: kept as text
        ("DOB", "sometime  soon", "SOMETIME SOON"),
        ("NAME", "ramesh   kumar", "RAMESH KUMAR"),
        ("NAME", " रमेश कुमार ", "रमेश कुमार"),
        ("CUSTOM_ID", "ab-12  cd", "AB-12 CD"),
    ],
)
def test_canonical_values(entity: str, value: str, expected: str) -> None:
    assert canonical(entity, value) == expected


def test_canonical_spoken_values_are_their_digits() -> None:
    assert canonical("PHONE", SPOKEN_PHONE, spoken=True) == "9876543210"
    assert canonical("PHONE", "nau eight 7 6 5 4 3 2 1 zero", spoken=True) == "9876543210"
    assert canonical("PHONE", "nine one " + SPOKEN_PHONE, spoken=True) == "9876543210"
    assert canonical("AADHAAR", "do teen chaar paanch chhe saat aath nau zero ek do chaar",
                     spoken=True) == "234567890124"  # fmt: skip
    assert canonical("PHONE", "नौ आठ सात छह पांच चार तीन दो एक शून्य", spoken=True) == "9876543210"
    # Without number words, the digits are used as they are.
    assert canonical("PHONE", "98765 43210", spoken=True) == "9876543210"


# --- partial ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entity", "value", "expected"),
    [
        ("AADHAAR", "2345 6789 0124", "XXXX XXXX 0124"),
        ("AADHAAR", "४९८७ १२३४ ५६७९", "XXXX XXXX ५६७९"),
        ("PHONE", "+91-98765 43210", "+XX-XXXXX X3210"),
        ("PAN", "ABCPE1234F", "XXXXXX234F"),
        ("BANK_ACCOUNT", "123456789", "XXXXXXX89"),  # 9 characters: last 2
        ("BANK_ACCOUNT", "1234567890", "XXXXXX7890"),  # 10 characters: last 4
        ("PINCODE", "560001", "XXXX01"),
        ("VEHICLE", "MH 12 AB 1234", "XX XX XX 1234"),
        ("DOB", "12/05/1990", "XX/XX/XX90"),
        ("DOB", "12 मार्च 1990", "XX XXXXX 1990"),
        ("CUSTOM_ID", "AB12", "XX12"),
        ("CUSTOM_ID", "AB1", "XX1"),  # never more than half
        ("CUSTOM_ID", "7", "X"),
        ("PHONE", "98765\u200b43210", "XXXXXX3210"),  # invisible characters are dropped
        ("EMAIL", "Ravi.Kumar@example.com", "R***@example.com"),
        ("UPI", "ravi@okaxis", "r***@okaxis"),
        ("EMAIL", "no-at-sign-here", "XX-XX-XXXX-here"),
        ("NAME", "Ramesh Kumar", "R. K."),
        ("NAME", "रमेश  कुमार", "र. क."),
    ],
)
def test_partial(entity: str, value: str, expected: str) -> None:
    assert partial(entity, value) == expected


def test_partial_of_spoken_numbers_uses_their_digits() -> None:
    assert partial("PHONE", SPOKEN_PHONE, spoken=True) == "XXXXXX3210"


# --- strategies through Masker --------------------------------------------------------

TEXT = "Ravi ka mobile 98765 43210 aur aadhaar 2345 6789 0124 hai"


def test_redact_with_default_and_custom_labels() -> None:
    assert masked(TEXT, "redact") == "Ravi ka mobile [PHONE] aur aadhaar [AADHAAR] hai"
    assert masked(TEXT, "redact", label="<<{entity}>>") == (
        "Ravi ka mobile <<PHONE>> aur aadhaar <<AADHAAR>> hai"
    )
    assert masked(TEXT, "redact", label="{entity}/{entity}").count("PHONE/PHONE") == 1
    assert masked(TEXT, "redact", label="[hidden {0}]") == (
        "Ravi ka mobile [hidden {0}] aur aadhaar [hidden {0}] hai"
    )


@pytest.mark.parametrize("label", [3, b"[x]", "x" * 101])
def test_bad_labels_are_rejected(label: object) -> None:
    with pytest.raises(ConfigurationError, match="label"):
        masker("redact", label=label)


def test_label_of_100_characters_is_allowed() -> None:
    assert masked("98765 43210", "redact", label="x" * 100) == "x" * 100


def test_partial_strategy() -> None:
    assert masked(TEXT, "partial") == "Ravi ka mobile XXXXX X3210 aur aadhaar XXXX XXXX 0124 hai"


def test_pseudonym_strategy() -> None:
    assert masked(TEXT) == "Ravi ka mobile <PHONE_1> aur aadhaar <AADHAAR_1> hai"


def _hash(entity: str, canonical_value: str) -> str:
    message = f"hash:{entity}:{canonical_value}".encode()
    return hmac.new(SECRET.encode(), message, hashlib.sha256).hexdigest()[:12]


def test_hash_strategy_is_a_keyed_hmac() -> None:
    expected = (
        f"Ravi ka mobile PHONE_{_hash('PHONE', '9876543210')} aur aadhaar "
        f"AADHAAR_{_hash('AADHAAR', '234567890124')} hai"
    )
    assert masked(TEXT, "hash") == expected


def test_hash_depends_on_the_key_and_the_entity() -> None:
    other = Masker(ANALYZER, strategy="hash", secret="another-secret-for-unit-tests-0123456789")
    assert other.mask(TEXT).text != masked(TEXT, "hash")
    as_bytes = Masker(ANALYZER, strategy="hash", secret=SECRET.encode())
    assert as_bytes.mask(TEXT).text == masked(TEXT, "hash")


def test_fake_strategy_keeps_the_layout_and_is_deterministic() -> None:
    out = masked(TEXT, "fake")
    assert out == masked(TEXT, "fake")
    match = re.fullmatch(r"Ravi ka mobile ([6-9][0-9]{4} [0-9]{5}) aur aadhaar ([2-9][0-9]{3} "
                         r"[0-9]{4} [0-9]{4}) hai", out)  # fmt: skip
    assert match, out
    assert match.group(1) != "98765 43210"
    assert match.group(2) != "2345 6789 0124"


def test_per_entity_strategies() -> None:
    m = masker("redact", per_entity={"PHONE": "partial", "AADHAAR": "pseudonym"})
    assert m.mask(TEXT).text == "Ravi ka mobile XXXXX X3210 aur aadhaar <AADHAAR_1> hai"
    assert m.strategy == "redact"
    assert dict(m.per_entity) == {"PHONE": "partial", "AADHAAR": "pseudonym"}
    assert m.strategy_for("PHONE") == "partial"
    assert m.strategy_for("EMAIL") == "redact"


# --- same value, any format -------------------------------------------------------------

FORMS = (
    "mob 98765 43210, +91-9876543210, mobile ९८७६५४३२१० aur phone 098765-43210, "
    f"mera number {SPOKEN_PHONE} hai"
)


def test_same_value_in_any_format_gets_the_same_pseudonym() -> None:
    out = masked(FORMS)
    assert out.count("<PHONE_1>") == 5, out
    assert "<PHONE_2>" not in out


@pytest.mark.parametrize("strategy", ["hash", "fake"])
def test_same_value_in_any_format_gets_the_same_hash_or_fake(strategy: str) -> None:
    result = masker(strategy).mask(FORMS)
    values = [
        canonical("PHONE", result.text[f.start : f.end])
        for f in Analyzer().analyze(result.text)
        if f.entity == "PHONE"
    ] if strategy == "fake" else re.findall(r"PHONE_[0-9a-f]{12}", result.text)  # fmt: skip
    assert len(values) == 5, result.text
    assert len(set(values)) == 1


def test_same_aadhaar_in_any_script_gets_the_same_pseudonym() -> None:
    out = masked("aadhaar 4987 1234 5679, 4987-1234-5679, ४९८७ १२३४ ५६७९")
    assert out == "aadhaar <AADHAAR_1>, <AADHAAR_1>, <AADHAAR_1>"


def test_names_in_any_case_get_the_same_pseudonym() -> None:
    out = masked("Mr Ramesh Kumar called. Customer name: RAMESH KUMAR")
    assert out == "Mr <NAME_1> called. Customer name: <NAME_1>"


# --- results ---------------------------------------------------------------------------


def test_mask_result_holds_findings_and_counts() -> None:
    result = masker().mask(TEXT + " aur 91234 56789")
    assert isinstance(result, MaskResult)
    assert result.findings == ANALYZER.analyze(TEXT + " aur 91234 56789")
    assert dict(result.stats) == {"PHONE": 2, "AADHAAR": 1}
    with pytest.raises(TypeError):
        result.stats["PHONE"] = 0  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.text = "changed"  # type: ignore[misc]


def test_text_without_findings_is_returned_unchanged() -> None:
    result = masker("fake").mask("koi personal data nahi")
    assert result.text == "koi personal data nahi"
    assert result.findings == []
    assert dict(result.stats) == {}


def test_without_a_session_each_call_starts_fresh() -> None:
    m = masker()
    assert m.mask("98765 43210").text == "<PHONE_1>"
    assert m.mask("91234 56789").text == "<PHONE_1>"


def test_a_session_spans_calls() -> None:
    m, session = masker(), Session()
    assert m.mask("98765 43210", session=session).text == "<PHONE_1>"
    assert m.mask("91234 56789 98765 43210", session=session).text == "<PHONE_2> <PHONE_1>"
    assert session.unmask("<PHONE_2>") == "91234 56789"


def test_a_session_is_only_used_for_pseudonyms() -> None:
    session = Session()
    assert masker("redact").mask(TEXT, session=session).text.count("[") == 2
    assert len(session) == 0


@pytest.mark.parametrize("text", [b"98765 43210", None, 5])
def test_mask_needs_text(text: object) -> None:
    with pytest.raises(TypeError, match=r"^text must be a str$"):
        masker().mask(text)  # type: ignore[arg-type]


def test_mask_needs_a_real_session() -> None:
    with pytest.raises(TypeError, match=r"^session must be a Session$"):
        masker().mask(TEXT, session={})  # type: ignore[arg-type]


FILLER = st.text(alphabet="abcdefghij klmnop,.:-", max_size=15)
PIECES = st.sampled_from(["98765 43210", "2345 6789 0124", "ravi@example.com", "ABCPE1234F"])


@settings(max_examples=150, deadline=None)
@given(st.lists(st.one_of(PIECES, FILLER), max_size=10), st.sampled_from(STRATEGIES))
def test_text_outside_findings_is_unchanged(parts: list[str], strategy: str) -> None:
    text = " ".join(parts)
    result = masker(strategy).mask(text)
    rebuilt, last = [], 0
    out = result.text
    for finding in result.findings:
        rebuilt.append(text[last : finding.start])
        last = finding.end
    rebuilt.append(text[last:])
    position = 0
    for piece in rebuilt:
        found = out.find(piece, position)
        assert found >= position
        position = found + len(piece)
    assert out.startswith(rebuilt[0])
    assert out.endswith(rebuilt[-1])
