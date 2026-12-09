"""Fake values: realistic, valid, deterministic per key, never the input.

Every random choice comes from the keyed byte stream of `_keys`, labelled with
the entity and the canonical value, so the same value gets the same fake for
the same key in both engines.

- Layout: digits are replaced in place, in the same digit script; letters keep
  their case; spaces and punctuation stay. When the number of digits or
  letters does not fit the new value (look-alike letters, odd record values),
  the plain new value is returned. Spoken numbers become plain digits.
- Categories: by default the first digit of a card, the holder type of a
  PAN, the state codes of a GSTIN, a vehicle number and a driving licence,
  and the years of a driving licence and a Bharat-series number are drawn
  at random, so a fake reveals nothing about the value. With
  `keep_categories` they are copied from the input, for realistic test data.
  Parts that validity needs stay in any case: the phone prefix (only +91 or
  0 is valid, so the layout fixes it), `BH`, the GSTIN `Z`. Check digits are
  computed, so fakes pass their validators.
- Never the input: a fake whose canonical value equals the input's is drawn
  again. A fake of a valid input must also pass the entity's validator.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import cache
from typing import NamedTuple

from ._keys import ByteStream, Key
from .errors import IndicMaskError
from .normalize import _DIGIT_ZEROS, normalize_detailed
from .spec import load_spec, masking_data, validator_data
from .validators import VALIDATORS, Validator, gstin_check_char, luhn_valid, verhoeff_valid

DIGITS = "0123456789"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = UPPER.lower()
_MAX_ATTEMPTS = 1000
_DATE_TOKEN = re.compile(r"[0-9]{1,4}|[^0-9 ,./-]{1,12}")
_ORDINALS = ("st", "nd", "rd", "th")
_NON_DIGITS = re.compile(r"[^0-9]")
_DATA = validator_data()

Maker = Callable[[str, str, ByteStream], str]
Generator = Callable[[str, ByteStream, bool], str]  # canonical value, stream, keep categories


@cache
def _checks() -> dict[str, Validator]:
    return {r.entity: VALIDATORS[r.validator] for r in load_spec().recognizers if r.validator}


def _digit_zero(ch: str) -> int | None:
    """Code point of the zero of `ch`'s digit script, or None when `ch` is not a digit."""
    code = ord(ch)
    for zero in (48, *_DIGIT_ZEROS):
        if zero <= code <= zero + 9:
            return zero
    return None


def _separator(ch: str) -> bool:
    return ch.isspace() or (ch.isascii() and not ch.isalnum())


def _digits(stream: ByteStream, count: int) -> str:
    return "".join(stream.choice(DIGITS) for _ in range(count))


def _check_digit(body: str, valid: Callable[[str], bool]) -> str:
    return body + next(d for d in DIGITS if valid(body + d))


# --- numbers -----------------------------------------------------------------------------


def _aadhaar(canon: str, stream: ByteStream, keep: bool) -> str:
    return _check_digit(stream.choice("23456789") + _digits(stream, 10), verhoeff_valid)


def _vid(canon: str, stream: ByteStream, keep: bool) -> str:
    return _check_digit(_digits(stream, 15), verhoeff_valid)


def _card(canon: str, stream: ByteStream, keep: bool) -> str:
    length = len(canon) if 13 <= len(canon) <= 19 else 16
    first = canon[:1] if keep and canon else stream.choice("3456")
    return _check_digit(first + _digits(stream, length - 2), luhn_valid)


def _phone(canon: str, stream: ByteStream, keep: bool) -> str:
    return stream.choice("6789") + _digits(stream, 9)


def _pincode(canon: str, stream: ByteStream, keep: bool) -> str:
    return stream.choice("123456789") + _digits(stream, 5)


def _same_length(canon: str, stream: ByteStream, keep: bool) -> str:
    return _digits(stream, len(canon) or 10)


_NUMBERS: dict[str, Generator] = {
    "AADHAAR": _aadhaar,
    "AADHAAR_VID": _vid,
    "CARD": _card,
    "PHONE": _phone,
    "PINCODE": _pincode,
    "BANK_ACCOUNT": _same_length,
    "ABHA": _same_length,
}


def _in_layout(value: str, digits: str) -> str:
    """`digits` written over the digits of `value`, each in the script it replaces."""
    zeros = [(i, _digit_zero(ch)) for i, ch in enumerate(value)]
    places = [(i, zero) for i, zero in zeros if zero is not None]
    if len(places) != len(digits):
        return digits
    out = list(value)
    for (i, zero), digit in zip(places, digits, strict=True):
        out[i] = chr(zero + int(digit))
    return "".join(out)


