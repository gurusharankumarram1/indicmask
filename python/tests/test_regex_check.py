"""The pattern checker accepts only the bounded regex subset shared by Python and JS."""

from __future__ import annotations

import re

import pytest

from indicmask._regex_check import (
    check_pattern,
    lookahead_width,
    pattern_alphabet,
    required_count,
)
from indicmask.errors import IndicMaskError, UnsafePatternError

SAFE = [
    "(?<![0-9])[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])",
    "(?<![A-Za-z0-9])[A-Z]{3}[ABCFGHLJPT][A-Z][0-9]{4}[A-Z](?![A-Za-z0-9])",
    "(?<![0-9])[0-9](?:[ -]?[0-9]){12,18}(?![0-9])",
    "[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9-]{1,63}\\.){1,8}[A-Za-z]{2,24}",
    "(?:19|20)[0-9]{2}",
    "(?:[ -][0-9]{4}){3}",
    "मई|जून",
    "[\\u0900-\\u097F]{1,5}",
    "\\+91[\\-\\. ]?",
    "a\\.b\\/c",
    "\\x41\\t\\n",
    "(?=a)b(?!c)",
    "(?<=ab|cd)x",
    "(?:a){2}",
    "(a)b",
    "[-a]",
    "[a-]",
    "[^0-9]",
    "a{0,3}?b",
    "[a-z]{0,100}[0-9]{0,100}",
    "[0-9]{0,1000}x[0-9]{0,1000}",
    "[0-9]{0,1000}x{1,3}[0-9]{0,1000}",
    "[0-9]{1,3}[ -]?[0-9]{1,3}",
]

UNSAFE = [
    ("(?i:abc)", "inline flag"),
    ("(?i)abc", "inline flag"),
    ("(a)\\1", "backreference"),
    ("(?P<x>a)", "group syntax"),
    ("(?<x>a)", "group syntax"),
    ("(?>a)", "group syntax"),
    ("(?#note)a", "group syntax"),
    ("(?(1)a|b)", "group syntax"),
    ("\\k<x>", "escape"),
    ("a*", "unbounded"),
    ("a+", "unbounded"),
    ("[0-9]{2,}", "unbounded"),
    ("(?:ab){1,}", "unbounded"),
    ("(?:a|aa){1,5}", "alternation"),
    ("(?:[0-9]{1,3}){1,4}", "nested"),
    ("(?:[0-9]{1,3}[ -]?){1,4}", "nested"),
    ("(?:(?:a[0-9]){1,2}b){2}", "nested"),
    ("(?:a?){1,10}", "nested"),
    ("\\d{3}", "escape"),
    ("\\w", "escape"),
    ("\\s", "escape"),
    ("\\b", "escape"),
    ("\\A", "escape"),
    ("\\p{L}", "escape"),
    ("\\é", "escape"),
    ("a$", "anchor"),
    ("^a", "anchor"),
    ("a.b", "dot"),
    ("(?<=a{1,2})b", "lookbehind"),
    ("(?<=ab|c)x", "lookbehind"),
    ("[", "class"),
    ("[]a]", "class"),
    ("[a[b]", "class"),
    ("[z-a]", "range"),
    ("[\\d]", "escape"),
    ("(", "unbalanced"),
    ("a)", "unbalanced"),
    ("a{", "brace"),
    ("a}", "brace"),
    ("a{,3}", "brace"),
    ("a{3,1}", "quantifier"),
    ("a{2000}", "too large"),
    ("*a", "nothing to repeat"),
    ("a{2}{3}", "nothing to repeat"),
    ("a?+", "nothing to repeat"),
    ("a|*", "nothing to repeat"),
    ("(?:)", "empty"),
    ("", "empty"),
    ("\\u12", "escape"),
    ("\\xZ1", "escape"),
    ("a\\", "escape"),
    ("[0-9]{0,1000}[0-9]{0,1000}x", "ambiguous"),
    ("[0-9]{0,1000}[0-9]{0,1000}[0-9]{0,1000}x", "ambiguous"),
    ("[0-9]{0,1000}[a-z]{0,10}[0-9]{0,1000}", "ambiguous"),
    ("[0-9]{0,1000}[0-9]{4}[0-9]{0,1000}", "ambiguous"),
    ("(?=[0-9]{0,1000}[0-9]{0,1000}x)y", "ambiguous"),
    ("(?:[0-9]{0,200}|[a-z]){0,1}[0-9]{0,200}", "ambiguous"),
]

