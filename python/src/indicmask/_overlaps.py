"""Choose among overlapping candidates.

Candidates are ranked by score, then span length, then start, then recognizer
order. Taking them in that order, a candidate is kept unless it overlaps one
already kept. Kept spans are held sorted, so each check is a binary search.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from typing import NamedTuple, Protocol, TypeVar


class Ranked(Protocol):
    @property
    def start(self) -> int: ...
    @property
    def end(self) -> int: ...
    @property
    def score(self) -> float: ...
    @property
    def order(self) -> int: ...


class Candidate(NamedTuple):
    start: int
    end: int
    score: float
    order: int


T = TypeVar("T", bound=Ranked)


def _priority(c: Ranked) -> tuple[float, int, int, int]:
    return (-c.score, c.start - c.end, c.start, c.order)


def resolve_overlaps(candidates: Sequence[T]) -> list[T]:
    """Non-overlapping winners, sorted by start."""
    starts: list[int] = []
    kept: list[T] = []
    for cand in sorted(candidates, key=_priority):
        i = bisect_right(starts, cand.start)
        if i > 0 and kept[i - 1].end > cand.start:
            continue
        if i < len(kept) and kept[i].start < cand.end:
            continue
        starts.insert(i, cand.start)
        kept.insert(i, cand)
    return kept
