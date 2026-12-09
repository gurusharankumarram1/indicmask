"""Canary tests: planted synthetic values never show up in reprs, errors or dicts."""

from __future__ import annotations

import io
import logging
import pickle
from collections.abc import Iterable
from pathlib import Path

import pytest

from indicmask import (
    Analyzer,
    Masker,
    PatternRecognizer,
    PIIRedactingFilter,
    PrivacyProxy,
    RawFinding,
    Session,
)
from indicmask.errors import IndicMaskError

CANARIES = {
    "AADHAAR": "2345 6789 0124",
    "PAN": "ABCPE1234F",
    "PHONE": "98765 43210",
    "EMAIL": "canary.user@example.com",
    "CARD": "4111 1111 1111 1111",
    "GSTIN": "27AAPFU0939F1ZV",
}
TEXT = " | ".join(f"{entity.lower()} {value}" for entity, value in CANARIES.items())


def _assert_clean(output: str) -> None:
    for value in CANARIES.values():
        assert value not in output
        assert value.replace(" ", "") not in output


def test_canary_text_is_fully_detected() -> None:
    findings = Analyzer().analyze(TEXT)
    assert sorted(f.value_in(TEXT) for f in findings) == sorted(CANARIES.values())


def test_reprs_strs_and_dicts_never_contain_values() -> None:
    analyzer = Analyzer()
    findings = analyzer.analyze(TEXT)
    _assert_clean(repr(analyzer) + str(analyzer))
    for finding in findings:
        _assert_clean(repr(finding) + str(finding) + str(finding.to_dict()))
        _assert_clean(str(finding.to_dict(text=TEXT)))
        _assert_clean(pickle.dumps(finding).decode("latin-1"))
    _assert_clean(repr(findings))


def test_errors_never_contain_values() -> None:
    with pytest.raises(IndicMaskError) as too_large:
        Analyzer(max_input_chars=10).analyze(TEXT)
    _assert_clean(str(too_large.value) + repr(too_large.value))

    class Leaky:
        name = "leaky"
        entities = ("X",)

        def analyze(self, normalized_text: str) -> Iterable[RawFinding]:
            raise RuntimeError(normalized_text)

    with pytest.raises(IndicMaskError) as plugin_error:
        Analyzer(plugins=[Leaky()]).analyze(TEXT)
    _assert_clean(str(plugin_error.value) + repr(plugin_error.value))

    with pytest.raises(IndicMaskError) as pattern_error:
        PatternRecognizer("x", "X", "98765(?i)43210")
    _assert_clean(str(pattern_error.value))


SPOKEN = "nau aath saat chhe paanch chaar teen do ek shunya"
NAME = "Kiran Canarywala"
WORDED = f"mera naam {NAME} hai, mera number {SPOKEN}"


def test_names_and_spoken_numbers_never_leak() -> None:
    analyzer = Analyzer()
    findings = analyzer.analyze(WORDED)
    assert [(f.entity, f.value_in(WORDED)) for f in findings] == [
        ("NAME", NAME),
        ("PHONE", SPOKEN),
    ]
    outputs = [repr(findings), repr(analyzer)]
    for finding in findings:
        outputs += [str(finding), str(finding.to_dict()), str(finding.to_dict(text=WORDED))]
        outputs += [pickle.dumps(finding).decode("latin-1"), " ".join(finding.reasons)]
    for output in outputs:
        for secret in (NAME, "Canarywala", SPOKEN, "9876543210", "chaar teen do"):
            assert secret not in output


# --- masking, sessions, proxy and logging -------------------------------------------------

STRATEGY_NAMES = ("redact", "partial", "pseudonym", "hash", "fake")
KEY = "canary-secret-key-0123456789abcdefgh"


def _assert_nothing_leaks(output: str) -> None:
    _assert_clean(output)
    for secret in (NAME, "Canarywala", SPOKEN, KEY, "9876543210"):
        assert secret not in output


