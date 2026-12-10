"""Validators: shared vectors from the spec plus boundary and property tests."""

from __future__ import annotations

import datetime as dt
import json
from importlib import resources
from types import SimpleNamespace

import pytest
from checksums import gstin_char, luhn_digit, verhoeff_digit
from hypothesis import given
from hypothesis import strategies as st

from indicmask import validators as v
from indicmask.normalize import normalize
from indicmask.transcript import spoken_digits

SPEC = json.loads(
    resources.files("indicmask").joinpath("_spec/validators.json").read_text(encoding="utf-8")
)
VECTORS = [
    (name, sample, expected)
    for name, entry in SPEC["validators"].items()
    for expected, key in ((True, "valid"), (False, "invalid"))
    for sample in entry[key]
]
TODAY = dt.date.today()


class _FrozenDate(dt.date):
    @classmethod
    def today(cls) -> _FrozenDate:
        return cls(TODAY.year, TODAY.month, TODAY.day)


@pytest.fixture
def frozen_today(monkeypatch: pytest.MonkeyPatch) -> None:
    """The validators' today is TODAY, so a run that passes midnight cannot fail."""
    monkeypatch.setattr(v, "dt", SimpleNamespace(date=_FrozenDate))


@pytest.mark.parametrize(("name", "sample", "expected"), VECTORS)
def test_spec_vectors(name: str, sample: str, expected: bool) -> None:
    text, _ = normalize(sample, "strict")
    if any(ch.isalpha() for ch in text) and name in {"mobile", "aadhaar_verhoeff", "luhn"}:
        spoken = spoken_digits(text)  # a number written as words
        assert spoken is not None
        text = spoken
    assert v.VALIDATORS[name](text) is expected


def test_spoken_vectors_exist() -> None:
    spoken = "nau aath saat chhe paanch chaar teen do ek shunya"
    assert spoken in SPEC["validators"]["mobile"]["valid"]


def test_every_spec_validator_is_implemented_and_vice_versa() -> None:
    assert set(SPEC["validators"]) == set(v.VALIDATORS)


@pytest.mark.parametrize("name", sorted(SPEC["validators"]))
def test_every_validator_has_valid_and_invalid_vectors(name: str) -> None:
    entry = SPEC["validators"][name]
    assert entry["valid"]
    assert entry["invalid"]
    assert entry["description"]


# --- checksums ---------------------------------------------------------------


@given(st.text(alphabet="0123456789", min_size=1, max_size=20))
def test_verhoeff_accepts_its_check_digit(body: str) -> None:
    assert v.verhoeff_valid(body + verhoeff_digit(body))


@given(st.text(alphabet="0123456789", min_size=1, max_size=20), st.data())
def test_verhoeff_rejects_any_single_digit_change(body: str, data: st.DataObject) -> None:
    number = body + verhoeff_digit(body)
    pos = data.draw(st.integers(0, len(number) - 1))
    new = data.draw(st.sampled_from([d for d in "0123456789" if d != number[pos]]))
    assert not v.verhoeff_valid(number[:pos] + new + number[pos + 1 :])


@given(st.text(alphabet="0123456789", min_size=2, max_size=20), st.data())
def test_verhoeff_rejects_adjacent_transpositions(body: str, data: st.DataObject) -> None:
    number = body + verhoeff_digit(body)
    pos = data.draw(st.integers(0, len(number) - 2))
    swapped = number[:pos] + number[pos + 1] + number[pos] + number[pos + 2 :]
    if swapped != number:
        assert not v.verhoeff_valid(swapped)


@given(st.text(alphabet="0123456789", min_size=1, max_size=20), st.data())
def test_luhn_accepts_check_digit_and_rejects_single_changes(
    body: str, data: st.DataObject
) -> None:
    number = body + luhn_digit(body)
    assert v.luhn_valid(number)
    pos = data.draw(st.integers(0, len(number) - 1))
    new = data.draw(st.sampled_from([d for d in "0123456789" if d != number[pos]]))
    assert not v.luhn_valid(number[:pos] + new + number[pos + 1 :])


@pytest.mark.parametrize("bad", ["", "12a4", "١٢٣", "12 34", "-1"])
def test_checksums_reject_non_ascii_digit_strings(bad: str) -> None:
    assert not v.verhoeff_valid(bad)
    assert not v.luhn_valid(bad)


