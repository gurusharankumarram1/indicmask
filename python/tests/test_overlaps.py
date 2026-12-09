"""Overlap resolution: priority order and a non-overlapping, sorted result."""

from __future__ import annotations

import itertools

from hypothesis import given
from hypothesis import strategies as st

from indicmask._overlaps import Candidate, resolve_overlaps


def _c(start: int, end: int, score: float, order: int = 0) -> Candidate:
    return Candidate(start, end, score, order)


def test_higher_score_wins_even_when_shorter() -> None:
    assert resolve_overlaps([_c(0, 10, 0.6), _c(2, 5, 0.7)]) == [_c(2, 5, 0.7)]


def test_longer_span_wins_equal_scores() -> None:
    assert resolve_overlaps([_c(2, 5, 0.6), _c(0, 10, 0.6)]) == [_c(0, 10, 0.6)]


def test_earlier_start_wins_equal_score_and_length() -> None:
    assert resolve_overlaps([_c(3, 8, 0.6), _c(1, 6, 0.6)]) == [_c(1, 6, 0.6)]


def test_recognizer_order_breaks_full_ties() -> None:
    assert resolve_overlaps([_c(1, 6, 0.6, 3), _c(1, 6, 0.6, 1)]) == [_c(1, 6, 0.6, 1)]


def test_touching_spans_both_survive_and_result_is_sorted() -> None:
    assert resolve_overlaps([_c(5, 9, 0.5), _c(0, 5, 0.9)]) == [_c(0, 5, 0.9), _c(5, 9, 0.5)]


def test_chains() -> None:
    a, b, c = _c(0, 4, 0.6), _c(3, 7, 0.9), _c(6, 9, 0.6)
    assert resolve_overlaps([a, b, c]) == [b]
    a, b, c = _c(0, 4, 0.9), _c(3, 7, 0.6), _c(6, 9, 0.9)
    assert resolve_overlaps([a, b, c]) == [a, c]


def test_empty() -> None:
    assert resolve_overlaps([]) == []


_SPANS = st.lists(
    st.tuples(
        st.integers(0, 40), st.integers(1, 8), st.sampled_from([0.3, 0.5, 0.7]), st.integers(0, 3)
    ),
    max_size=25,
)


def _priority(c: Candidate) -> tuple[float, int, int, int]:
    return (-c.score, -(c.end - c.start), c.start, c.order)


@given(_SPANS)
def test_result_is_non_overlapping_and_every_dropped_candidate_lost_fairly(
    raw: list[tuple[int, int, float, int]],
) -> None:
    candidates = [_c(s, s + n, score, order) for s, n, score, order in raw]
    kept = resolve_overlaps(candidates)
    assert kept == sorted(kept, key=lambda c: (c.start, c.end))
    for left, right in itertools.pairwise(kept):
        assert left.end <= right.start
    for cand in candidates:
        if cand in kept:
            continue
        rivals = [k for k in kept if k.start < cand.end and cand.start < k.end]
        assert rivals
        assert any(_priority(k) <= _priority(cand) for k in rivals)
