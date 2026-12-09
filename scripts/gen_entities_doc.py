"""Generate docs/entities.md from spec/recognizers.json.

The document is never edited by hand. Running this script rewrites it and exits
with 1 when it was stale, so an outdated copy can never pass a check run.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from devtasks.env import ROOT

SPEC_FILE = ROOT / "spec" / "recognizers.json"
DOC_FILE = ROOT / "docs" / "entities.md"

HEADER = """# Entities

<!-- Generated from spec/recognizers.json by scripts/gen_entities_doc.py. Do not edit by hand. -->

"""
TABLE_HEAD = """| Entity | Recognizer | Base score | Needs context | Validator | Trigger |
|---|---|---|---|---|---|
"""
SCORING = """Each candidate starts at its base score. When a context word for its entity
appears within {context_before} characters before or {context_after} after it, the score gets a
boost of {context_boost} (capped at 1.0). Findings below the threshold {threshold} are dropped.
Recognizers marked "needs context" report nothing without a context word.

Names (`NAME`) are found only right after a cue: an honorific, a
self-introduction or a form field. The cue is their context. A name has at
most {max_words} words and ends before the first stopword.

Rows with the trigger `number_words` read identifiers written as number words
in transcripts ("nau aath saat ...", "double nine"), in English, Hinglish and
Hindi. Such a run must have at least {min_tokens_auto} number tokens in the
default `transcript="auto"` mode.

"""


def _code(value: Any) -> str:
    return f"`{value}`" if value else "none"


def _needs_context(value: object) -> str:
    if isinstance(value, str):
        return value
    return "yes" if value else "no"


def _row(entry: dict[str, Any]) -> str:
    cells = [
        _code(entry["entity"]),
        _code(entry["id"]),
        f"{entry['base_score']:g}",
        _needs_context(entry.get("requires_context")),
        _code(entry.get("validator")),
        _code(entry.get("trigger")),
    ]
    return "| " + " | ".join(cells) + " |\n"


def _extra_rows(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Table rows for name cues and transcript targets, shaped like recognizer entries."""
    names = [
        {"entity": "NAME", "id": cue["id"], "base_score": cue["base_score"],
         "requires_context": "cue", "validator": None, "trigger": "cue_words"}
        for cue in spec.get("names", {}).get("cues", [])
    ]  # fmt: skip
    spoken = [
        {**target, "trigger": "number_words"}
        for target in spec.get("transcript", {}).get("targets", [])
    ]
    return names + spoken


def render(spec_file: Path) -> str:
    """Return the full Markdown text of the entities document."""
    if not spec_file.is_file():
        return HEADER + "No entities are defined yet.\n"
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    entries = [*spec["recognizers"], *_extra_rows(spec)]
    rows = sorted(entries, key=lambda e: (e["entity"], e["id"]))
    values = {k: f"{v:g}" for k, v in spec["defaults"].items()}
    values["max_words"] = str(spec.get("names", {}).get("max_words", 3))
    values["min_tokens_auto"] = str(spec.get("transcript", {}).get("min_tokens_auto", 6))
    return HEADER + SCORING.format(**values) + TABLE_HEAD + "".join(_row(e) for e in rows)


def update(spec_file: Path, doc_file: Path) -> bool:
    """Rewrite the document if needed; return True when it was stale."""
    expected = render(spec_file)
    current = doc_file.read_text(encoding="utf-8") if doc_file.is_file() else None
    if current == expected:
        return False
    doc_file.parent.mkdir(parents=True, exist_ok=True)
    doc_file.write_text(expected, encoding="utf-8", newline="\n")
    return True


def main(argv: Sequence[str]) -> int:
    if argv:
        print("usage: python scripts/gen_entities_doc.py", file=sys.stderr)
        return 2
    if update(SPEC_FILE, DOC_FILE):
        print("docs: docs/entities.md was stale and has been regenerated; review and commit it")
        return 1
    print("docs: docs/entities.md is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
