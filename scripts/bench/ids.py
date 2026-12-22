"""Synthetic identifiers and near misses."""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Callable

DIGITS = "0123456789"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_BASE36 = DIGITS + UPPER
_MULTIPLY = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]  # fmt: skip
_PERMUTE = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]  # fmt: skip
HOLDER_TYPES = "ABCFGHLJPT"
STATES = ("MH", "KA", "DL", "TN", "UP", "GJ", "RJ", "WB", "KL", "TS", "AP", "HR", "PB", "MP", "BR")
GST_STATES = (27, 29, 7, 33, 9, 24, 8, 19, 32, 36, 37, 6, 3, 23, 10)
BANKS = ("SBIN", "HDFC", "ICIC", "UTIB", "PUNB", "KKBK", "BARB", "CNRB", "YESB", "IDIB")
UPI_PROVIDERS = ("okaxis", "oksbi", "okhdfcbank", "okicici", "ybl", "paytm", "ibl", "upi", "apl")
MAIL_DOMAINS = ("example.com", "mail.example.net", "example.org", "test.example.org")
LOCAL_WORDS = ("ravi", "priya", "amit", "neha", "suresh", "kavya", "arjun", "meena", "rahul")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MONTHS_LONG = ("January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December")  # fmt: skip
MONTHS_HI = ("जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
             "अक्टूबर", "नवंबर", "दिसंबर")  # fmt: skip
DIGIT_ZEROS = {"devanagari": 0x0966, "bengali": 0x09E6, "gujarati": 0x0AE6, "tamil": 0x0BE6,
               "telugu": 0x0C66, "kannada": 0x0CE6, "fullwidth": 0xFF10}  # fmt: skip

Maker = Callable[[random.Random], str]


def verhoeff_ok(number: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(number)):
        check = _MULTIPLY[check][_PERMUTE[i % 8][int(ch)]]
    return check == 0


