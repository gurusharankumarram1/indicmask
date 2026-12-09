"""Streaming analysis gives the same findings as analyzing the whole text."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from indicmask import Analyzer
from indicmask import analyzer as analyzer_module

PIECES = [
    "mob 98765 43210 ", "aadhaar ४९८७ १२३४ ५६७९. ", "PAN ABCPE1234F ", "pin 560001 ",
    "a.b@gmail.com ", "9 8 7 6 5 4 3 2 1 0 ", "filler text here ", "\n", "😀 ",
    "card 4111 1111 1111 1111 ", "DOB 12/05/1990 ",
]  # fmt: skip
ANALYZER = Analyzer()


def _chunks(text: str, cuts: list[int]) -> Iterator[str]:
    last = 0
    for cut in sorted(set(cuts)):
        yield text[last:cut]
        last = cut
    yield text[last:]


@contextmanager
def small_window() -> Iterator[None]:
    saved = analyzer_module.STREAM_WINDOW
    analyzer_module.STREAM_WINDOW = 64
    try:
        yield
    finally:
        analyzer_module.STREAM_WINDOW = saved


@settings(max_examples=40, deadline=None)
@given(
    st.lists(st.sampled_from(PIECES), min_size=1, max_size=160).map("".join),
    st.lists(st.integers(0, 3000), max_size=12),
)
def test_stream_matches_whole_text(text: str, cuts: list[int]) -> None:
    expected = ANALYZER.analyze(text)
    with small_window():
        assert list(ANALYZER.analyze_stream(_chunks(text, cuts))) == expected


def test_one_character_chunks_over_several_windows() -> None:
    text = "".join(PIECES) * 12
    with small_window():
        assert list(ANALYZER.analyze_stream(iter(text))) == ANALYZER.analyze(text)


def test_default_window_is_large() -> None:
    assert analyzer_module.STREAM_WINDOW >= 65_536


def test_offsets_are_relative_to_the_whole_stream() -> None:
    chunks = ["x" * 200, " mob 98765 43210 ", "y" * 200]
    (finding,) = ANALYZER.analyze_stream(chunks)
    assert finding.value_in("".join(chunks)) == "98765 43210"
    assert finding.start == 205


def test_empty_stream_and_empty_chunks() -> None:
    assert list(ANALYZER.analyze_stream([])) == []
    assert list(ANALYZER.analyze_stream(["", "", ""])) == []


def test_stream_ignores_the_whole_text_size_limit() -> None:
    analyzer = Analyzer(max_input_chars=100)
    chunks = ["filler " * 20, "mob 98765 43210 "] * 5
    assert len(list(analyzer.analyze_stream(chunks))) == 5


def test_stream_rejects_non_string_chunks() -> None:
    with pytest.raises(TypeError):
        list(ANALYZER.analyze_stream([b"98765"]))  # type: ignore[list-item]


def test_findings_are_yielded_before_the_stream_ends() -> None:
    def source() -> Iterator[str]:
        yield "mob 98765 43210 " + "z" * 3000
        raise AssertionError("stream read past the first finding")

    with small_window():
        assert next(iter(ANALYZER.analyze_stream(source()))).entity == "PHONE"


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.sampled_from(PIECES), max_size=40),
    st.lists(st.integers(0, 2000), max_size=8),
)
def test_zones_cover_the_text_in_order_with_their_findings(
    pieces: list[str], cuts: list[int]
) -> None:
    text = "".join(pieces)
    with small_window():
        zones = list(ANALYZER._zones(_chunks(text, cuts)))
    assert zones[0].start == 0
    assert zones[-1].end == len(text)
    for before, after in itertools.pairwise(zones):
        assert before.end == after.start
    found = []
    for zone in zones:
        offset = zone.buffer_start
        assert zone.buffer_start <= zone.start <= zone.end <= offset + len(zone.buffer)
        assert zone.buffer == text[offset : offset + len(zone.buffer)]
        assert all(zone.start <= f.start < zone.end for f in zone.findings)
        found += zone.findings
    assert found == ANALYZER.analyze(text)


def test_zones_of_empty_input() -> None:
    zones = list(ANALYZER._zones([]))
    assert [(z.start, z.end, z.buffer, z.findings) for z in zones] == [(0, 0, "", [])]