UNSAFE_IGNORING_CASE = [
    ("(?:[k]{1,1000}[\u212a]){1,1000}x", "nested"),
    ("[s]{0,1000}[\u017f]{0,1000}x", "ambiguous"),
    ("[\u03c3]{0,1000}[\u03c2]{0,1000}x", "ambiguous"),
]


@pytest.mark.parametrize("pattern", SAFE)
def test_safe_patterns_pass_and_compile(pattern: str) -> None:
    check_pattern(pattern)
    re.compile(pattern)


@pytest.mark.parametrize(("pattern", "reason"), UNSAFE)
def test_unsafe_patterns_are_rejected(pattern: str, reason: str) -> None:
    with pytest.raises(UnsafePatternError, match=reason):
        check_pattern(pattern)


@pytest.mark.parametrize(("pattern", "reason"), UNSAFE_IGNORING_CASE)
def test_case_folding_follows_python_beyond_ascii(pattern: str, reason: str) -> None:
    check_pattern(pattern.replace("{0,1000}", "{0,2}").replace("{1,1000}", "{1,2}"))
    with pytest.raises(UnsafePatternError, match=reason):
        check_pattern(pattern, ignore_case=True)


def test_error_is_an_indicmask_error_and_reports_position_not_pattern() -> None:
    secretish = "98765(?i)"
    with pytest.raises(IndicMaskError) as info:
        check_pattern(secretish)
    message = str(info.value)
    assert "position 5" in message
    assert "98765" not in message


def test_ignore_case_flag_makes_letter_classes_overlap() -> None:
    pattern = "(?:[a-z]{1,3}[A-Z]){2}"
    check_pattern(pattern)
    with pytest.raises(UnsafePatternError, match="nested"):
        check_pattern(pattern, ignore_case=True)


def test_negated_separator_counts_as_disjoint_only_when_it_excludes_the_repeat() -> None:
    check_pattern("(?:[a-z]{1,3}[^a-z]){2}")
    with pytest.raises(UnsafePatternError, match="nested"):
        check_pattern("(?:[a-z]{1,3}[^0-9]){2}")
    with pytest.raises(UnsafePatternError, match="nested"):
        check_pattern("(?:[^a]{1,3}[^b]){2}")


def test_non_string_pattern_is_rejected() -> None:
    with pytest.raises(UnsafePatternError, match="string"):
        check_pattern(b"abc")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("pattern", "chars", "expected"),
    [
        ("(?<![0-9])[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])", "0123456789", 12),
        ("[A-Z]{3}[0-9]{4}", "0123456789", 4),
        ("(?:[0-9]{2}|[0-9]{4})x", "0123456789", 2),
        ("(?:ab|[0-9]{3})", "0123456789", 0),
        ("[0-9a]{3}", "0123456789", 0),
        ("[^a]{3}", "0123456789", 0),
        ("(?=[0-9]{5})a", "0123456789", 0),
        ("[a-z]{1,3}@[a-z]{2,5}", "@", 1),
        ("(?:[0-9][ -]?){4,6}", "0123456789", 4),
    ],
)
def test_required_count(pattern: str, chars: str, expected: int) -> None:
    assert required_count(pattern, chars) == expected


@pytest.mark.parametrize(
    ("pattern", "chars", "outside"),
    [
        ("(?<![A-Za-z0-9])[2-9][0-9]{3}[ -]?[0-9]{4}(?![A-Za-z0-9])", "0123456789 -", "aA_."),
        ("[a-z]{1,3}@(?:x|y)", "abcz@xy", "AX1 "),
        ("(?=[0-9])q", "q", "0"),
    ],
)
def test_alphabet_holds_exactly_the_consumable_characters(
    pattern: str, chars: str, outside: str
) -> None:
    alphabet = pattern_alphabet(pattern)
    assert alphabet is not None
    assert all(alphabet.contains(ord(c)) for c in chars)
    assert not any(alphabet.contains(ord(c)) for c in outside)


def test_alphabet_is_unknown_for_negated_classes() -> None:
    assert pattern_alphabet("[^a]{2}") is None


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [("[0-9]{4}", 0), ("[0-9](?![0-9])", 1), (r"a(?!\.[A-Z])(?![0-9])", 2), ("a(?=b{1,3})", 3)],
)
def test_lookahead_width(pattern: str, expected: int) -> None:
    assert lookahead_width(pattern) == expected
