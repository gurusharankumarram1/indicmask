"""A logging filter that masks personal data before any handler writes a record.

Attach it to handlers (`handler.addFilter(PIIRedactingFilter())`): a filter on
a logger does not see records that propagate from child loggers. The filter
masks the formatted message, the formatted exception and the stack text, and
then drops `exc_info`, so a handler that formats the exception itself cannot
print the raw exception message. The default masker redacts (`[PHONE]`).

It fails closed: if masking raises for any reason, including a message whose
arguments do not match its format string, the message becomes
`[indicmask: redaction failed]`, the exception and stack are removed, and the
record is still logged. The filter never raises.
"""

from __future__ import annotations

import logging

from .errors import ConfigurationError
from .masking import Masker

REDACTION_FAILED = "[indicmask: redaction failed]"
_FORMATTER = logging.Formatter()


class PIIRedactingFilter(logging.Filter):
    """Masks log records in place; never drops one."""

    def __init__(self, masker: Masker | None = None) -> None:
        super().__init__()
        masker = Masker(strategy="redact") if masker is None else masker
        if not isinstance(masker, Masker):
            raise ConfigurationError("masker must be a Masker")
        self._masker = masker

    def __repr__(self) -> str:
        return f"PIIRedactingFilter(masker={self._masker!r})"

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            self._redact(record)
        except Exception:
            record.msg, record.args = REDACTION_FAILED, None
            record.exc_info, record.exc_text, record.stack_info = None, None, None
        return True

    def _redact(self, record: logging.LogRecord) -> None:
        message = self._mask(record.getMessage())
        exc_text = record.exc_text
        if record.exc_info and not exc_text:
            exc_text = _FORMATTER.formatException(record.exc_info)
        exc_text = self._mask(exc_text) if exc_text else None
        stack = self._mask(record.stack_info) if record.stack_info else None
        record.msg, record.args = message, None
        record.exc_info, record.exc_text, record.stack_info = None, exc_text, stack

    def _mask(self, text: str) -> str:
        return self._masker.mask(text).text