@pytest.mark.parametrize("strategy", STRATEGY_NAMES)
def test_masked_output_and_results_never_contain_values(strategy: str) -> None:
    masker = Masker(strategy=strategy, secret=KEY)  # type: ignore[arg-type]
    session = Session()
    result = masker.mask(f"{TEXT} | {WORDED}", session=session)
    _assert_nothing_leaks(result.text)
    _assert_nothing_leaks(repr(result) + repr(masker) + repr(session) + str(dict(result.stats)))
    record = masker.mask_record(
        {"name": NAME, "phone": "98765 43210", "note": TEXT},
        rules={"name": "NAME", "phone": "PHONE", "note": "detect"},
        session=session,
    )
    _assert_nothing_leaks(repr(record))


def test_errors_of_the_masking_layer_never_contain_values() -> None:
    messages = []
    for call in (
        lambda: Masker(secret="98765 43210"),
        lambda: Masker(strategy="hash", secret=KEY[:20]),
        lambda: Masker().mask_record({"x": [TEXT]}, rules={"x": "detect"}),
        lambda: PrivacyProxy(Masker(strategy="redact")),
    ):
        with pytest.raises(IndicMaskError) as error:
            call()
        messages.append(str(error.value) + repr(error.value))
    _assert_nothing_leaks(" ".join(messages))
    with pytest.raises(TypeError) as not_saved:
        pickle.dumps(Session())
    _assert_nothing_leaks(str(not_saved.value))


def test_only_unmask_and_the_proxy_answer_restore_values() -> None:
    def model(prompt: str, instruction: str) -> str:
        _assert_nothing_leaks(prompt + instruction)
        return prompt

    session = Session()
    result = PrivacyProxy().ask(TEXT, model, session=session)
    _assert_nothing_leaks(repr(result) + result.masked_prompt + result.masked_answer)
    assert result.answer == TEXT
    assert session.unmask(result.masked_prompt) == TEXT


def test_logs_never_contain_values() -> None:
    handler = logging.StreamHandler(io.StringIO())
    handler.addFilter(PIIRedactingFilter())
    logger = logging.getLogger("indicmask-canary")
    logger.addHandler(handler)
    try:
        try:
            raise ValueError(TEXT)
        except ValueError:
            logger.error("lookup %s for %s", NAME, TEXT, exc_info=True, stack_info=True)
        logger.warning("plain %s", TEXT)
    finally:
        logger.removeHandler(handler)
    stream = handler.stream
    assert isinstance(stream, io.StringIO)
    written = stream.getvalue()
    assert "lookup" in written
    _assert_clean(written)


# --- command-line tool ------------------------------------------------------------------------


def _cli(*argv: str, stdin: str) -> tuple[int, str, str]:
    from indicmask.cli import main  # noqa: PLC0415

    out, err = io.BytesIO(), io.StringIO()
    code = main(list(argv), stdin=io.BytesIO(stdin.encode()), stdout=out, stderr=err)
    return code, out.getvalue().decode("utf-8", "replace"), err.getvalue()


@pytest.mark.parametrize("output", ["text", "json", "sarif"])
def test_scan_reports_never_contain_values(output: str) -> None:
    code, out, err = _cli("scan", "--format", output, stdin=f"{TEXT}\n{WORDED}\n")
    assert code == 1
    assert out
    _assert_nothing_leaks(out + err)


@pytest.mark.parametrize("strategy", ["redact", "partial", "pseudonym", "hash", "fake"])
def test_cli_masked_output_never_contains_values(
    strategy: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INDICMASK_SECRET", KEY)
    code, out, err = _cli("mask", "--strategy", strategy, stdin=f"{TEXT}\n{WORDED}\n")
    assert code == 0
    _assert_nothing_leaks(out + err)


def test_cli_errors_never_contain_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INDICMASK_SECRET", KEY)
    (tmp_path / ".indicmask-allow").write_text("98765 43210\n", encoding="utf-8")
    code, out, err = _cli("scan", stdin=TEXT)
    assert code == 2
    _assert_nothing_leaks(out + err)
    monkeypatch.setenv("MY_KEY", "98765 43210")
    code, out, err = _cli("mask", "--strategy", "hash", "--secret-env", "MY_KEY", stdin=TEXT)
    assert code == 2
    _assert_nothing_leaks(out + err)
