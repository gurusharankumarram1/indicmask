"""Fake values: valid, in the same layout, deterministic per key, never the input."""

from __future__ import annotations

import hashlib
import hmac
import pickle
import re
from collections.abc import Callable

import pytest

from indicmask import IndicMaskError
from indicmask._fakes import FakeInput, fake_value
from indicmask._keys import ByteStream, Key, resolve_secret
from indicmask.masking import canonical
from indicmask.normalize import normalize_detailed
from indicmask.spec import load_spec, masking_data
from indicmask.validators import VALIDATORS, gstin_check_char, luhn_valid, verhoeff_valid

SECRET = b"fake-tests-secret-key-0123456789abcdef"
KEY = Key(SECRET)
OTHER = Key(b"another-fake-tests-key-0123456789abcdef")
SPEC = load_spec()
CHECKS = {r.entity: VALIDATORS[r.validator] for r in SPEC.recognizers if r.validator}
PATTERNS: dict[str, list[re.Pattern[str]]] = {}
for _r in SPEC.recognizers:
    flags = re.IGNORECASE if "IGNORECASE" in _r.flags else 0
    PATTERNS.setdefault(_r.entity, []).append(re.compile(_r.pattern, flags))


def fake(
    entity: str, value: str, key: Key = KEY, *, spoken: bool = False, keep: bool = False
) -> str:
    canon = canonical(entity, value, spoken=spoken)
    return fake_value(
        FakeInput(entity, value, canon, spoken),
        key,
        keep_categories=keep,
        canonical_of=lambda v: canonical(entity, v),
    )


def assert_valid_fake(entity: str, value: str, out: str) -> None:
    assert canonical(entity, out) != canonical(entity, value), (entity, value, out)
    if entity in CHECKS:
        assert CHECKS[entity](canonical(entity, out)), (entity, value, out)
    text = normalize_detailed(out, "strict").text
    if entity in PATTERNS:
        assert any(p.search(text) for p in PATTERNS[entity]), (entity, value, out)


def assert_same_layout(value: str, out: str) -> None:
    assert len(out) == len(value)
    for a, b in zip(value, out, strict=True):
        if not a.isalnum():
            assert a == b
        else:
            assert a.isdigit() == b.isdigit()
            if a.isdigit():
                assert ord(a) - int(a) == ord(b) - int(b)  # same digit script
            elif a.isascii():
                assert a.isupper() == b.isupper()


# --- entity by entity -------------------------------------------------------------------

LAYOUT_CASES = [
    ("AADHAAR", "2345 6789 0124"),
    ("AADHAAR", "2345-6789-0124"),
    ("AADHAAR", "४९८७ १२३४ ५६७९"),
    ("AADHAAR_VID", "9876 5432 1012 3458"),
    ("PHONE", "98765 43210"),
    ("PHONE", "+91-98765-43210"),
    ("PHONE", "०९८७६५४३२१०"),
    ("CARD", "4111 1111 1111 1111"),
    ("CARD", "5500-0000-0000-0004"),
    ("CARD", "3782 822463 10005"),
    ("PINCODE", "560 001"),
    ("BANK_ACCOUNT", "123456789012"),
    ("ABHA", "12-3456-7890-1234"),
    ("PAN", "ABCPE1234F"),
    ("GSTIN", "27AAPFU0939F1ZV"),
    ("IFSC", "SBIN0001234"),
    ("VEHICLE", "MH 12 AB 1234"),
    ("VEHICLE", "KA-05-MN-4321"),
    ("VEHICLE", "22 BH 1234 AA"),
    ("DRIVING_LICENCE", "MH12 2015 0012345"),
    ("VOTER_ID", "ABC1234567"),
    ("PASSPORT", "K1234567"),
    ("DOB", "12/05/1990"),
    ("DOB", "01-01-1985"),
    ("DOB", "1990-05-12"),
]


@pytest.mark.parametrize("keep", [False, True])
@pytest.mark.parametrize(("entity", "value"), LAYOUT_CASES)
def test_fakes_are_valid_and_keep_the_layout(entity: str, value: str, keep: bool) -> None:
    out = fake(entity, value, keep=keep)
    assert_valid_fake(entity, value, out)
    assert_same_layout(value, out)
    assert fake(entity, value, keep=keep) == out
    assert fake(entity, value, OTHER, keep=keep) != out


def test_categories_are_kept_on_request() -> None:
    assert fake("CARD", "4111 1111 1111 1111", keep=True)[0] == "4"
    assert fake("PAN", "ABCPE1234F", keep=True)[3] == "P"
    out = fake("GSTIN", "27AAPFU0939F1ZV", keep=True)
    assert out[:2] == "27"
    assert out[5] == "F"
    assert fake("VEHICLE", "MH 12 AB 1234", keep=True)[:2] == "MH"
    assert fake("VEHICLE", "22 BH 1234 AA", keep=True)[:5] == "22 BH"
    out = fake("DRIVING_LICENCE", "MH12 2015 0012345", keep=True)
    assert (out[:2], out[5:9]) == ("MH", "2015")


