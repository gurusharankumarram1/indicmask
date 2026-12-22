"""Synthetic benchmark accuracy, workloads and output."""

from __future__ import annotations

import json

import benchmark
import pytest
from bench import accuracy, corpus, perf
from devtasks.env import TS_DIR, npm, run
from spoken_numbers import Sample

from indicmask import Analyzer


def test_generated_samples_are_reproducible_and_cover_every_entity() -> None:
    data = accuracy.samples(scale=0.05)
    assert data == accuracy.samples(scale=0.05)
    entities = {e for group in data.values() for sample in group for e, _, _ in sample.expected}
    assert entities == set(Analyzer().supported_entities)
    assert not any(s.expected for s in data["clean"])
    for group in data.values():
        for sample in group:
            assert all(0 <= a < b <= len(sample.text) for _, a, b in sample.expected)


def test_regression_samples_match_exact_spans() -> None:
    cases = corpus.regressions()
    scores = accuracy.evaluate(Analyzer().analyze, cases)
    assert scores == {
        "BANK_ACCOUNT": accuracy.Scores(2, 0, 0),
        "VOTER_ID": accuracy.Scores(2, 0, 0),
    }


def test_exact_span_counts_both_sides_of_a_mismatch() -> None:
    sample = Sample("PAN ABCPE1234F", (("PAN", 4, 13),))
    scores = accuracy.evaluate(Analyzer().analyze, [sample])
    assert scores["PAN"] == accuracy.Scores(0, 1, 1)
    assert accuracy.total(scores).precision == accuracy.total(scores).recall == 0
    bad = dict.fromkeys(accuracy.TARGETS, scores["PAN"])
    assert accuracy.gate(bad, accuracy.Clean(2, 10_000))
    assert accuracy.Clean(0, 0).per_10k_tokens == 0


def test_speed_workloads_without_timing_thresholds() -> None:
    assert perf.percentile([5, 1, 3], 50) == 3
    assert perf.percentile([1, 3], 95) == pytest.approx(2.9)
    data = perf.python_times(3, 1)
    assert set(data) == {"typical", "clean", "proxy"}
    for row in data.values():
        assert row["p95_ms"] >= row["p50_ms"] >= 0
    assert len(perf.log_bytes(4096)) >= 4096
    assert perf.cli_times(4096)["mib_s"] > 0


def test_benchmark_output_only_contains_metrics(capsys: pytest.CaptureFixture[str]) -> None:
    assert run([npm(), "run", "--silent", "build"], cwd=TS_DIR) == 0
    capsys.readouterr()
    benchmark.run(scale=0.02, iterations=3, warmup=1, log_size=4096)
    result = json.loads(capsys.readouterr().out)
    assert result["samples"] == 634
    assert set(result["node"]) == {"typical", "clean"}
    assert "ABC1234567" not in str(result)
    assert "234123412346" not in str(result)
