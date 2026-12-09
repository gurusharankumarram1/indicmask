"""Transcript mode: identifiers written as number words, in English, Hinglish and Hindi."""

from __future__ import annotations

import re
from functools import partial

import pytest
from helpers import best_seconds, grows_linearly, scan_all
from hypothesis import given, settings
from hypothesis import strategies as st

from indicmask import Analyzer, ConfigurationError
from indicmask.context import default_index
from indicmask.spec import load_spec
from indicmask.transcript import Mode, TranscriptReader, spoken_digits

ANALYZER = Analyzer()
EN = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
HINGLISH = ["shunya", "ek", "do", "teen", "char", "paanch", "chhe", "saat", "aath", "nau"]
HINDI = ["शून्य", "एक", "दो", "तीन", "चार", "पांच", "छह", "सात", "आठ", "नौ"]
MOBILE = "9876543210"


def spell(digits: str, words: list[str]) -> str:
    return " ".join(words[int(d)] for d in digits)


def found(text: str, analyzer: Analyzer = ANALYZER) -> list[tuple[str, str]]:
    return [(f.entity, f.value_in(text)) for f in analyzer.analyze(text)]


def reader() -> TranscriptReader:
    spec = load_spec()
    return TranscriptReader(spec.transcript, spec.numbers)


def runs(text: str, mode: Mode = "on") -> list[list[str]]:
    hits = default_index().scan(text).items()
    return [[text[t.start : t.end] for t in run] for run in reader().runs(text, hits, mode)]


# --- the three languages ------------------------------------------------------


def test_the_spoken_mobile_vector() -> None:
    text = "nau aath saat chhe paanch chaar teen do ek shunya"
    assert found(text) == [("PHONE", text)]
    assert spoken_digits(text) == MOBILE


@pytest.mark.parametrize("words", [EN, HINGLISH, HINDI], ids=["en", "hinglish", "hi"])
def test_spoken_mobile_in_each_language(words: list[str]) -> None:
    spoken = spell(MOBILE, words)
    text = f"customer ne bola {spoken} pe call karo"
    assert found(text) == [("PHONE", spoken)]


def test_hindi_sentence_with_context() -> None:
    spoken = spell(MOBILE, HINDI)
    text = f"मेरा नंबर {spoken} है।"
    (finding,) = ANALYZER.analyze(text)
    assert finding.value_in(text) == spoken
    assert finding.score == 1.0
    assert "context:नंबर" in finding.reasons


@pytest.mark.parametrize(
    ("spoken", "entity"),
    [
        (spell("234567890124", EN), "AADHAAR"),
        (spell("4111111111111111", HINGLISH), "CARD"),
        ("pincode " + spell("560001", EN), "PINCODE"),
    ],
)
def test_other_entities(spoken: str, entity: str) -> None:
    text = f"note: {spoken}."
    expected = spoken.removeprefix("pincode ")
    assert found(text) == [(entity, expected)]


def test_pincode_needs_context() -> None:
    assert found("five six zero zero zero one") == []


# --- run building ---------------------------------------------------------------


@pytest.mark.parametrize(
    "spoken",
    [
        "nine eight double seven six five four three two one",
        "double nine triple four five six seven one two",
        "dabal nau tripal char paanch chhe saat ek do",
        "डबल नौ ट्रिपल चार पांच छह सात एक दो",
    ],
)
def test_double_and_triple(spoken: str) -> None:
    assert found(spoken) == [("PHONE", spoken)]


def test_double_and_triple_expand_the_next_digit() -> None:
    assert spoken_digits("double nine triple four five six seven one two") == "9944456712"
    assert spoken_digits("double 9 eight") == "998"


def test_a_multiplier_must_be_followed_by_a_single_digit() -> None:
    assert spoken_digits("double 98 seven") is None


def test_digit_groups_and_words_mix() -> None:
    text = "mera number 98765 four three two one zero hai"
    assert found(text) == [("PHONE", "98765 four three two one zero")]


SPOKEN_OTHER = "nau ek do teen chaar paanch chhe saat aath nau"  # 9123456789


