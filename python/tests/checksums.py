"""Reference check-digit generators for tests.

Written independently of the package so tests do not trust the code they test.
"""

from __future__ import annotations

_MULT = (
    "0123456789", "1234067895", "2340178956", "3401289567", "4012395678",
    "5987604321", "6598710432", "7659821043", "8765932104", "9876543210",
)  # fmt: skip
_PERM = (
    "0123456789", "1576283094", "5803796142", "8916043527",
    "9453126870", "4286573901", "2793806415", "7046913258",
)  # fmt: skip
_INVERSE = "0432156789"
_BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def verhoeff_digit(body: str) -> str:
    """Verhoeff check digit to append to `body`."""
    check = 0
    for i, ch in enumerate(reversed(body)):
        check = int(_MULT[check][int(_PERM[(i + 1) % 8][int(ch)])])
    return _INVERSE[check]


def luhn_digit(body: str) -> str:
    """Luhn check digit to append to `body`."""
    total = 0
    for i, ch in enumerate(reversed(body)):
        doubled = int(ch) * (2 if i % 2 == 0 else 1)
        total += doubled // 10 + doubled % 10
    return str(-total % 10)


def gstin_char(first14: str) -> str:
    """GSTIN check character for the first 14 characters."""
    total = 0
    for i, ch in enumerate(first14):
        product = _BASE36.index(ch) * (1 + i % 2)
        total += product // 36 + product % 36
    return _BASE36[-total % 36]
