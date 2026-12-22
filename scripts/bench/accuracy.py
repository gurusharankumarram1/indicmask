"""Exact entity and span metrics for synthetic samples."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from spoken_numbers import Sample, generate

from indicmask import Analyzer, Finding

from . import corpus

SEED = 20_261_125
TRANSCRIPT_SAMPLES = 3_000
TARGETS = {
    "strong": (0.99, 0.98),
    "standard": (0.96, 0.95),
    "context": (0.92, 0.85),
    "transcript": (0.95, 0.90),
    "evasion": (0.95, 0.90),
    "names": (0.92, 0.85),
}
MAX_FP_PER_10K_TOKENS = 1.0
Analyze = Callable[[str], list[Finding]]


@dataclass(frozen=True)
class Scores:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    def __add__(self, other: Scores) -> Scores:
        return Scores(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)


@dataclass(frozen=True)
class Clean:
    findings: int
    tokens: int

    @property
    def per_10k_tokens(self) -> float:
        return 10_000 * self.findings / self.tokens if self.tokens else 0.0


def evaluate(analyze: Analyze, samples: Sequence[Sample]) -> dict[str, Scores]:
    scores: dict[str, Scores] = {}

    def add(entity: str, tp: int = 0, fp: int = 0, fn: int = 0) -> None:
        scores[entity] = scores.get(entity, Scores(0, 0, 0)) + Scores(tp, fp, fn)

    for sample in samples:
        predicted = {(f.entity, f.start, f.end) for f in analyze(sample.text)}
        expected = set(sample.expected)
        for entity, _, _ in predicted & expected:
            add(entity, tp=1)
        for entity, _, _ in predicted - expected:
            add(entity, fp=1)
        for entity, _, _ in expected - predicted:
            add(entity, fn=1)
    return dict(sorted(scores.items()))


def total(scores: Mapping[str, Scores]) -> Scores:
    return sum(scores.values(), Scores(0, 0, 0))


def false_positives(analyze: Analyze, samples: Sequence[Sample]) -> Clean:
    found = sum(len(analyze(sample.text)) for sample in samples)
    return Clean(found, sum(len(sample.text.split()) for sample in samples))


def gate(groups: Mapping[str, Scores], clean: Clean) -> list[str]:
    failures = []
    for name, (precision, recall) in TARGETS.items():
        scores = groups[name]
        if scores.precision < precision:
            failures.append(f"{name} precision {scores.precision:.4f} is below {precision:.2f}")
        if scores.recall < recall:
            failures.append(f"{name} recall {scores.recall:.4f} is below {recall:.2f}")
    if clean.per_10k_tokens > MAX_FP_PER_10K_TOKENS:
        failures.append(
            f"clean text has {clean.per_10k_tokens:.2f} findings per 10,000 tokens "
            f"(at most {MAX_FP_PER_10K_TOKENS:.0f})"
        )
    return failures


def samples(seed: int = SEED, scale: float = 1.0) -> dict[str, list[Sample]]:
    groups = corpus.build(seed, scale)
    groups["transcript"] = generate(max(1, round(TRANSCRIPT_SAMPLES * scale)), seed)
    return groups


def _row(scores: Scores) -> dict[str, float]:
    return {"precision": round(scores.precision, 4), "recall": round(scores.recall, 4),
            "tp": scores.tp, "fp": scores.fp, "fn": scores.fn}  # fmt: skip


def measure(scale: float) -> tuple[dict[str, object], list[str]]:
    check = Analyzer().analyze
    data = samples(scale=scale)
    groups = {name: total(evaluate(check, data[name])) for name in TARGETS}
    clean = false_positives(check, data["clean"])
    return {
        "seed": SEED,
        "samples": sum(len(group) for group in data.values()),
        "groups": {name: _row(scores) for name, scores in groups.items()},
        "clean": {"findings": clean.findings, "tokens": clean.tokens},
    }, gate(groups, clean)
