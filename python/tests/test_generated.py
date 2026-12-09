"""Generated files: spec copies inside the packages and the entities doc."""

from __future__ import annotations

import json
from pathlib import Path

import gen_entities_doc
import pytest
import sync_spec
from helpers import REPO_ROOT

RECOGNIZERS = {
    "defaults": {
        "threshold": 0.5,
        "context_boost": 0.35,
        "context_before": 60,
        "context_after": 25,
    },
    "recognizers": [
        {
            "id": "pan.default",
            "entity": "PAN",
            "base_score": 0.8,
            "validator": "pan_holder_type",
            "trigger": "upper_run",
            "requires_context": False,
        },
        {
            "id": "aadhaar.default",
            "entity": "AADHAAR",
            "base_score": 0.75,
            "validator": "aadhaar_verhoeff",
            "trigger": "digits",
            "requires_context": False,
        },
        {
            "id": "ifsc.default",
            "entity": "IFSC",
            "base_score": 0.6,
            "validator": None,
            "trigger": "upper_run",
            "requires_context": True,
        },
    ],
}


def _make_spec(root: Path) -> Path:
    spec = root / "spec"
    for sub in ("lexicon", "numbers", "golden"):
        (spec / sub).mkdir(parents=True)
    (spec / "recognizers.json").write_text(json.dumps(RECOGNIZERS), encoding="utf-8")
    (spec / "recognizers.schema.json").write_text("{}", encoding="utf-8")
    (spec / "lexicon" / "en.json").write_text('{"lang": "en"}', encoding="utf-8")
    (spec / "numbers" / "hi.json").write_text('{"lang": "hi"}', encoding="utf-8")
    (spec / "golden" / "cases.json").write_text("[]", encoding="utf-8")
    return spec


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, list[Path]]:
    return _make_spec(tmp_path), [tmp_path / "py" / "_spec", tmp_path / "ts" / "_spec"]


def test_first_sync_copies_shipped_files(layout: tuple[Path, list[Path]]) -> None:
    spec, targets = layout
    changed = sync_spec.sync(spec, targets)
    assert changed
    for target in targets:
        files = sorted(p.relative_to(target).as_posix() for p in target.rglob("*.json"))
        assert files == ["lexicon/en.json", "numbers/hi.json", "recognizers.json"]
        assert (target / "recognizers.json").read_bytes() == (
            spec / "recognizers.json"
        ).read_bytes()


def test_second_sync_reports_no_drift(layout: tuple[Path, list[Path]]) -> None:
    spec, targets = layout
    sync_spec.sync(spec, targets)
    assert sync_spec.sync(spec, targets) == []


def test_modified_copy_is_drift_and_restored(layout: tuple[Path, list[Path]]) -> None:
    spec, targets = layout
    sync_spec.sync(spec, targets)
    (targets[1] / "lexicon" / "en.json").write_text("{}", encoding="utf-8")
    assert len(sync_spec.sync(spec, targets)) == 1
    assert (targets[1] / "lexicon" / "en.json").read_bytes() == (
        spec / "lexicon" / "en.json"
    ).read_bytes()


def test_stale_extra_file_is_drift_and_removed(layout: tuple[Path, list[Path]]) -> None:
    spec, targets = layout
    sync_spec.sync(spec, targets)
    stale = targets[0] / "lexicon" / "old.json"
    stale.write_text("{}", encoding="utf-8")
    assert len(sync_spec.sync(spec, targets)) == 1
    assert not stale.exists()


def test_main_fails_on_drift_then_passes(layout: tuple[Path, list[Path]]) -> None:
    spec, targets = layout
    assert sync_spec.run(spec, targets) == 1
    assert sync_spec.run(spec, targets) == 0


def test_repository_spec_copies_are_in_sync() -> None:
    assert sync_spec.sync(sync_spec.SPEC_DIR, sync_spec.TARGETS, write=False) == []


def test_entities_doc_without_spec_says_none_defined(tmp_path: Path) -> None:
    text = gen_entities_doc.render(tmp_path / "missing.json")
    assert text.startswith("# Entities\n")
    assert "No entities are defined yet." in text
    assert "Do not edit" in text


def test_entities_doc_lists_recognizers_sorted(layout: tuple[Path, list[Path]]) -> None:
    spec, _ = layout
    text = gen_entities_doc.render(spec / "recognizers.json")
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert [r.split("|")[1].strip() for r in rows] == ["`AADHAAR`", "`IFSC`", "`PAN`"]
    assert "| `AADHAAR` | `aadhaar.default` | 0.75 | no | `aadhaar_verhoeff` | `digits` |" in rows
    assert "| `IFSC` | `ifsc.default` | 0.6 | yes | none | `upper_run` |" in rows
    assert "threshold 0.5" in text
    assert "boost of 0.35" in text
    assert "60 characters before" in text
    assert "25 after" in text


def test_update_doc_rewrites_only_when_stale(tmp_path: Path) -> None:
    doc = tmp_path / "entities.md"
    missing = tmp_path / "none.json"
    assert gen_entities_doc.update(missing, doc) is True
    assert gen_entities_doc.update(missing, doc) is False
    doc.write_text("edited by hand\n", encoding="utf-8")
    assert gen_entities_doc.update(missing, doc) is True


def test_repository_entities_doc_is_current() -> None:
    expected = gen_entities_doc.render(REPO_ROOT / "spec" / "recognizers.json")
    assert (REPO_ROOT / "docs" / "entities.md").read_text(encoding="utf-8") == expected


def test_entities_doc_lists_names_and_spoken_numbers() -> None:
    text = gen_entities_doc.render(REPO_ROOT / "spec" / "recognizers.json")
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert "| `NAME` | `name.honorific` | 0.7 | cue | none | `cue_words` |" in rows
    assert "| `PHONE` | `transcript.phone` | 0.7 | no | `mobile` | `number_words` |" in rows
    assert "| `PINCODE` | `transcript.pincode` | 0.3 | yes | none | `number_words` |" in rows
    assert "transcript" in text.lower()
    assert "most 3 words" in text
