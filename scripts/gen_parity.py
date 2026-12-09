"""Write the cases that the TypeScript engine must reproduce exactly.

The Python engine is the reference. This script analyzes and masks a seeded
set of synthetic texts with it and writes every result, with all details
(scores, reasons, recognizer ids, masked output of every strategy), to
`ts/test/parity/cases.jsonl`. The TypeScript tests read that file; a Python
test checks that it is up to date, so the two engines cannot drift apart
unnoticed.

Texts: every golden corpus text under several options, synthetic transcript
samples, application log lines, and random mixtures of
synthetic values, context words, cues, emoji, Indic text, zero-width
characters and look-alike letters. Offsets count code points, as in Python.

    python scripts/gen_parity.py           # rewrite the file
    python scripts/gen_parity.py --check   # fail when it is stale
"""

from __future__ import annotations

import itertools
import json
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import spoken_numbers as spoken
import synthetic_logs

from indicmask import Analyzer, Masker
from indicmask.masking import STRATEGIES

ROOT = Path(__file__).resolve().parents[1]

PARITY_FILE = ROOT / "ts" / "test" / "parity" / "cases.jsonl"
GOLDEN_DIR = ROOT / "spec" / "golden"
# Synthetic key, shared with the golden tests.
GOLDEN_KEY = "indicmask-golden-corpus-secret-not-for-real-data"
SEED = 20_261_201
MIXTURES = 400
SPOKEN = 150
LOG_CASES = 60
GOLDEN_VARIANTS: tuple[dict[str, Any], ...] = (
    {"profile": "strict"},
    {"profile": "paranoid"},
    {"transcript": "on", "threshold": 0.3},
)
NOISE = (
    "order #4500123987", "₹2,499.00", "v2.4.1", "10:30 baje", "😀", "👍🏽", "नमस्ते",
    "\u200b", "  ", "\n", "\r\n", "Mr", "Smt", "श्री", "my name is", "mera naam", "Name:",
    "NAME:", "name:", "मेरा नाम", "mobile", "mob no", "aadhaar", "आधार", "PAN", "account no",
    "a/c", "DOB", "janm tithi", "pin", "pincode", "GSTIN", "IFSC", "card", "UPI", "email",
    "passport", "voter id", "ABHA", "VID", "licence", "gaadi", "Sri Lanka", "Ms Word", "hai",
    "aur", "and", "फिर", "nau", "do", "ek", "teen", "double", "triple", "zero", "<PHONE_1>",
    "<NAME_2>", "<AADHAAR_9>", "IP 192.168.10.12", "2026-11-24T10:15:00Z", "id=", "(", ")",
    "S", "O", "l", "|", "B", "I", "ठीक है", "ਸਤ ਸ੍ਰੀ", "வணக்கம்", "\u00a0", "\u2009", "-", "/",
)  # fmt: skip
SEPARATORS = (" ", " ", " ", ", ", "\n", " - ", ": ", "")
PROFILES = ("strict", "balanced", "paranoid")
TRANSCRIPT = ("auto", "on", "off")