def _number_maker(entity: str, spoken: bool, keep: bool) -> Maker:
    make = _NUMBERS[entity]

    def number(value: str, canon: str, stream: ByteStream) -> str:
        digits = make(canon, stream, keep)
        if spoken:
            return digits
        given = _NON_DIGITS.sub("", normalize_detailed(value, "paranoid").text)
        prefix = given[: len(given) - len(canon)] if given.endswith(canon) else ""
        return _in_layout(value, prefix + digits)

    return number


# --- letters and digits -----------------------------------------------------------------------


def _shape(
    canon: str, stream: ByteStream, keep: frozenset[int] = frozenset(), nonzero: int = -1
) -> str:
    """Random letters for letters and digits for digits, except at `keep`."""
    out = []
    for i, ch in enumerate(canon):
        if i in keep or not ch.isalnum():
            out.append(ch)
        elif i == nonzero:
            out.append(stream.choice(DIGITS[1:]))
        else:
            out.append(stream.choice(DIGITS if ch.isdigit() else UPPER))
    return "".join(out)


def _put(text: str, start: int, part: str) -> str:
    return text[:start] + part + text[start + len(part) :]


def _year(stream: ByteStream, low: int, high: int, width: int) -> str:
    return f"{low + stream.below(high - low + 1):0{width}d}"


def _pan(canon: str, stream: ByteStream, keep: bool) -> str:
    pan = _shape(canon, stream, frozenset({3}))
    if keep or len(pan) < 4:
        return pan
    return _put(pan, 3, stream.choice(_DATA["pan_holder_types"]))


def _gstin(canon: str, stream: ByteStream, keep: bool) -> str:
    if len(canon) != 15:
        return _shape(canon, stream)
    pan = _pan(canon[2:12], stream, keep)
    kind = stream.choice(DIGITS[1:] if canon[12].isdigit() else UPPER)
    state = canon[:2] if keep else f"{stream.choice(_DATA['gstin_state_codes']):02d}"
    first14 = state + pan + kind + "Z"
    return first14 + gstin_check_char(first14)


def _vehicle(canon: str, stream: ByteStream, keep: bool) -> str:
    bharat = canon[2:4] == "BH"
    shaped = _shape(canon, stream, frozenset(range(4 if bharat else 2)))
    if keep:
        return shaped
    if bharat:
        data = masking_data()
        return _put(shaped, 0, _year(stream, data.bharat_year_min, data.bharat_year_max, 2))
    return _put(shaped, 0, stream.choice(_DATA["region_codes"]))


def _licence(canon: str, stream: ByteStream, keep: bool) -> str:
    if len(canon) != 15:
        return _shape(canon, stream)
    shaped = _shape(canon, stream, frozenset({0, 1, 4, 5, 6, 7}))
    if keep:
        return shaped
    data = masking_data()
    year = _year(stream, data.licence_year_min, data.licence_year_max, 4)
    return _put(_put(shaped, 0, stream.choice(_DATA["region_codes"])), 4, year)


_COMPACT: dict[str, Generator] = {
    "PAN": _pan,
    "GSTIN": _gstin,
    "IFSC": lambda canon, stream, keep: _shape(canon, stream, frozenset({4})),
    "VEHICLE": _vehicle,
    "DRIVING_LICENCE": _licence,
    "VOTER_ID": lambda canon, stream, keep: _shape(canon, stream),
    "PASSPORT": lambda canon, stream, keep: _shape(canon, stream, nonzero=1),
}


def _in_slots(value: str, compact: str) -> str:
    """`compact` written over the letters and digits of `value`, keeping case and script."""
    slots = [i for i, ch in enumerate(value) if not _separator(ch)]
    if len(slots) != len(compact):
        return compact
    out = list(value)
    for i, new in zip(slots, compact, strict=True):
        zero = _digit_zero(value[i])
        if zero is not None and new.isdigit():
            out[i] = chr(zero + int(new))
        else:
            out[i] = new.lower() if value[i].islower() else new
    return "".join(out)


def _compact_maker(entity: str, keep: bool) -> Maker:
    make = _COMPACT[entity]
    return lambda value, canon, stream: _in_slots(value, make(canon, stream, keep))


def _other(value: str, canon: str, stream: ByteStream) -> str:
    """Any other entity: every letter and digit replaced, in the same shape."""
    out = []
    for ch in value:
        zero = _digit_zero(ch)
        if zero is not None:
            out.append(chr(zero + stream.below(10)))
        elif _separator(ch):
            out.append(ch)
        else:
            out.append(stream.choice(LOWER if ch.islower() else UPPER))
    return "".join(out)


# --- email, UPI, names, dates -----------------------------------------------------------


