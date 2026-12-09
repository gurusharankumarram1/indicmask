"""Field readers shared by the spec parsers: each failure names the field, never a value."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .errors import SpecValidationError


def get(entry: Mapping[str, Any], key: str, kind: type | tuple[type, ...], where: str) -> Any:
    """`entry[key]`, checked to be of `kind` (a bool never passes as a number)."""
    if key not in entry:
        raise SpecValidationError(f"{where}: missing field {key!r}")
    value = entry[key]
    if not isinstance(value, kind) or isinstance(value, bool) is not (kind is bool):
        raise SpecValidationError(f"{where}: field {key!r} has the wrong type")
    return value


def score(entry: Mapping[str, Any], key: str, where: str) -> float:
    """A number between 0 and 1."""
    value = float(get(entry, key, (int, float), where))
    if not 0.0 <= value <= 1.0:
        raise SpecValidationError(f"{where}: field {key!r} must be between 0 and 1")
    return value


def count(entry: Mapping[str, Any], key: str, where: str, low: int, high: int) -> int:
    """An integer between `low` and `high`."""
    value: int = get(entry, key, int, where)
    if not low <= value <= high:
        raise SpecValidationError(f"{where}: {key} must be between {low} and {high}")
    return value


def words(values: Any, where: str, field: str) -> tuple[str, ...]:
    """A list of non-empty strings."""
    if not isinstance(values, list) or not all(isinstance(w, str) and w for w in values):
        raise SpecValidationError(f"{where}: {field} must be a list of words")
    return tuple(values)


def optional_str(entry: Mapping[str, Any], key: str, where: str) -> str | None:
    """A string, or None when the field is null or absent."""
    if entry.get(key) is None:
        return None
    value: str = get(entry, key, str, where)
    return value