@pytest.mark.parametrize(
    "number",
    ["9876543210", "९८७६५४३२१०", "919876543210", "234567890124"],
)
@pytest.mark.parametrize("between", [" aur ", " ", ", ", " and "])
def test_a_complete_valid_number_ends_a_run(number: str, between: str) -> None:
    # Regression: the digits and the spoken number formed one 20-digit run.
    text = f"{number}{between}{SPOKEN_OTHER}"
    assert [value for _, value in found(text)] == [number, SPOKEN_OTHER]
    after = f"{SPOKEN_OTHER}{between}{number}"
    assert [value for _, value in found(after)] == [SPOKEN_OTHER, number]


def test_groups_that_form_a_number_only_together_still_join() -> None:
    on = Analyzer(transcript="on")
    assert found("nau aath 765 43210 hai", on) == [("PHONE", "nau aath 765 43210")]
    assert found("98765 43210") == [("PHONE", "98765 43210")]
    assert runs("98765 four three two one zero") == [
        ["98765", "four", "three", "two", "one", "zero"]
    ]


def test_invalid_or_context_only_groups_still_join_a_run() -> None:
    # 5876543210 is no mobile number, and a PIN code needs context, so both
    # stay part of the run as before.
    assert runs("5876543210 aur nau aath") == [["5876543210", "nau", "aath"]]
    assert runs("560001 nau aath") == [["560001", "nau", "aath"]]


def test_complete_numbers_are_not_part_of_any_run() -> None:
    assert runs(f"9876543210 {SPOKEN_OTHER}") == [SPOKEN_OTHER.split()]
    assert runs("nau 9876543210 aath") == [["nau"], ["aath"]]


@pytest.mark.parametrize(
    "spoken",
    [
        "nine eight seven six five, four three two one zero",
        "nine eight seven six five - four three two one zero",
        "nine eight seven six five and four three two one zero",
        "nau aath saat chhe paanch aur chaar teen do ek shunya",
        "नौ आठ सात छह पांच फिर चार तीन दो एक शून्य",
    ],
)
def test_one_filler_between_tokens_is_allowed(spoken: str) -> None:
    assert found(spoken) == [("PHONE", spoken)]


@pytest.mark.parametrize(
    "text",
    [
        "nine eight seven six five, and four three two one zero",
        "nine eight seven six five aur aur four three two one zero",
        "nine eight seven six five\nfour three two one zero",
        "nine eight seven six five okay four three two one zero",
    ],
)
def test_two_fillers_a_new_line_or_another_word_end_a_run(text: str) -> None:
    assert found(text) == []


def test_runs_ignore_fillers_at_their_edges() -> None:
    assert runs("aur nine eight aur") == [["nine", "eight"]]


@pytest.mark.parametrize(
    "text",
    [
        "five eight seven six five four three two one zero",  # mobile cannot start with 5
        "nine nine nine nine nine nine nine nine nine nine",  # too few distinct digits
        spell("234567890123", EN),  # bad Verhoeff check digit
        spell("4111111111111112", EN),  # bad Luhn check digit
        spell("98765432", EN),  # no entity has 8 digits
    ],
)
def test_invalid_numbers_are_not_reported(text: str) -> None:
    assert found(text) == []


def test_a_run_needs_a_number_word() -> None:
    (finding,) = ANALYZER.analyze("98765 43210")
    assert finding.recognizer_id == "phone.default"


def test_reasons() -> None:
    (finding,) = ANALYZER.analyze("nau aath saat chhe paanch chaar teen do ek shunya")
    assert finding.recognizer_id == "transcript.phone"
    assert finding.reasons == (
        "recognizer:transcript.phone",
        "transcript:spoken_number",
        "validator:mobile",
    )
    assert finding.score == 0.7


def test_exact_offsets_with_indic_digits_and_emoji() -> None:
    text = "📞 मेरा नंबर ९८७६५ four three two one zero"
    (finding,) = ANALYZER.analyze(text)
    assert finding.value_in(text) == "९८७६५ four three two one zero"


# --- ambiguous words ------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "do baar call karo",
        "mujhe do din chahiye, ek ghanta baad",
        "sat down for one minute",
        "tin box no entry",
        "दो दिन में एक बार",
    ],
)
def test_ambiguous_words_alone_are_not_numbers(text: str) -> None:
    assert runs(text) == []
    assert found(text, Analyzer(transcript="on")) == []


