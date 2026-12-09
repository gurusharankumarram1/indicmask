"""Property test: fakes of 10,000 valid inputs are valid and never the input."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_fakes import assert_valid_fake, fake

from indicmask.spec import masking_data
from indicmask.validators import gstin_check_char, luhn_valid, verhoeff_valid

# --- property: 10,000 valid inputs ------------------------------------------------------

D = "0123456789"
UP = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _text(alphabet: str, size: int) -> st.SearchStrategy[str]:
    return st.text(alphabet, min_size=size, max_size=size)


def _number(size: int, first: str = D) -> st.SearchStrategy[str]:
    return st.builds(str.__add__, st.sampled_from(first), _text(D, size - 1))


def _with_check(
    body: st.SearchStrategy[str], valid: Callable[[str], bool]
) -> st.SearchStrategy[str]:
    checked = body.map(lambda b: b + next(d for d in D if valid(b + d)))
    return checked.filter(lambda d: len(set(d)) > 1)


def _grouped(digits: str, sep: str) -> str:
    return sep.join(digits[i : i + 4] for i in range(0, len(digits), 4))


def _join(*parts: st.SearchStrategy[str], sep: str = "") -> st.SearchStrategy[str]:
    return st.tuples(*parts).map(sep.join)


PAN = st.builds(
    lambda letters, holder, digits, last: letters[:3] + holder + letters[3] + digits + last,
    _text(UP, 4),
    st.sampled_from("ABCFGHLJPT"),
    _text(D, 4),
    st.sampled_from(UP),
)
GSTIN_BODY = _join(
    st.sampled_from(["27", "29", "07", "33", "09"]),
    PAN,
    st.sampled_from("123456789ABC"),
    st.just("Z"),
)
GSTIN = GSTIN_BODY.map(lambda g: g + gstin_check_char(g))
AADHAAR = st.builds(
    _grouped,
    _with_check(_number(11, "23456789"), verhoeff_valid),
    st.sampled_from([" ", "-", ""]),
)
PHONE = _join(
    st.sampled_from(["", "+91 ", "0"]), _number(10, "6789").filter(lambda d: len(set(d)) >= 3)
)
VEHICLE = _join(
    st.sampled_from(["MH", "KA", "DL", "TN"]),
    _text(D, 2),
    st.text(UP, min_size=1, max_size=3),
    _text(D, 4),
    sep=" ",
)
LICENCE = _join(
    _join(st.sampled_from(["MH", "KA"]), _text(D, 2)),
    st.integers(1990, 2020).map(str),
    _text(D, 7),
    sep=" ",
)
DOB = st.builds(
    lambda d, m, y, layout: layout.format(d=d, m=m, y=y),
    st.integers(1, 28),
    st.integers(1, 12),
    st.integers(1950, 2010),
    st.sampled_from(["{d:02d}/{m:02d}/{y}", "{d}-{m}-{y}", "{y}-{m:02d}-{d:02d}"]),
)
LOCAL = st.text("abcxyz.", min_size=1, max_size=8).filter(lambda s: s[0] != ".")
EMAIL = _join(LOCAL, st.just("@"), st.text("abc", min_size=2, max_size=5), st.just(".com"))
NAME = _join(
    st.sampled_from(masking_data().latin_first), st.sampled_from(masking_data().latin_last), sep=" "
)
VALUES = {
    "AADHAAR": AADHAAR,
    "AADHAAR_VID": _with_check(_number(15), verhoeff_valid),
    "PHONE": PHONE,
    "CARD": _with_check(_number(15, "3456"), luhn_valid),
    "PINCODE": _number(6, "123456789"),
    "BANK_ACCOUNT": _number(12),
    "ABHA": _number(14),
    "PAN": PAN,
    "GSTIN": GSTIN,
    "IFSC": _join(_text(UP, 4), st.just("0"), _text(UP + D, 6)),
    "VEHICLE": VEHICLE,
    "DRIVING_LICENCE": LICENCE,
    "VOTER_ID": _join(_text(UP, 3), _text(D, 7)),
    "PASSPORT": _join(st.sampled_from(UP), st.sampled_from("123456789"), _text(D, 6)),
    "DOB": DOB,
    "EMAIL": EMAIL,
    "UPI": _join(st.text("abcxyz9", min_size=3, max_size=8), st.just("@okaxis")),
    "NAME": NAME,
}
INPUTS = st.one_of(*(st.tuples(st.just(entity), values) for entity, values in VALUES.items()))


@pytest.mark.slow
@settings(max_examples=10_000, deadline=None)
@given(INPUTS)
def test_fakes_are_valid_and_never_the_input(item: tuple[str, str]) -> None:
    entity, value = item
    assert_valid_fake(entity, value, fake(entity, value))