CATEGORY_CASES = [
    ("CARD", "4111 1111 1111 1111", lambda out: out[0]),
    ("PAN", "ABCPE1234F", lambda out: out[3]),
    ("GSTIN", "27AAPFU0939F1ZV", lambda out: (out[:2], out[5])),
    ("VEHICLE", "MH 12 AB 1234", lambda out: out[:2]),
    ("VEHICLE", "22 BH 1234 AA", lambda out: out[:2]),
    ("DRIVING_LICENCE", "MH12 2015 0012345", lambda out: (out[:2], out[5:9])),
]


@pytest.mark.parametrize(("entity", "value", "category"), CATEGORY_CASES)
def test_categories_are_not_kept_by_default(
    entity: str, value: str, category: Callable[[str], object]
) -> None:
    keys = [Key(SECRET + bytes([i])) for i in range(40)]
    outs = [fake(entity, value, key) for key in keys]
    assert len({category(out) for out in outs}) > 3, outs
    assert {category(out) for out in outs} != {category(value)}
    for out in outs:
        assert_valid_fake(entity, value, out)


def test_parts_needed_for_validity_stay() -> None:
    # Only +91 and 0 make a valid mobile prefix, so the prefix follows the layout.
    assert fake("PHONE", "+91 98765 43210").startswith("+91 ")
    assert fake("PHONE", "098765 43210").startswith("0")
    out = fake("GSTIN", "27AAPFU0939F1ZV")
    assert out[13] == "Z"
    assert out[12].isdigit()
    assert fake("GSTIN", "27AAPFU0939FKZV")[12].isalpha()
    assert fake("VEHICLE", "22 BH 1234 AA")[3:5] == "BH"
    data = masking_data()
    years = {int(fake("VEHICLE", "22 BH 1234 AA", Key(SECRET + bytes([i])))[:2]) for i in range(30)}
    assert years <= set(range(data.bharat_year_min, data.bharat_year_max + 1))
    out = fake("DRIVING_LICENCE", "MH12 2015 0012345")
    assert data.licence_year_min <= int(out[5:9]) <= data.licence_year_max
    assert fake("IFSC", "SBIN0001234")[4] == "0"
    assert fake("PASSPORT", "K1234567")[1] != "0"


def test_same_value_in_another_format_gets_the_same_fake_digits() -> None:
    a = fake("PHONE", "98765 43210")
    b = fake("PHONE", "+91-9876543210")
    c = fake("PHONE", "nau aath saat chhe paanch chaar teen do ek shunya", spoken=True)
    assert canonical("PHONE", a) == canonical("PHONE", b) == canonical("PHONE", c)
    assert re.fullmatch("[6-9][0-9]{9}", c)


def test_spoken_values_fake_to_plain_digits() -> None:
    out = fake("AADHAAR", "do teen chaar paanch chhe saat aath nau zero ek do chaar", spoken=True)
    assert re.fullmatch("[2-9][0-9]{11}", out)
    assert verhoeff_valid(out)


def test_look_alike_letters_fall_back_to_plain_digits() -> None:
    out = fake("PHONE", "98765 432I0")
    assert re.fullmatch("[6-9][0-9]{9}", out)


def test_card_lengths_follow_the_input() -> None:
    for digits in ("4111111111111", "4111111111111111", "4111111111111111110"):
        out = fake("CARD", digits)
        assert len(out) == len(digits)
        assert luhn_valid(out)


def test_gstin_check_character_is_computed() -> None:
    out = fake("GSTIN", "27AAPFU0939F1ZV")
    assert gstin_check_char(out[:14]) == out[14]


def test_email_and_upi_use_reserved_domains() -> None:
    data = masking_data()
    email = fake("EMAIL", "Ravi.Kumar@Example.org")
    assert re.fullmatch(rf"user[0-9]{{{data.local_digits}}}@example\.com", email)
    upi = fake("UPI", "ravi@okaxis")
    assert re.fullmatch(rf"user[0-9]{{{data.local_digits}}}@example", upi)
    assert VALIDATORS["upi_handle"](upi)


@pytest.mark.parametrize(
    ("value", "pattern"),
    [
        ("Ramesh Kumar", r"[A-Z][a-z]+ [A-Z][a-z]+"),
        ("RAMESH KUMAR SINGH", r"[A-Z]+ [A-Z]+ [A-Z]+"),
        ("ramesh", r"[a-z]+"),
        ("रमेश कुमार", r"[ऀ-ॿ]+ [ऀ-ॿ]+"),
    ],
)
def test_fake_names(value: str, pattern: str) -> None:
    data = masking_data()
    out = fake("NAME", value)
    assert re.fullmatch(pattern, out), out
    words = out.split()
    firsts = {w.lower() for w in (*data.latin_first, *data.devanagari_first)}
    lasts = {w.lower() for w in (*data.latin_last, *data.devanagari_last)}
    assert words[0].lower() in firsts
    assert all(w.lower() in lasts for w in words[1:])


