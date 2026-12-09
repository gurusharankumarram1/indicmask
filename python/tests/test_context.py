"""Context index: word boundaries, Indic whole tokens and the scoring window."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from indicmask.context import ContextIndex, default_index, trie_pattern
from indicmask.spec import Lexicon, load_spec

EN = Lexicon("en", {"PAN": ("pan", "pan card"), "PHONE": ("mobile", "ph"), "PINCODE": ("pin",)})
HI = Lexicon("hi", {"PHONE": ("फोन", "मोबाइल नंबर"), "PINCODE": ("पिन",)})
INDEX = ContextIndex((EN, HI))
WINDOW = {"before": 60, "after": 25}


def _near(text: str, key: str, start: int, end: int) -> str | None:
    return INDEX.scan(text).word_near(key, start, end, **WINDOW)


def _at(text: str, target: str) -> tuple[int, int]:
    start = text.index(target)
    return start, start + len(target)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("PAN ABCPE1234F", "pan"),
        ("pan: ABCPE1234F", "pan"),
        ("my pan-ABCPE1234F", "pan"),
        ("Pan Card ABCPE1234F", "pan card"),
        ("company ABCPE1234F", None),
        ("Japan ABCPE1234F", None),
        ("pans ABCPE1234F", None),
        ("pan_no=ABCPE1234F", "pan"),
        ("x_pan_x ABCPE1234F", "pan"),
        ("pannumber ABCPE1234F", None),
    ],
)
def test_latin_words_match_on_word_boundaries(text: str, expected: str | None) -> None:
    assert _near(text, "PAN", *_at(text, "ABCPE1234F")) == expected


def test_word_glued_to_digits_still_counts() -> None:
    text = "mobile9876543210"
    assert _near(text, "PHONE", *_at(text, "9876543210")) == "mobile"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("मेरा फोन 9876543210", "फोन"),
        ("फोन।9876543210", "फोन"),
        ("मोबाइल नंबर 9876543210", "मोबाइल नंबर"),
        ("फोनों 9876543210", None),
        ("टेलीफोन 9876543210", None),
    ],
)
def test_indic_words_match_whole_tokens(text: str, expected: str | None) -> None:
    assert _near(text, "PHONE", *_at(text, "9876543210")) == expected


def test_window_before_is_inclusive_at_60_characters() -> None:
    for gap, expected in ((60, "pin"), (61, None)):
        text = "pin" + " " * gap + "110001"
        assert _near(text, "PINCODE", *_at(text, "110001")) == expected


def test_window_after_is_inclusive_at_25_characters() -> None:
    for gap, expected in ((25, "pin"), (26, None)):
        text = "110001" + " " * gap + "pin"
        assert _near(text, "PINCODE", *_at(text, "110001")) == expected


def test_word_must_belong_to_the_requested_key() -> None:
    text = "pin 9876543210"
    span = _at(text, "9876543210")
    assert _near(text, "PHONE", *span) is None
    assert _near(text, "PINCODE", *span) == "pin"
    assert _near(text, "UNKNOWN", *span) is None


def test_word_inside_the_span_is_not_context() -> None:
    text = "x pin y"
    assert _near(text, "PINCODE", 0, len(text)) is None


def test_nearest_word_is_reported() -> None:
    text = "ph 1 mobile 9876543210"
    assert _near(text, "PHONE", *_at(text, "9876543210")) == "mobile"
    text = "9876543210 ph mobile"
    assert _near(text, "PHONE", *_at(text, "9876543210")) == "ph"


def test_empty_index_finds_nothing() -> None:
    hits = ContextIndex(()).scan("pan ABCPE1234F")
    assert hits.word_near("PAN", 4, 14, **WINDOW) is None


def test_scan_is_case_insensitive_and_reports_lexicon_spelling() -> None:
    text = "PAN CARD ABCPE1234F"
    assert _near(text, "PAN", *_at(text, "ABCPE1234F")) == "pan card"


@given(
    st.lists(st.text(alphabet="abcp ", min_size=1, max_size=5), min_size=1, max_size=12),
    st.text(alphabet="abcpABCP .-", max_size=60),
)
def test_trie_pattern_matches_like_a_plain_alternation(words: list[str], text: str) -> None:
    words = [w for w in words if w.strip() == w and w]
    if not words:
        return
    plain = re.compile(
        "|".join(re.escape(w) for w in sorted(set(words), key=lambda w: (-len(w), w)))
    )
    trie = re.compile(trie_pattern(words))
    lowered = text.lower()
    assert [m.span() for m in trie.finditer(lowered)] == [m.span() for m in plain.finditer(lowered)]


def test_trie_pattern_escapes_regex_characters() -> None:
    assert re.fullmatch(trie_pattern(["a/c", "d.o.b"]), "d.o.b")
    assert not re.fullmatch(trie_pattern(["d.o.b"]), "dxoxb")


# --- cue words and number words share the same scan ---------------------------

CUES = Lexicon(
    "en",
    {"PHONE": ("mobile",)},
    honorifics=("Mr",),
    self_intro=("my name is",),
    form_fields=("name:",),
    stopwords=("and",),
)


def test_hits_carry_cue_context_and_number_kinds() -> None:
    numbers = load_spec().numbers
    index = ContextIndex((CUES,), numbers)
    hits = index.scan("Mr Roy, my name is X, name:Y mobile nine and double")
    kinds = {(h.word, kind) for h in hits.items() for kind in h.keys}
    assert ("mr", "#cue:honorifics") in kinds
    assert ("my name is", "#cue:self_intro") in kinds
    assert ("name:", "#cue:form_fields") in kinds
    assert ("mobile", "PHONE") in kinds
    assert ("nine", "#digit:9") in kinds
    assert ("and", "#fill") in kinds
    assert ("double", "#mul:2") in kinds


def test_a_word_ending_in_punctuation_needs_no_boundary_after_it() -> None:
    index = ContextIndex((CUES,))
    assert [h.word for h in index.scan("name:arjun").items()] == ["name:"]
    assert [h.word for h in index.scan("username:arjun").items()] == []
    assert [h.word for h in index.scan("mobileX").items()] == []


def test_the_scan_keeps_the_lowercased_text() -> None:
    hits = ContextIndex((CUES,)).scan("Mobile ABC")
    assert hits.lowered == "mobile abc"


def test_hits_are_sorted_and_word_near_ignores_internal_kinds() -> None:
    index = ContextIndex((CUES,), load_spec().numbers)
    hits = index.scan("nine mobile 98765")
    assert [h.start for h in hits.items()] == sorted(h.start for h in hits.items())
    assert hits.word_near("PHONE", 12, 17, 60, 25) == "mobile"
    assert hits.word_near("PHONE", 0, 4, 60, 25) == "mobile"  # "nine" is not a context word
    assert all(not key.startswith("#") for lex in load_spec().lexicons for key in lex.context)


def test_the_default_index_covers_every_approved_language() -> None:
    index = default_index()
    words = {h.word for h in index.scan("आधार aadhar card mera number nau नौ").items()}
    assert {"आधार", "aadhar card", "mera number", "nau", "नौ"} <= words
