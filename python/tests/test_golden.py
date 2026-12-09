"""The golden corpus: exact findings for shared cases, plus checks on the corpus itself."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from helpers import REPO_ROOT

from indicmask import Analyzer, Masker
from indicmask.masking import STRATEGIES
from indicmask.normalize import PROFILES

GOLDEN_DIR = REPO_ROOT / "spec" / "golden"
OPTION_KEYS = {"profile", "transcript", "threshold", "entities", "exclude", "require_context"}
CASE_KEYS = {"id", "tags", "options", "text", "expect", "masker", "masked"}
# Synthetic key for the keyed strategies, shared with the TypeScript runner.
GOLDEN_SECRET = "indicmask-golden-corpus-secret-not-for-real-data"
SCRIPTS = {
    "devanagari", "bengali", "gurmukhi", "gujarati", "odia", "tamil", "telugu", "kannada",
    "malayalam", "fullwidth",
}  # fmt: skip


def _load() -> list[tuple[str, dict[str, Any]]]:
    cases = []
    for path in sorted(GOLDEN_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            cases.append((path.stem, json.loads(line)))
    return cases


CASES = _load()


@pytest.mark.parametrize(("family", "case"), CASES, ids=[c["id"] for _, c in CASES])
def test_golden_case(family: str, case: dict[str, Any]) -> None:
    analyzer = Analyzer(**case.get("options", {}))
    found = [
        {"entity": f.entity, "start": f.start, "end": f.end, "value": f.value_in(case["text"])}
        for f in analyzer.analyze(case["text"])
    ]
    assert found == case["expect"]


MASKED = [(family, case) for family, case in CASES if "masked" in case]


@pytest.mark.parametrize(("family", "case"), MASKED, ids=[c["id"] for _, c in MASKED])
def test_golden_masked_output(family: str, case: dict[str, Any]) -> None:
    analyzer = Analyzer(**case.get("options", {}))
    for strategy, expected in case["masked"].items():
        options = case.get("masker", {})
        masker = Masker(analyzer, strategy=strategy, secret=GOLDEN_SECRET, **options)
        assert masker.mask(case["text"]).text == expected, strategy


def test_masked_cases_cover_every_strategy_and_entity() -> None:
    assert len(MASKED) >= 30
    for _, case in MASKED:
        assert set(case["masked"]) == set(STRATEGIES)
    entities = {item["entity"] for _, case in MASKED for item in case["expect"]}
    assert entities == set(Analyzer().supported_entities)
    tags = {tag for _, case in MASKED for tag in case["tags"]}
    assert {"transcript:en", "transcript:hinglish", "transcript:hi", "same_value"} <= tags
    assert {key for _, case in MASKED for key in case.get("masker", {})} == {"keep_categories"}


@pytest.mark.parametrize(("family", "case"), CASES, ids=[c["id"] for _, c in CASES])
def test_case_is_well_formed(family: str, case: dict[str, Any]) -> None:
    assert set(case) <= CASE_KEYS
    assert {"id", "tags", "text", "expect"} <= set(case)
    assert case["id"].startswith(f"{family}-")
    assert set(case.get("options", {})) <= OPTION_KEYS
    assert "detect" in case["tags"] or "not_detect" in case["tags"]
    assert ("detect" in case["tags"]) == bool(case["expect"])
    previous_end = 0
    for item in case["expect"]:
        assert set(item) == {"entity", "start", "end", "value"}
        assert previous_end <= item["start"] < item["end"]
        assert case["text"][item["start"] : item["end"]] == item["value"]
        previous_end = item["end"]


def test_corpus_size_and_unique_ids() -> None:
    ids = [case["id"] for _, case in CASES]
    assert len(ids) >= 500
    assert len(set(ids)) == len(ids)


def _tags() -> set[str]:
    return {tag for _, case in CASES for tag in case["tags"]}


def test_every_entity_is_detected_somewhere() -> None:
    detected = {item["entity"] for _, case in CASES for item in case["expect"]}
    assert detected == set(Analyzer().supported_entities)


def test_every_digit_script_is_covered() -> None:
    assert {f"script:{name}" for name in SCRIPTS} <= _tags()


def test_every_profile_has_detect_and_not_detect_cases() -> None:
    for profile in PROFILES:
        tagged = [c["tags"] for _, c in CASES if f"profile:{profile}" in c["tags"]]
        assert any("detect" in tags for tags in tagged), profile
        assert any("not_detect" in tags for tags in tagged), profile


def test_transcripts_cover_three_languages() -> None:
    transcripts = [c["tags"] for _, c in CASES if "transcript" in c["tags"]]
    assert len(transcripts) >= 100
    for language in ("en", "hinglish", "hi"):
        tagged = [tags for tags in transcripts if f"transcript:{language}" in tags]
        assert any("detect" in tags for tags in tagged), language
        assert any("not_detect" in tags for tags in tagged), language


def test_names_and_languages_are_covered() -> None:
    tags = _tags()
    assert {"cue:honorific", "cue:self_intro", "cue:form_field"} <= tags
    assert {"language:hi", "language:hinglish"} <= tags


def test_required_themes_are_covered() -> None:
    themes = {"near_miss", "emoji", "mixed_script", "zero_width", "log", "json", "overlap"}
    assert themes | {"regression", "context", "evasion"} <= _tags()


def test_golden_files_are_jsonl_with_lf() -> None:
    for path in GOLDEN_DIR.glob("*.jsonl"):
        data = Path(path).read_bytes()
        assert b"\r\n" not in data
        assert data.endswith(b"\n")