@pytest.mark.parametrize(
    ("value", "pattern"),
    [
        ("12/05/1990", r"[0-9]{2}/[0-9]{2}/[0-9]{4}"),
        ("1-5-1990", r"[0-9]{1,2}-[0-9]{1,2}-[0-9]{4}"),
        ("12 May 1990", r"[0-9]{2} [A-Z][a-z]{2} [0-9]{4}"),
        ("12 MARCH 1990", r"[0-9]{2} [A-Z]{3,9} [0-9]{4}"),
        ("May 12th, 1990", r"[A-Z][a-z]{2} [0-9]{1,2}(st|nd|rd|th), [0-9]{4}"),
        ("12 मार्च 1990", r"[0-9]{2} [ऀ-ॿ]+ [0-9]{4}"),
        ("१२/०५/१९९०", r"[०-९]{2}/[०-९]{2}/[०-९]{4}"),
    ],
)
def test_fake_dates_keep_their_format(value: str, pattern: str) -> None:
    out = fake("DOB", value)
    assert re.fullmatch(pattern, out), out
    assert_valid_fake("DOB", value, out)
    year = int(canonical("DOB", out)[:4])
    assert masking_data().birth_year_min <= year <= masking_data().birth_year_max


def test_ordinal_suffixes_match_the_fake_day() -> None:
    for i in range(30):
        key = Key(SECRET + bytes([i]))
        out = fake("DOB", "May 1st, 1990", key)
        day = re.search(r" ([0-9]{1,2})(st|nd|rd|th),", out)
        assert day, out
        number = int(day.group(1))
        expected = {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd"}.get(number, "th")
        assert day.group(2) == expected, out


def test_unparsable_dates_still_get_a_fake_date() -> None:
    out = fake("DOB", "sometime in 1990")
    assert re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", out)


def test_other_entities_keep_their_shape() -> None:
    out = fake("CUSTOM_ID", "ab-12 CD/x")
    assert re.fullmatch(r"[a-z]{2}-[0-9]{2} [A-Z]{2}/[a-z]", out)
    assert fake("CUSTOM_ID", "राम 12")[-2:].isdigit()
    assert "राम" not in fake("CUSTOM_ID", "राम 12")


def test_invalid_input_values_still_get_a_fake() -> None:
    assert len(fake("VEHICLE", "XX 12 AB 1234")) == len("XX 12 AB 1234")
    assert len(fake("AADHAAR", "1234")) == 12
    assert fake("GSTIN", "27AB") != "27AB"


def test_giving_up_after_too_many_attempts() -> None:
    item = FakeInput("PHONE", "98765 43210", "9876543210")
    with pytest.raises(IndicMaskError, match="differs from the input"):
        fake_value(item, KEY, canonical_of=lambda _: "9876543210")


# --- keys and the byte stream -------------------------------------------------------------


def test_byte_stream_is_hmac_blocks_of_label_and_counter() -> None:
    stream = ByteStream(KEY, "fake:PHONE:9876543210")
    first = hmac.new(SECRET, b"fake:PHONE:9876543210:0", hashlib.sha256).digest()
    second = hmac.new(SECRET, b"fake:PHONE:9876543210:1", hashlib.sha256).digest()
    assert bytes(stream.byte() for _ in range(64)) == first + second


def test_choices_skip_bytes_that_would_bias_them() -> None:
    blocks = hmac.new(SECRET, b"x:0", hashlib.sha256).digest()
    stream = ByteStream(KEY, "x")
    expected = [b % 100 for b in blocks if b < 200][:5]
    assert [stream.below(100) for _ in range(5)] == expected
    assert ByteStream(KEY, "x").choice("abc") == "abc"[next(b % 3 for b in blocks if b < 255)]
    assert ByteStream(KEY, "x").below(1) == 0
    assert ByteStream(KEY, "x").below(256) == blocks[0]
    for bad in (0, 257):
        with pytest.raises(ValueError, match="between 1 and 256"):
            ByteStream(KEY, "x").below(bad)


def test_keys_hide_their_bytes() -> None:
    key = resolve_secret(SECRET)
    assert repr(key) == "Key(<hidden>)"
    assert not key.random
    with pytest.raises(TypeError, match="cannot be pickled"):
        pickle.dumps(key)
    assert resolve_secret(None).random
    assert resolve_secret(SECRET.decode()).digest("m") == key.digest("m")