def test_luhn_known_values() -> None:
    assert v.luhn_valid("79927398713")
    assert not v.luhn_valid("79927398710")
    assert v.luhn_valid("0")
    assert v.luhn_valid("18")
    assert not v.luhn_valid("19")


def test_verhoeff_known_values() -> None:
    assert v.verhoeff_valid("2363")
    assert not v.verhoeff_valid("2364")
    assert v.verhoeff_valid("0")


@given(st.text(alphabet="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=14, max_size=14))
def test_gstin_check_char_matches_reference(first14: str) -> None:
    assert v.gstin_check_char(first14) == gstin_char(first14)


# --- Aadhaar and VID ---------------------------------------------------------


def _aadhaar(body11: str) -> str:
    return body11 + verhoeff_digit(body11)


@pytest.mark.parametrize("first", "23456789")
def test_aadhaar_accepts_first_digits_2_to_9(first: str) -> None:
    assert v.aadhaar_verhoeff(_aadhaar(first + "1234567890"))


@pytest.mark.parametrize("first", "01")
def test_aadhaar_rejects_first_digit_0_or_1(first: str) -> None:
    assert not v.aadhaar_verhoeff(_aadhaar(first + "1234567890"))


@pytest.mark.parametrize("body", ["2345678901", "234567890123"])
def test_aadhaar_rejects_wrong_length_even_with_valid_checksum(body: str) -> None:
    assert not v.aadhaar_verhoeff(_aadhaar(body))


def test_aadhaar_rejects_all_same_digits_with_valid_checksum() -> None:
    same = next(d * 12 for d in "23456789" if v.verhoeff_valid(d * 12))
    assert not v.aadhaar_verhoeff(same)


def test_vid_rejects_all_same_and_wrong_length() -> None:
    assert v.vid_verhoeff(_aadhaar("912345678901234"))
    assert not v.vid_verhoeff(_aadhaar("91234567890123"))
    assert not v.vid_verhoeff(_aadhaar("9123456789012345"))
    same = next(d * 16 for d in "0123456789" if v.verhoeff_valid(d * 16))
    assert not v.vid_verhoeff(same)


# --- PAN and GSTIN -----------------------------------------------------------


@pytest.mark.parametrize("holder", "ABCFGHLJPT")
def test_pan_accepts_every_holder_type(holder: str) -> None:
    assert v.pan_holder_type(f"ABC{holder}E1234F")


@pytest.mark.parametrize("holder", sorted(set("ABCDEFGHIJKLMNOPQRSTUVWXYZ") - set("ABCFGHLJPT")))
def test_pan_rejects_other_holder_types(holder: str) -> None:
    assert not v.pan_holder_type(f"ABC{holder}E1234F")


def _gstin(state: int, pan: str = "AAPFU0939F", entity: str = "1") -> str:
    first14 = f"{state:02d}{pan}{entity}Z"
    return first14 + gstin_char(first14)


@pytest.mark.parametrize("state", [1, 2, 27, 37, 38, 97, 99])
def test_gstin_accepts_known_state_codes(state: int) -> None:
    assert v.gstin_checksum(_gstin(state))


@pytest.mark.parametrize("state", [0, 39, 40, 96, 98])
def test_gstin_rejects_unknown_state_codes(state: int) -> None:
    assert not v.gstin_checksum(_gstin(state))


@pytest.mark.parametrize("entity", ["1", "9", "A", "Z"])
def test_gstin_entity_character(entity: str) -> None:
    assert v.gstin_checksum(_gstin(27, entity=entity))


def test_gstin_rejects_bad_parts() -> None:
    assert not v.gstin_checksum(_gstin(27, entity="0"))
    assert not v.gstin_checksum(_gstin(27, pan="AAPXU0939F"))
    assert not v.gstin_checksum(_gstin(27).lower())
    good = _gstin(27)
    assert not v.gstin_checksum(good[:13] + "Y" + good[14])
    assert not v.gstin_checksum(good + "1")


# --- mobile and card ---------------------------------------------------------


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("9876543210", True),
        ("6876543210", True),
        ("5876543210", False),
        ("919876543210", True),
        ("09876543210", True),
        ("19876543210", False),
        ("929876543210", False),
        ("9198765432", True),
        ("98765432100", False),
        ("9112121212", True),
        ("9191919191", False),
        ("+91 0 9876543210", False),
    ],
)
def test_mobile_prefixes_and_digits(number: str, expected: bool) -> None:
    assert v.mobile(number) is expected


