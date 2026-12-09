"""Exceptions raised by indicmask.

Every message describes the problem without quoting the input text, so an
error can be logged safely.
"""

from __future__ import annotations

__all__ = [
    "ConfigurationError",
    "IndicMaskError",
    "InputTooLargeError",
    "SpecValidationError",
    "UnsafePatternError",
]


class IndicMaskError(Exception):
    """Base class for all indicmask errors."""


class InputTooLargeError(IndicMaskError):
    """The input is longer than the configured maximum. Nothing is truncated."""


class ConfigurationError(IndicMaskError):
    """An option or plugin is invalid."""


class SpecValidationError(IndicMaskError):
    """The shipped rule spec is malformed."""


class UnsafePatternError(IndicMaskError):
    """A regular expression is outside the bounded, ReDoS-safe subset."""
