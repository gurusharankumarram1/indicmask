"""Recognizers scanned only near digits or '@' find exactly what a full scan finds."""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from indicmask import Analyzer
from indicmask.recognizers import (
    anchor_windows,
    builtin_recognizers,
    dense_anchors,
    hoist_first_char,
    scan_windows,
)

PIECES = [
    "98765 43210", "+91-9123456789", "2345 6789 0124", "ABCPE1234F", "27AAPFU0939F1ZV",
    "a.b@gmail.com", "ramesh.k@okaxis", "4111 1111 1111 1111", "SBIN0001234", "MH 12 AB 1234",
    "22 BH 1234 AB", "MH14 20110062821", "ABC1234567", "J8369854", "91-2345-6789-0123",
    "560001", "12/05/1990", "12 May 1990", "May 12, 1990", "1990-05-12", " ", "  ", "x",
    "abc ", "-", ".", "@", "1", "12", "नाम ", "\n",
]  # fmt: skip


def test_windows_merge_and_count_anchors() -> None:
    text = "ab 12 cd 3 " + "x" * 40 + " 456"
    assert anchor_windows(text, "digit", 3, False) == [
        (0, 13, 3),
        (49, 55, 3),
    ]
    assert anchor_windows("no digits", "digit", 3, False) == []
    assert anchor_windows("a@b x@y", "at", 1, False) == [
        (0, 3, 1),
        (4, 7, 1),
    ]
    assert anchor_windows("a@b@c", "at", 1, False) == [(0, 5, 2)]


def test_both_window_kinds_come_from_one_scan() -> None:
    text = "pan ABCPE1234F, mob 98765 43210"
    windows = scan_windows(text, "digit", 5)
    assert windows[True] == [(4, 15, 4), (20, 25, 5), (26, 31, 5)]
    assert windows[False] == [(4, 31, 14)]


def test_spaceless_windows_stop_at_spaces() -> None:
    text = "mail me at abc@x.in today"
    assert anchor_windows(text, "at", 20, True) == [(11, 19, 1)]
    assert anchor_windows("x 12345 y", "digit", 9, True) == [(2, 7, 5)]
    assert anchor_windows("12345", "digit", 9, True) == [(0, 5, 5)]


@settings(max_examples=150, deadline=None)
@given(st.lists(st.sampled_from(PIECES), max_size=40).map("".join))
def test_windowed_scan_equals_full_scan(text: str) -> None:
    for recognizer in builtin_recognizers():
        margin = recognizer.spec.max_len
        windows = anchor_windows(text, recognizer.anchor, margin, recognizer.spaceless)
        assert list(recognizer.find_in(text, windows)) == list(recognizer.find(text))


def test_every_builtin_recognizer_has_an_anchor() -> None:
    for recognizer in builtin_recognizers():
        assert recognizer.anchor in {"digit", "at"}
        assert recognizer.min_anchor >= 1


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("(?<![A-Za-z0-9])[2-9][0-9]{3}", "[2-9](?<![A-Za-z0-9][2-9])[0-9]{3}"),
        ("(?<![A-Za-z0-9])[A-Z]{3}[0-9]", "[A-Z](?<![A-Za-z0-9][A-Z])[A-Z]{2}[0-9]"),
        ("(?<![0-9])[0-9]{1,2}/", "[0-9](?<![0-9][0-9])[0-9]{0,1}/"),
        ("(?<![0-9])[0-9]{2,2}x", "[0-9](?<![0-9][0-9])[0-9]{1,1}x"),
        ("(?<![0-9])(?:a|b)", "(?<![0-9])(?:a|b)"),
        ("(?<=[0-9])[0-9]", "(?<=[0-9])[0-9]"),
        ("(?<![0-9])[0-9]{1,3}?x", "(?<![0-9])[0-9]{1,3}?x"),
        ("(?<![0-9]a)[0-9]", "(?<![0-9]a)[0-9]"),
        ("[0-9]{4}", "[0-9]{4}"),
    ],
)
def test_first_character_is_hoisted_before_the_boundary(pattern: str, expected: str) -> None:
    assert hoist_first_char(pattern) == expected


@settings(max_examples=150, deadline=None)
@given(st.lists(st.sampled_from(PIECES), max_size=40).map("".join))
def test_hoisted_patterns_match_exactly_like_the_spec_patterns(text: str) -> None:
    for recognizer in builtin_recognizers():
        flags = re.IGNORECASE if "IGNORECASE" in recognizer.spec.flags else 0
        original = re.compile(recognizer.spec.pattern, flags)
        assert [m.span() for m in recognizer.regex.finditer(text)] == [
            m.span() for m in original.finditer(text)
        ]


@settings(max_examples=100, deadline=None)
@given(st.lists(st.sampled_from(PIECES), max_size=60).map("".join))
def test_dense_text_is_scanned_whole_with_the_same_findings(text: str) -> None:
    from indicmask import recognizers  # noqa: PLC0415

    saved = recognizers.DENSE_RUNS_PER_CHAR
    try:
        recognizers.DENSE_RUNS_PER_CHAR = 0.0  # every text counts as dense: whole scans
        whole = Analyzer().analyze(text)
        recognizers.DENSE_RUNS_PER_CHAR = 2.0  # no text is dense: windows only
        windowed = Analyzer().analyze(text)
    finally:
        recognizers.DENSE_RUNS_PER_CHAR = saved
    assert whole == windowed


def test_density_of_anchor_runs() -> None:
    assert dense_anchors("a 1 b 2 c 3 d 4", "digit")
    assert not dense_anchors("one number 98765 43210 " + "in a long sentence " * 50, "digit")
    assert not dense_anchors("", "digit")
    assert dense_anchors("@@@@", "at")
