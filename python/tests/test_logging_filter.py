"""The logging filter: personal data never reaches a log handler, and errors fail closed."""

from __future__ import annotations

import io
import logging
import sys
from collections.abc import Iterator

import pytest

from indicmask import (
    Analyzer,
    ConfigurationError,
    Masker,
    PIIRedactingFilter,
    RawFinding,
)
from indicmask.logging_filter import REDACTION_FAILED

PHONE = "98765 43210"
AADHAAR = "2345 6789 0124"


@pytest.fixture
def capture() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.addFilter(PIIRedactingFilter())
    logger = logging.getLogger("indicmask-test")
    logger.handlers[:] = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    yield logger, stream
    logger.handlers[:] = []


def test_message_and_arguments_are_redacted(capture: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = capture
    logger.info("user %s called from %s", "Ravi", PHONE)
    logger.warning("aadhaar %(id)s", {"id": AADHAAR})
    assert stream.getvalue() == "INFO user Ravi called from [PHONE]\nWARNING aadhaar [AADHAAR]\n"


def test_exceptions_are_redacted(capture: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = capture
    try:
        raise ValueError(f"bad aadhaar {AADHAAR}")
    except ValueError:
        logger.exception("lookup failed for %s", PHONE)
    out = stream.getvalue()
    assert "lookup failed for [PHONE]" in out
    assert "Traceback" in out
    assert "ValueError: bad aadhaar [AADHAAR]" in out
    assert PHONE not in out
    assert AADHAAR not in out


def test_stack_info_is_redacted() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "msg", None, None)
    record.stack_info = f"Stack (most recent call last):\n  value = '{PHONE}'"
    assert PIIRedactingFilter().filter(record) is True
    assert record.stack_info == "Stack (most recent call last):\n  value = '[PHONE]'"


def test_already_formatted_exception_text_is_redacted() -> None:
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", None, None)
    record.exc_text = f"Traceback ...\nKeyError: '{PHONE}'"
    PIIRedactingFilter().filter(record)
    assert record.exc_text == "Traceback ...\nKeyError: '[PHONE]'"
    assert record.exc_info is None


def test_exception_info_is_replaced_by_redacted_text() -> None:
    try:
        raise KeyError(PHONE)
    except KeyError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "m", None, sys.exc_info())
    PIIRedactingFilter().filter(record)
    assert record.exc_info is None
    assert record.exc_text is not None
    assert record.exc_text.endswith("KeyError: '[PHONE]'")


def test_records_without_extras_stay_without_them() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "plain %d", (3,), None)
    PIIRedactingFilter().filter(record)
    assert record.msg == "plain 3"
    assert (record.args, record.exc_text, record.stack_info) == (None, None, None)


def test_custom_masker(capture: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = capture
    logger.handlers[0].filters[:] = [PIIRedactingFilter(Masker(strategy="partial"))]
    logger.info("call %s", PHONE)
    assert stream.getvalue() == "INFO call XXXXX X3210\n"


class Broken:
    name = "broken"
    entities = ("PHONE",)

    def analyze(self, normalized_text: str) -> list[RawFinding]:
        raise RuntimeError(f"leaky failure {normalized_text}")


def test_internal_errors_fail_closed() -> None:
    masker = Masker(Analyzer(plugins=[Broken()]), strategy="redact")
    try:
        raise ValueError(PHONE)
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "call %s", (PHONE,),
                                   sys.exc_info())  # fmt: skip
    record.stack_info = PHONE
    assert PIIRedactingFilter(masker).filter(record) is True
    assert record.getMessage() == REDACTION_FAILED == "[indicmask: redaction failed]"
    assert record.args is None
    assert record.exc_info is None
    assert record.exc_text is None
    assert record.stack_info is None


def test_broken_format_arguments_fail_closed(capture: tuple[logging.Logger, io.StringIO]) -> None:
    logger, stream = capture
    logger.info("%d items for %s", "many", PHONE)
    assert stream.getvalue() == f"INFO {REDACTION_FAILED}\n"


def test_filter_needs_a_masker() -> None:
    with pytest.raises(ConfigurationError, match="Masker"):
        PIIRedactingFilter("redact")  # type: ignore[arg-type]
    assert repr(PIIRedactingFilter()) == (
        "PIIRedactingFilter(masker=Masker(strategy='redact', per_entity={}, secret=None))"
    )
