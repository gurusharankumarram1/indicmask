"""Checksum and format validators for Indian identifiers.

A recognizer's pattern only finds text with the right shape. Its validator
then confirms the candidate: check digits, known state codes, real dates. Each
validator takes the matched, already normalized text and returns a bool.
Shared data (state codes, month names) comes from the packaged spec so both
engines use the same lists.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable

from .spec import validator_data

Validator = Callable[[str], bool]

_DATA = validator_data()
_MULTIPLY = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)  # fmt: skip
_PERMUTE = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)  # fmt: skip
_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_NON_DIGITS = re.compile(r"[^0-9]")
_SEPARATORS = re.compile(r"[ -]")
_PAN = re.compile(f"[A-Z]{{3}}[{_DATA['pan_holder_types']}][A-Z][0-9]{{4}}[A-Z]")
_GSTIN = re.compile(r"[0-9]{2}[A-Z0-9]{10}[1-9A-Z]Z[0-9A-Z]")
_GSTIN_STATES = frozenset(_DATA["gstin_state_codes"])
_REGIONS = frozenset(_DATA["region_codes"])
_BHARAT = re.compile(r"[0-9]{2}BH[0-9]{4}[A-Z]{1,2}")
_LICENCE = re.compile(r"[A-Z]{2}[0-9]{13}")
_UPI_HANDLE = re.compile(r"[A-Za-z0-9](?:[._-]?[A-Za-z0-9]){1,63}")
_UPI_PROVIDER = re.compile(r"[A-Za-z]{2,64}")
_DATE_NUMBERS = re.compile(r"[0-9]{1,4}")
_DATE_WORDS = re.compile(r"[^0-9 ,./-]{1,12}")
_ORDINALS = frozenset({"st", "nd", "rd", "th"})
_MONTHS = {name.lower(): month for name, month in _DATA["months"].items()}
_BHARAT_MIN_YEAR: int = _DATA["bharat_series_min_year"]
_LICENCE_MIN_YEAR: int = _DATA["licence_min_year"]
_BIRTH_MIN_YEAR: int = _DATA["birth_min_year"]


def _digits(value: str) -> str:
    return _NON_DIGITS.sub("", value)


def _all_same(digits: str) -> bool:
    return digits == digits[:1] * len(digits)


def _ascii_digits(value: str) -> bool:
    return value.isascii() and value.isdigit()


def verhoeff_valid(number: str) -> bool:
    """True when `number` (ASCII digits) ends with a correct Verhoeff check digit."""
    if not _ascii_digits(number):
        return False
    check = 0
    for i, ch in enumerate(reversed(number)):
        check = _MULTIPLY[check][_PERMUTE[i % 8][ord(ch) - 48]]
    return check == 0


def luhn_valid(number: str) -> bool:
    """True when `number` (ASCII digits) passes the Luhn check."""
    if not _ascii_digits(number):
        return False
    total = 0
    for i, ch in enumerate(reversed(number)):
        digit = ord(ch) - 48
        if i % 2:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0


def gstin_check_char(first14: str) -> str:
    """Base-36 check character for the first 14 characters of a GSTIN."""
    total = 0
    for i, ch in enumerate(first14):
        product = _BASE36.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _BASE36[(36 - total % 36) % 36]


def aadhaar_verhoeff(value: str) -> bool:
    digits = _digits(value)
    return (
        len(digits) == 12
        and digits[0] not in "01"
        and not _all_same(digits)
        and verhoeff_valid(digits)
    )


def vid_verhoeff(value: str) -> bool:
    digits = _digits(value)
    return len(digits) == 16 and not _all_same(digits) and verhoeff_valid(digits)


def pan_holder_type(value: str) -> bool:
    return _PAN.fullmatch(value) is not None


def gstin_checksum(value: str) -> bool:
    if _GSTIN.fullmatch(value) is None:
        return False
    return (
        int(value[:2]) in _GSTIN_STATES
        and pan_holder_type(value[2:12])
        and gstin_check_char(value[:14]) == value[14]
    )


def mobile(value: str) -> bool:
    digits = _digits(value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return len(digits) == 10 and digits[0] in "6789" and len(set(digits)) >= 3


def luhn(value: str) -> bool:
    digits = _digits(value)
    return 13 <= len(digits) <= 19 and not _all_same(digits) and luhn_valid(digits)


def upi_handle(value: str) -> bool:
    handle, at, provider = value.rpartition("@")
    return (
        bool(at)
        and len(handle) <= 64
        and _UPI_HANDLE.fullmatch(handle) is not None
        and _UPI_PROVIDER.fullmatch(provider) is not None
    )


def vehicle_region(value: str) -> bool:
    compact = _SEPARATORS.sub("", value)
    if _BHARAT.fullmatch(compact):
        year = int(compact[:2])
        return _BHARAT_MIN_YEAR <= year <= dt.date.today().year % 100
    return compact[:2] in _REGIONS


def dl_region_year(value: str) -> bool:
    compact = _SEPARATORS.sub("", value)
    if _LICENCE.fullmatch(compact) is None:
        return False
    year = int(compact[4:8])
    return compact[:2] in _REGIONS and _LICENCE_MIN_YEAR <= year <= dt.date.today().year


def date_parts(value: str) -> tuple[int, int, int] | None:
    """Year, month and day of a date written with numbers or a month name, if it parses."""
    numbers = _DATE_NUMBERS.findall(value)
    words = [w.lower() for w in _DATE_WORDS.findall(value) if w.lower() not in _ORDINALS]
    if words:
        months = [_MONTHS.get(w) for w in words]
        if len(words) != 1 or months[0] is None or len(numbers) != 2:
            return None
        day, year = sorted(numbers, key=len)
        return int(year), months[0], int(day)
    if len(numbers) != 3:
        return None
    if len(numbers[0]) == 4:
        return int(numbers[0]), int(numbers[1]), int(numbers[2])
    return int(numbers[2]), int(numbers[1]), int(numbers[0])


def real_date(value: str) -> bool:
    parts = date_parts(value)
    if parts is None or parts[0] < _BIRTH_MIN_YEAR or len(str(parts[0])) != 4:
        return False
    try:
        date = dt.date(*parts)
    except ValueError:
        return False
    return date <= dt.date.today()


VALIDATORS: dict[str, Validator] = {
    "aadhaar_verhoeff": aadhaar_verhoeff,
    "vid_verhoeff": vid_verhoeff,
    "pan_holder_type": pan_holder_type,
    "gstin_checksum": gstin_checksum,
    "mobile": mobile,
    "luhn": luhn,
    "upi_handle": upi_handle,
    "vehicle_region": vehicle_region,
    "dl_region_year": dl_region_year,
    "real_date": real_date,
}