def _golden() -> list[dict[str, Any]]:
    cases = []
    for path in sorted(GOLDEN_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            cases.append(json.loads(line))
    return cases


def _values(golden: Sequence[dict[str, Any]]) -> list[str]:
    """Every expected value of the golden corpus: synthetic identifiers in many forms."""
    return sorted({item["value"] for case in golden for item in case["expect"]})


def _homoglyphs(rng: random.Random, value: str) -> str:
    swap = {"0": "O", "1": "l", "5": "S", "8": "B"}
    return "".join(swap[ch] if ch in swap and rng.random() < 0.15 else ch for ch in value)


def _zero_width(rng: random.Random, value: str) -> str:
    if len(value) < 3 or rng.random() < 0.7:
        return value
    i = rng.randrange(1, len(value))
    return value[:i] + rng.choice("\u200b\u200c\u2060") + value[i:]


def _fragment(rng: random.Random, values: Sequence[str]) -> str:
    kind = rng.random()
    if kind < 0.45:
        value = rng.choice(values)
        return _zero_width(rng, _homoglyphs(rng, value) if rng.random() < 0.2 else value)
    if kind < 0.55:
        lang = rng.choice(["en", "hinglish", "hi"])
        return spoken.speak(rng, spoken.number(rng, "PHONE"), lang)
    return rng.choice(NOISE)


def _options(rng: random.Random, entities: Sequence[str]) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if rng.random() < 0.5:
        options["profile"] = rng.choice(PROFILES)
    if rng.random() < 0.3:
        options["transcript"] = rng.choice(TRANSCRIPT)
    if rng.random() < 0.2:
        options["threshold"] = rng.choice([0.0, 0.3, 0.65, 0.8, 1.0])
    if rng.random() < 0.1:
        options["entities"] = sorted(rng.sample(list(entities), 6))
    elif rng.random() < 0.1:
        options["exclude"] = sorted(rng.sample(list(entities), 3))
    if rng.random() < 0.1:
        options["require_context"] = sorted(rng.sample(list(entities), 3))
    return options


def _mixture(rng: random.Random, values: Sequence[str]) -> str:
    count = rng.randint(1, 12)
    parts = [_fragment(rng, values) for _ in range(count)]
    return "".join(p + rng.choice(SEPARATORS) for p in parts).strip(" ")


def _findings(analyzer: Analyzer, text: str) -> list[list[Any]]:
    return [
        [f.entity, f.start, f.end, f.score, list(f.reasons), f.recognizer_id]
        for f in analyzer.analyze(text)
    ]


def _masked(analyzer: Analyzer, text: str) -> dict[str, str]:
    out: dict[str, str] = {
        s: Masker(analyzer, strategy=s, secret=GOLDEN_KEY).mask(text).text for s in STRATEGIES
    }
    keep = Masker(analyzer, strategy="fake", secret=GOLDEN_KEY, keep_categories=True)
    out["fake_keep"] = keep.mask(text).text
    return out


def _case(case_id: str, text: str, options: dict[str, Any], *, masked: bool) -> dict[str, Any]:
    analyzer = Analyzer(**options)
    case: dict[str, Any] = {"id": case_id, "options": options, "text": text}
    case["findings"] = _findings(analyzer, text)
    if masked and case["findings"]:
        case["masked"] = _masked(analyzer, text)
    return case


def build_cases() -> list[dict[str, Any]]:
    """Every parity case, in a fixed order."""
    golden = _golden()
    cases = [_case(f"golden:{c['id']}", c["text"], c.get("options", {}), masked=True)
             for c in golden]  # fmt: skip
    for number, options in enumerate(GOLDEN_VARIANTS, 1):
        cases += [
            _case(f"golden-{number}:{c['id']}", c["text"], options, masked=False) for c in golden
        ]
    said = spoken.generate(SPOKEN, seed=SEED)
    cases += [_case(f"spoken:{i}", s.text, {}, masked=True) for i, s in enumerate(said)]
    lines = list(itertools.islice(synthetic_logs.log_lines(seed=SEED), LOG_CASES * 5))
    cases += [
        _case(f"log:{i}", "".join(lines[5 * i : 5 * i + 5]), {}, masked=True)
        for i in range(LOG_CASES)
    ]
    # Seeded synthetic data, not security: a plain pseudo-random generator is right here.
    rng = random.Random(SEED)  # noqa: S311  # nosec B311
    values, entities = _values(golden), Analyzer().supported_entities
    for i in range(MIXTURES):
        text, options = _mixture(rng, values), _options(rng, entities)
        cases.append(_case(f"mixture:{i}", text, options, masked=True))
    return cases


def meta() -> dict[str, Any]:
    """Engine facts the TypeScript side must share."""
    analyzer = Analyzer()
    return {"id": "meta", "overlap": analyzer._overlap, "entities": analyzer.supported_entities}


def render() -> str:
    lines = [json.dumps(meta(), ensure_ascii=False)]
    lines += [json.dumps(case, ensure_ascii=False) for case in build_cases()]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    expected = render()
    if argv == ["--check"]:
        current = PARITY_FILE.read_text(encoding="utf-8") if PARITY_FILE.is_file() else ""
        if current != expected:
            print("parity cases are stale: run python scripts/gen_parity.py")
            return 1
        return 0
    if argv:
        print("usage: python scripts/gen_parity.py [--check]", file=sys.stderr)
        return 2
    PARITY_FILE.parent.mkdir(parents=True, exist_ok=True)
    PARITY_FILE.write_bytes(expected.encode("utf-8"))
    print(f"wrote {PARITY_FILE.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