def _address(value: str, canon: str, stream: ByteStream) -> str:
    data = masking_data()
    local = data.local_prefix + _digits(stream, data.local_digits)
    return f"{local}@{data.email_domain}"


def _upi(value: str, canon: str, stream: ByteStream) -> str:
    data = masking_data()
    return f"{data.local_prefix}{_digits(stream, data.local_digits)}@{data.upi_provider}"


def _name(value: str, canon: str, stream: ByteStream) -> str:
    data = masking_data()
    count = max(1, min(3, len(value.split())))
    if any("ऀ" <= ch <= "ॿ" for ch in value):
        firsts, lasts = data.devanagari_first, data.devanagari_last
    else:
        firsts, lasts = data.latin_first, data.latin_last
    name = " ".join([stream.choice(firsts)] + [stream.choice(lasts) for _ in range(count - 1)])
    if value.isupper():
        return name.upper()
    return name.lower() if value.islower() else name


def _dob(value: str, canon: str, stream: ByteStream) -> str:
    data = masking_data()
    year = data.birth_year_min + stream.below(data.birth_year_max - data.birth_year_min + 1)
    month, day = 1 + stream.below(12), 1 + stream.below(28)
    return _render_date(value, year, month, day)


def _month_name(word: str, month: int) -> str:
    months: dict[str, int] = validator_data()["months"]
    names = [name for name, number in months.items() if number == month]
    same_script = [n for n in names if n.isascii() == word.isascii()] or names
    if not word.isascii():
        return same_script[0]
    name = min(same_script, key=len) if len(word) <= 4 else max(same_script, key=len)
    if word.isupper():
        return name.upper()
    return name.capitalize() if word[:1].isupper() else name


def _ordinal(day: int, like: str) -> str:
    suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return suffix.upper() if like.isupper() else suffix


def _render_date(value: str, year: int, month: int, day: int) -> str:
    """The fake date written like `value`: same order, widths, digits and month style."""
    plain = f"{day:02d}/{month:02d}/{year}"
    text = normalize_detailed(value, "strict").text
    tokens = list(_DATE_TOKEN.finditer(text))
    numbers = [t for t in tokens if t.group().isdigit()]
    words = [t for t in tokens if not t.group().isdigit() and t.group().lower() not in _ORDINALS]
    months = validator_data()["months"]
    if len(text) != len(value) or len(words) > 1 or len(numbers) + len(words) != 3:
        return plain
    if words and words[0].group().lower() not in months:
        return plain
    if words:
        roles = {id(t): "y" if len(t.group()) == 4 else "d" for t in numbers}
    elif len(numbers[0].group()) == 4:
        roles = dict(zip(map(id, numbers), "ymd", strict=True))
    else:
        roles = dict(zip(map(id, numbers), "dmy", strict=True))
    parts = {"y": year, "m": month, "d": day}
    out, last = [], 0
    for token in tokens:
        out.append(value[last : token.start()])
        piece = token.group()
        if piece.lower() in _ORDINALS:
            out.append(_ordinal(day, piece))
        elif id(token) in roles:
            number = f"{parts[roles[id(token)]]:0{len(piece)}d}"
            out.append(_in_layout(value[token.start() : token.end()], number))
        else:
            out.append(_month_name(piece, month))
        last = token.end()
    out.append(value[last:])
    return "".join(out)


_OTHERS: dict[str, Maker] = {"EMAIL": _address, "UPI": _upi, "NAME": _name, "DOB": _dob}


def _maker(entity: str, spoken: bool, keep: bool) -> Maker:
    if entity in _NUMBERS:
        return _number_maker(entity, spoken, keep)
    if entity in _COMPACT:
        return _compact_maker(entity, keep)
    return _OTHERS.get(entity, _other)


class FakeInput(NamedTuple):
    """The value to replace: its entity, text, canonical form and whether it was spoken."""

    entity: str
    value: str
    canon: str
    spoken: bool = False


def fake_value(
    item: FakeInput,
    key: Key,
    *,
    canonical_of: Callable[[str], str],
    keep_categories: bool = False,
) -> str:
    """A fake for `item.value` that differs from it in canonical form."""
    entity, value, canon, spoken = item
    stream = ByteStream(key, f"fake:{entity}:{canon}")
    make = _maker(entity, spoken, keep_categories)
    check = _checks().get(entity)
    must_be_valid = check is not None and check(canon)
    for _ in range(_MAX_ATTEMPTS):
        fake = make(value, canon, stream)
        fake_canon = canonical_of(fake)
        if fake_canon != canon and not (must_be_valid and check and not check(fake_canon)):
            return fake
    raise IndicMaskError("could not make a fake value that differs from the input")