@pytest.mark.parametrize("length", [13, 14, 15, 16, 17, 18, 19])
def test_luhn_card_lengths(length: int) -> None:
    body = ("4" + "1234567890" * 2)[: length - 1]
    assert v.luhn(body + luhn_digit(body))


@pytest.mark.parametrize("length", [12, 20])
def test_luhn_card_rejects_other_lengths(length: int) -> None:
    body = ("4" + "1234567890" * 2)[: length - 1]
    assert not v.luhn(body + luhn_digit(body))


def test_luhn_card_rejects_all_same_digits() -> None:
    assert v.luhn_valid("0" * 16)
    assert not v.luhn("0" * 16)


# --- UPI, vehicle, licence, date ---------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("ab@ok", True),
        ("a" * 64 + "@ok", True),
        ("a" * 65 + "@ok", False),
        ("a." * 40 + "b@ok", False),
        ("ab@" + "k" * 64, True),
        ("ab@" + "k" * 65, False),
        ("a-b@ok", True),
        ("a_b@ok", True),
        ("a._b@ok", False),
        ("_ab@ok", False),
        ("ab-@ok", False),
        ("a+b@ok", False),
        ("ab@@ok", False),
        ("@ok", False),
    ],
)
def test_upi_handle_rules(value: str, expected: bool) -> None:
    assert v.upi_handle(value) is expected


@pytest.mark.usefixtures("frozen_today")
def test_bharat_series_year_window() -> None:
    year = TODAY.year % 100
    assert v.vehicle_region(f"{year:02d} BH 1234 AB")
    assert not v.vehicle_region(f"{year + 1:02d} BH 1234 AB")
    assert v.vehicle_region("21 BH 1234 AB")
    assert not v.vehicle_region("20 BH 1234 AB")


@pytest.mark.parametrize("code", ["AN", "DL", "MH", "WB", "TG", "LA"])
def test_vehicle_accepts_region_codes(code: str) -> None:
    assert v.vehicle_region(f"{code} 01 A 1234")
    assert v.dl_region_year(f"{code}01 2010 1234567")


@pytest.mark.usefixtures("frozen_today")
def test_licence_year_window() -> None:
    assert v.dl_region_year(f"MH01 {TODAY.year} 1234567")
    assert not v.dl_region_year(f"MH01 {TODAY.year + 1} 1234567")
    assert v.dl_region_year("MH01 1950 1234567")
    assert not v.dl_region_year("MH01 1949 1234567")
    assert not v.dl_region_year("QQ01 2010 1234567")


@pytest.mark.usefixtures("frozen_today")
def test_real_date_today_and_tomorrow() -> None:
    today = TODAY.strftime("%d/%m/%Y")
    tomorrow = (TODAY + dt.timedelta(days=1)).strftime("%d/%m/%Y")
    assert v.real_date(today)
    assert not v.real_date(tomorrow)
    assert v.real_date(TODAY.isoformat())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("01/01/1900", True),
        ("31/12/1899", False),
        ("31-12-1999", True),
        ("1999-12-31", True),
        ("1999-31-12", False),
        ("12th May 1990", True),
        ("May 12th, 1990", True),
        ("12 MAY 1990", True),
        ("12 may 1990", True),
        ("12 Jun 1990", True),
        ("31 Jun 1990", False),
        ("12 मई 1990", True),
        ("12 सितम्बर 1990", True),
        ("12 May 12 1990", False),
        ("12 May May 1990", False),
        ("1990", False),
        ("12/05/1990/1", False),
        ("123/05/1990", False),
    ],
)
def test_real_date_formats(value: str, expected: bool) -> None:
    assert v.real_date(value) is expected


def test_every_month_name_maps_to_its_month() -> None:
    for name, month in SPEC["data"]["months"].items():
        assert v.real_date(f"10 {name} 2000"), name
        assert v.real_date(f"10 {name} 2000") == v.real_date(f"10/{month:02d}/2000")