def luhn_ok(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def gstin_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        product = _BASE36.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _BASE36[(36 - total % 36) % 36]


def digits(rng: random.Random, count: int, first: str = DIGITS) -> str:
    return rng.choice(first) + "".join(rng.choice(DIGITS) for _ in range(count - 1))


def letters(rng: random.Random, count: int) -> str:
    return "".join(rng.choice(UPPER) for _ in range(count))


def with_check(body: str, valid: Callable[[str], bool]) -> str:
    return next(body + d for d in DIGITS if valid(body + d))


def broken(number: str) -> str:
    return number[:-1] + str((int(number[-1]) + 1 + int(number[0]) % 9) % 10)


def group(number: str, sizes: tuple[int, ...], sep: str) -> str:
    parts, at = [], 0
    for size in sizes:
        parts.append(number[at : at + size])
        at += size
    return sep.join(parts)


def layout(rng: random.Random, number: str, sizes: tuple[int, ...]) -> str:
    return group(number, sizes, rng.choice([" ", " ", "-", ""]))


def in_script(number: str, script: str) -> str:
    zero = DIGIT_ZEROS[script]
    return "".join(chr(zero + int(ch)) if ch.isdigit() else ch for ch in number)


def distinct(number: str, count: int = 3) -> bool:
    return len(set(number)) >= count


def aadhaar_number(rng: random.Random) -> str:
    while True:
        number = with_check(digits(rng, 11, "23456789"), verhoeff_ok)
        if distinct(number):
            return number


def card_number(rng: random.Random) -> str:
    return with_check(rng.choice("3456") + digits(rng, 14), luhn_ok)


def mobile_number(rng: random.Random) -> str:
    while True:
        number = digits(rng, 10, "6789")
        if distinct(number, 4):
            return number


def aadhaar(rng: random.Random) -> str:
    return layout(rng, aadhaar_number(rng), (4, 4, 4))


def card(rng: random.Random) -> str:
    return layout(rng, card_number(rng), (4, 4, 4, 4))


def phone(rng: random.Random) -> str:
    number = mobile_number(rng)
    style = rng.randrange(6)
    if style == 0:
        return f"+91 {number[:5]} {number[5:]}"
    if style == 1:
        return f"+91-{number}"
    if style == 2:
        return f"0{number}"
    if style == 3:
        return f"{number[:5]} {number[5:]}"
    if style == 4:
        return f"{number[:3]}-{number[3:6]}-{number[6:]}"
    return number


def pan_value(rng: random.Random, holder: str | None = None) -> str:
    return (
        letters(rng, 3)
        + (holder or rng.choice(HOLDER_TYPES))
        + letters(rng, 1)
        + digits(rng, 4)
        + letters(rng, 1)
    )


def gstin(rng: random.Random) -> str:
    first14 = f"{rng.choice(GST_STATES):02d}" + pan_value(rng) + rng.choice("123456789") + "Z"
    return first14 + gstin_char(first14)


def email(rng: random.Random) -> str:
    local = rng.choice(LOCAL_WORDS) + rng.choice([".", "_", ""]) + rng.choice(LOCAL_WORDS)
    return f"{local}{digits(rng, 2)}@{rng.choice(MAIL_DOMAINS)}"


def upi(rng: random.Random) -> str:
    handle = rng.choice([rng.choice(LOCAL_WORDS) + digits(rng, 3), mobile_number(rng)])
    return f"{handle}@{rng.choice(UPI_PROVIDERS)}"


def ifsc(rng: random.Random) -> str:
    return rng.choice(BANKS) + "0" + digits(rng, 6)


def vehicle(rng: random.Random) -> str:
    if rng.random() < 0.15:
        year = rng.randint(21, 24)
        return f"{year} BH {digits(rng, 4, '123456789')} {letters(rng, 2)}"
    parts = (rng.choice(STATES), f"{rng.randint(1, 99):02d}", letters(rng, rng.choice([1, 2, 2])),
             digits(rng, 4, "123456789"))  # fmt: skip
    return rng.choice([" ", "", "-"]).join(parts)


def licence(rng: random.Random) -> str:
    state, rto = rng.choice(STATES), f"{rng.randint(1, 60):02d}"
    year = str(rng.randint(1995, 2022))
    serial = digits(rng, 7)
    return rng.choice([f"{state}{rto} {year}{serial}", f"{state}-{rto}{year}{serial}",
                       f"{state}{rto}{year}{serial}"])  # fmt: skip


def vid(rng: random.Random) -> str:
    while True:
        number = with_check(digits(rng, 15), verhoeff_ok)
        if not luhn_ok(number) and distinct(number):
            return layout(rng, number, (4, 4, 4, 4))


def bank_account(rng: random.Random) -> str:
    while True:
        number = digits(rng, rng.choice([11, 13, 14, 15]), "123456789")
        if not luhn_ok(number):
            return number


def voter_id(rng: random.Random) -> str:
    return letters(rng, 3) + digits(rng, 7)


def passport(rng: random.Random) -> str:
    return rng.choice(UPPER) + digits(rng, 7, "123456789")


def abha(rng: random.Random) -> str:
    number = digits(rng, 14, "123456789")
    return group(number, (2, 4, 4, 4), "-") if rng.random() < 0.6 else number


def pincode(rng: random.Random) -> str:
    number = digits(rng, 6, "123456789")
    return f"{number[:3]} {number[3:]}" if rng.random() < 0.2 else number


def birth_date(rng: random.Random) -> str:
    day = dt.date(rng.randint(1950, 2005), rng.randint(1, 12), rng.randint(1, 28))
    style = rng.randrange(6)
    if style == 0:
        return f"{day.day:02d}/{day.month:02d}/{day.year}"
    if style == 1:
        return f"{day.day:02d}-{day.month:02d}-{day.year}"
    if style == 2:
        return day.isoformat()
    if style == 3:
        return f"{day.day} {MONTHS[day.month - 1]} {day.year}"
    if style == 4:
        return f"{MONTHS_LONG[day.month - 1]} {day.day}, {day.year}"
    return f"{day.day} {MONTHS_HI[day.month - 1]} {day.year}"


MAKERS: dict[str, Maker] = {
    "AADHAAR": aadhaar, "PAN": pan_value, "GSTIN": gstin, "CARD": card, "PHONE": phone,
    "EMAIL": email, "UPI": upi, "IFSC": ifsc, "VEHICLE": vehicle, "DRIVING_LICENCE": licence,
    "AADHAAR_VID": vid, "BANK_ACCOUNT": bank_account, "VOTER_ID": voter_id,
    "PASSPORT": passport, "ABHA": abha, "PINCODE": pincode, "DOB": birth_date,
}  # fmt: skip


def _broken_gstin(rng: random.Random) -> str:
    value = gstin(rng)
    return value[:-1] + next(c for c in _BASE36 if c != value[-1])


NEAR_MISSES: dict[str, Maker] = {
    "AADHAAR": lambda rng: layout(rng, broken(aadhaar_number(rng)), (4, 4, 4)),
    "CARD": lambda rng: layout(rng, broken(card_number(rng)), (4, 4, 4, 4)),
    "PAN": lambda rng: pan_value(rng, holder=rng.choice("DEIKMNOQRSUVWXYZ")),
    "GSTIN": _broken_gstin,
    "PHONE": lambda rng: digits(rng, 10, "12345"),
    "IFSC": lambda rng: rng.choice(BANKS) + rng.choice("123456789") + digits(rng, 6),
    "VEHICLE": lambda rng: (
        f"ZZ {rng.randint(10, 99)} {letters(rng, 2)} {digits(rng, 4, '123456789')}"
    ),
    "DRIVING_LICENCE": lambda rng: (
        f"ZZ{rng.randint(10, 60)}{rng.randint(1995, 2022)}{digits(rng, 7)}"
    ),
    "UPI": lambda rng: f"{rng.choice(LOCAL_WORDS)}@{digits(rng, 3)}",
    "EMAIL": lambda rng: f"{rng.choice(LOCAL_WORDS)} at example dot com",
}


def near_miss(rng: random.Random, entity: str) -> str:
    return NEAR_MISSES[entity](rng)