def test_ambiguous_words_count_inside_runs_of_four() -> None:
    assert runs("do do do do") == [["do", "do", "do", "do"]]
    assert runs("ek do paanch") == [["paanch"]]
    assert runs("do saat chhe") == [["saat", "chhe"]]
    assert runs("teen char") == []  # "teen" and "char" are ordinary words too


def test_leading_ambiguous_word_is_dropped_when_the_number_needs_it() -> None:
    spoken = "nau aath saat chhe paanch chaar teen do ek shunya"
    assert found(f"number do {spoken}") == [("PHONE", spoken)]


PLAIN = ["kal", "baje", "ghar", "aaj", "mila", "the", "call", "रात", "बात"]
NUMBER = ["nine", "aath", "सात", "4", "123"]
AMBIGUOUS = ["do", "ek", "no", "tin", "sat", "one", "oh", "एक", "दो"]


@st.composite
def short_runs_text(draw: st.DrawFn) -> str:
    """Text where every run of number tokens is shorter than four tokens."""
    parts: list[str] = []
    for _ in range(draw(st.integers(1, 12))):
        size = draw(st.integers(1, 3))
        parts += draw(st.lists(st.sampled_from(NUMBER + AMBIGUOUS), min_size=size, max_size=size))
        parts.append(draw(st.sampled_from(PLAIN)))
    return " ".join(parts)


@settings(max_examples=300, deadline=None)
@given(short_runs_text())
def test_ambiguous_words_never_count_outside_qualifying_runs(text: str) -> None:
    for run in runs(text):
        assert not set(run) & set(AMBIGUOUS), (text, run)


# --- limits and modes -----------------------------------------------------------


def test_runs_longer_than_forty_tokens_are_ignored() -> None:
    assert len(runs(" ".join(["nine"] * 40))[0]) == 40
    assert runs(" ".join(["nine"] * 41)) == []


def test_modes() -> None:
    short = "98765 four 3210"
    long = spell(MOBILE, EN)
    assert found(short) == []
    assert found(short, Analyzer(transcript="on")) == [("PHONE", short)]
    assert found(long, Analyzer(transcript="off")) == []
    assert found(long, Analyzer(transcript="auto")) == [("PHONE", long)]
    assert Analyzer().transcript == "auto"


@pytest.mark.parametrize("bad", ["yes", "", None, True, 1])
def test_unknown_mode_is_rejected(bad: object) -> None:
    with pytest.raises(ConfigurationError, match="transcript"):
        Analyzer(transcript=bad)  # type: ignore[arg-type]


def test_entities_option_applies() -> None:
    text = spell(MOBILE, EN)
    assert found(text, Analyzer(exclude=["PHONE"])) == []


def test_stream_matches_analyze_at_every_split() -> None:
    text = (
        "mera number nau aath saat chhe paanch chaar teen do ek shunya hai, "
        "pin five six zero zero zero one"
    )
    expected = ANALYZER.analyze(text)
    assert [f.entity for f in expected] == ["PHONE", "PINCODE"]
    for cut in range(len(text) + 1):
        assert list(ANALYZER.analyze_stream([text[:cut], text[cut:]])) == expected


def test_spoken_digits_without_a_run() -> None:
    assert spoken_digits("no numbers here") is None


ADVERSARIAL = {
    "words": "nau ",
    "fillers": "nau aur ",
    "groups": "nine 1 ",
    "multipliers": "double ",
    "ambiguous": "do ",
    "marks": "nine eight seven six five, ",
    "digits": "9",
    "mixed": "nine 98765 ",
}


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_transcript_patterns_are_fast_on_adversarial_input(name: str) -> None:
    rules = load_spec().transcript
    text = ADVERSARIAL[name] * (100_000 // len(ADVERSARIAL[name]))
    for pattern in (rules.digit_group, *(t.digits for t in rules.targets)):
        regex = re.compile(pattern)
        elapsed = best_seconds(partial(scan_all, regex, text))
        assert elapsed < 0.050, f"{pattern} on {name}: {elapsed * 1000:.1f} ms"


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_transcript_reading_grows_linearly(name: str) -> None:
    analyzer = Analyzer(transcript="on")
    unit = ADVERSARIAL[name]
    assert grows_linearly(analyzer.analyze, unit, 4_000 // len(unit), 16_000 // len(unit))
