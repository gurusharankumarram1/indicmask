"""Normalization: digit scripts, spaces, zero-width characters, profiles, offsets."""

from __future__ import annotations

import dataclasses

import pytest
from hypothesis import given
from hypothesis import strategies as st

from indicmask.errors import ConfigurationError
from indicmask.normalize import (
    HOMOGLYPHS,
    PROFILES,
    OffsetMap,
    normalize,
    normalize_detailed,
)

SCRIPT_ZEROS = {
    "devanagari": 0x0966, "bengali": 0x09E6, "gurmukhi": 0x0A66, "gujarati": 0x0AE6,
    "odia": 0x0B66, "tamil": 0x0BE6, "telugu": 0x0C66, "kannada": 0x0CE6,
    "malayalam": 0x0D66, "fullwidth": 0xFF10,
}  # fmt: skip
ZERO_WIDTH = [
    "\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad", "\u200e", "\u200f", "\u202c",
    "\u2066", "\u2061", "\u061c", "\u180e", "\ufe0f",
]  # fmt: skip
SPACES = [
    "\u00a0", "\u2009", "\u202f", "\u2007", "\u2002", "\u2003", "\u200a", "\u205f", "\u3000",
    "\u1680",
]  # fmt: skip


def _digits(zero: int) -> str:
    return "".join(chr(zero + i) for i in range(10))


# --- always-on steps ---------------------------------------------------------


@pytest.mark.parametrize(("script", "zero"), sorted(SCRIPT_ZEROS.items()))
def test_every_supported_digit_script_becomes_ascii(script: str, zero: int) -> None:
    text = f"no. {_digits(zero)}!"
    out, offsets = normalize(text, "strict")
    assert out == "no. 0123456789!", script
    assert [offsets.to_original(i) for i in range(len(out))] == list(range(len(text)))


@pytest.mark.parametrize("other", ["١٢٣", "۱۲۳", "²³", "๑๒๓", "①②"])
def test_other_digit_like_characters_are_left_alone(other: str) -> None:
    assert normalize(other, "paranoid")[0] == other


@pytest.mark.parametrize("space", SPACES)
def test_special_spaces_become_plain_spaces(space: str) -> None:
    assert normalize(f"98765{space}43210", "strict")[0] == "98765 43210"


def test_tabs_and_line_breaks_are_left_alone() -> None:
    assert normalize("a\tb\nc\u2028d", "strict")[0] == "a\tb\nc\u2028d"


@pytest.mark.parametrize("zw", ZERO_WIDTH)
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("98{z}76", "9876"),
        ("2345 {z}6789", "2345 6789"),
        ("2345{z} 6789", "2345 6789"),
        ("12{z}-34", "12-34"),
        ("12{z}.34", "12.34"),
        ("12/{z}34", "12/34"),
        ("12_{z}34", "12_34"),
        ("9{z}{z}{z}8", "98"),
    ],
)
def test_zero_width_removed_next_to_digits(zw: str, text: str, expected: str) -> None:
    assert normalize(text.format(z=zw), "strict")[0] == expected


@pytest.mark.parametrize("zw", ZERO_WIDTH)
@pytest.mark.parametrize(
    "text", ["ab{z}cd", "a{z}9", "9{z}a", "{z}98", "98{z}", "1 {z} 2", "-{z}."]
)
def test_zero_width_kept_elsewhere(zw: str, text: str) -> None:
    assert normalize(text.format(z=zw), "paranoid")[0] == text.format(z=zw)


def test_zero_width_joiner_inside_indic_word_is_kept() -> None:
    word = "क्\u200dष"
    assert normalize(f"{word} 9876", "paranoid")[0] == f"{word} 9876"


def test_zero_width_between_indic_digits_is_removed() -> None:
    assert normalize("९८\u200b७६", "strict")[0] == "9876"


# --- profiles ----------------------------------------------------------------

BALANCED_COLLAPSE = [
    ("2345.6789.0124", "234567890124"),
    ("98765/43210", "9876543210"),
    ("4111_1111_1111_1111", "4111111111111111"),
    ("9 8 7 6 5 4 3 2 1 0", "9876543210"),
    ("1 1 0 0 0 1", "110001"),
    ("+91.98765.43210", "+919876543210"),
    ("203.192.168.1000", "2031921681000"),
    ("1.203.192.168.100", "1203192168100"),
    ("1.2.3.4.5.6.7.8.9", "123456789"),
    ("1 2 3 4 5 6 7 8 9", "123456789"),
    ("1.2.3.4.5.6.7.8.9.0.1.2.3.4.5.6.7.8.9", "1234567890123456789"),
    ("Mob: 98765.43210.", "Mob: 9876543210."),
]
BALANCED_KEEP = [
    "12.05.1990",
    "203.192.168.100",
    "20240512_103045",
    "2345.6789/0124",
    "2345..6789..0124",
    "98 76 54 32 10",
    "1 2 3 4 5 6 7",
    "1 2 3 4 5 6 7 8",
    "1 2 3 4 5",
    "1.2.3.4.5.6.7.8",
    "98-76-54-32-10",
    "123456.78901",
    "2345.6789.0124x",
    "x2345.6789.0124",
    "0.1.2.3.4.5.6.7.8.9.0.1.2.3.4.5.6.7.8.9",
    "1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0",
]
PARANOID_ONLY = [
    ("9-8-7-6-5-4-3-2-1-|", "9876543211"),
    ("9 8 7 6 5 4 3 2 | 0", "9876543210"),
    ("memo | 98O65432l0 | Bank", "memo | 9806543210 | Bank"),
    ("98-76-54-32-10", "9876543210"),
    ("98765--43210", "9876543210"),
    ("9*8*7*6*5*4*3*2*1*0", "9876543210"),
    ("98765 432lO", "98765 43210"),
    ("2345 67B9 O124", "2345 6789 0124"),
    ("98 76 54 32 10", "9876543210"),
    ("+91 98765 43210", "+919876543210"),
    ("1234567OlB", "1234567018"),
    ("98765 4321|", "98765 43211"),
    ("Bill: 98765 432lO", "Bill: 98765 43210"),
    ("12, 34, 56", "123456"),
]
PARANOID_KEEP = [
    "memo | 234123412346",
    "234123412346 | Bank account",
    "234123412346\t|\tAccount",
    "| 234123412346 |",
    "234123412346 |\nBank",
    "98765 43210",
    "2345 6789 0124",
    "4111-1111-1111-1111",
    "98765 43210, 98765 43211",
    "SOS BOSS Bill",
    "123456OlB",
    "12.05.1990",
    "203.192.168.100",
    "1, 2, 3",
    "0-1-2-3-4-5-6-7-8-9-0-1-2-3-4-5-6-7-8-9",
    "0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9",
    "98765\n43210",
]


@pytest.mark.parametrize(("text", "expected"), BALANCED_COLLAPSE)
def test_balanced_collapses_separators_in_numeric_ids(text: str, expected: str) -> None:
    assert normalize(text, "strict")[0] == text
    assert normalize(text)[0] == expected
    assert normalize(text, "paranoid")[0] == expected


@pytest.mark.parametrize("text", BALANCED_KEEP)
def test_balanced_leaves_other_digit_runs_alone(text: str) -> None:
    assert normalize(text, "balanced")[0] == text


@pytest.mark.parametrize(("text", "expected"), PARANOID_ONLY)
def test_paranoid_handles_homoglyphs_and_odd_separators(text: str, expected: str) -> None:
    assert normalize(text, "balanced")[0] == text
    assert normalize(text, "paranoid")[0] == expected


@pytest.mark.parametrize("text", PARANOID_KEEP)
def test_paranoid_leaves_normal_formatting_alone(text: str) -> None:
    assert normalize(text, "paranoid")[0] == text


def test_default_profile_is_balanced() -> None:
    assert normalize("9 8 7 6 5 4 3 2 1 0")[0] == "9876543210"


def test_unknown_profile_is_rejected_without_echoing_input() -> None:
    with pytest.raises(ConfigurationError, match="profile") as info:
        normalize("9876543210", "loose")  # type: ignore[arg-type]
    assert "9876543210" not in str(info.value)


def test_non_string_input_is_rejected() -> None:
    with pytest.raises(TypeError):
        normalize(b"123")  # type: ignore[arg-type]


def test_profiles_constant() -> None:
    assert PROFILES == ("strict", "balanced", "paranoid")


# --- offsets and effects -----------------------------------------------------


def test_exact_offsets_with_emoji_mixed_scripts_and_zero_width() -> None:
    text = "😀👍🏽 मेरा नंबर ९८७६५\u200b४३२१० है, आधार ४९८७ १२३४ ५६७९ 🙏"
    out, offsets = normalize(text)
    for original, digits in (
        ("९८७६५\u200b४३२१०", "9876543210"),
        ("४९८७ १२३४ ५६७९", "4987 1234 5679"),
    ):
        start = out.index(digits)
        o_start, o_end = offsets.span_to_original(start, start + len(digits))
        assert text[o_start:o_end] == original


def test_offsets_after_separator_collapse() -> None:
    text = "a 9 8 7 6 5 4 3 2 1 0 b ९.८.७.६.५.४.३.२.१"
    out, offsets = normalize(text)
    assert out == "a 9876543210 b 987654321"
    assert text[slice(*offsets.span_to_original(2, 12))] == "9 8 7 6 5 4 3 2 1 0"
    assert text[slice(*offsets.span_to_original(15, 24))] == "९.८.७.६.५.४.३.२.१"
    assert offsets.to_original(13) == 22


def test_offset_map_identity_and_bounds() -> None:
    identity = OffsetMap.identity()
    assert identity.to_original(7) == 7
    assert identity.span_to_original(2, 5) == (2, 5)
    assert identity.span_to_original(3, 3) == (3, 3)
    removed = OffsetMap.from_removed([(0, 2), (4, 5)])
    assert [removed.to_original(i) for i in range(4)] == [2, 3, 5, 6]
    assert removed.span_to_original(0, 2) == (2, 4)
    assert removed.span_to_original(1, 3) == (3, 6)


def test_effects_name_each_normalization_step() -> None:
    def effects(text: str, profile: str = "balanced") -> tuple[str, ...]:
        result = normalize_detailed(text, profile)  # type: ignore[arg-type]
        return result.effects(0, len(text))

    assert effects("9876543210") == ()
    assert effects("९८७६५४३२१०") == ("digits",)
    assert effects("98765\u00a043210") == ("spaces",)
    assert effects("98765\u200b43210") == ("zero_width",)
    assert effects("9 8 7 6 5 4 3 2 1 0") == ("separators",)
    assert effects("98765 432lO", "paranoid") == ("homoglyphs",)
    assert effects("९ 8 7 6 5 4 3 2 1 \u200b0") == ("digits", "separators", "zero_width")


def test_effects_are_limited_to_the_requested_span() -> None:
    text = "९८७६ and 1234"
    result = normalize_detailed(text, "balanced")
    assert result.effects(0, 4) == ("digits",)
    assert result.effects(4, len(text)) == ()
    assert result.effects(3, 5) == ("digits",)


_ALPHABET = st.sampled_from(
    [
        *list("0123456789 .-/_,*abOolISB|\n"),
        "९",
        "४",
        "০",
        "１",
        "\u200b",
        "\u200d",
        "\xa0",
        "😀",
        "क",
        "्",
        "ष",
    ]
)


@given(st.lists(_ALPHABET, max_size=60).map("".join), st.sampled_from(PROFILES))
def test_offset_map_points_at_the_source_character(text: str, profile: str) -> None:
    result = normalize_detailed(text, profile)  # type: ignore[arg-type]
    out, offsets = result.text, result.offsets
    assert len(out) <= len(text)
    mapped = [offsets.to_original(i) for i in range(len(out))]
    assert mapped == sorted(set(mapped))
    for i, source in enumerate(mapped):
        original = text[source]
        direct = normalize(original, "strict")[0] or original
        assert out[i] in {original, direct, HOMOGLYPHS.get(original)}
    dropped = set(range(len(text))) - set(mapped)
    allowed = set(" .-/_,*\u200b\u200d")
    assert all(text[i] in allowed or text[i] == "\u00a0" for i in dropped)


@given(st.lists(_ALPHABET, max_size=60).map("".join))
def test_strict_never_changes_length(text: str) -> None:
    out, _ = normalize(text.replace("\u200b", "").replace("\u200d", ""), "strict")
    assert len(out) == len(text.replace("\u200b", "").replace("\u200d", ""))


# --- boundary cases ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("x 12345O y", "x 123450 y"),
        ("| 2 3 4 5 6 7 8 9 0", "1234567890"),
        ("9 8 7 6 5 4 3 2 1 |", "9876543211"),
        ("9 8 7 6 5 4 3 2 1 0 | memo", "9876543210 | memo"),
        ("1" * 79 + "O", "1" * 79 + "0"),
        ("1" * 80 + "O", "1" * 80 + "O"),
        ("a 98765 432lO", "a 98765 43210"),
        ("98765 4321O Sx", "98765 43210 Sx"),
        ("SOSOSOS\n98765 432lO", "SOSOSOS\n98765 43210"),
        ("98765 432lO\n98765 432lO", "98765 43210\n98765 43210"),
        ("98765X43210", "98765X43210"),
        ("9X8", "9X8"),
    ],
)
def test_paranoid_run_edges(text: str, expected: str) -> None:
    assert normalize(text, "paranoid")[0] == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("123456.123456", "123456.123456"),
        ("12.05.1990 and 98765.43210", "12.05.1990 and 9876543210"),
        ("XAX 9X8", "XAX 9X8"),
    ],
)
def test_balanced_run_edges(text: str, expected: str) -> None:
    assert normalize(text)[0] == expected


def test_removed_zero_width_next_to_a_removed_separator() -> None:
    text = "9 \u200b8 7 6 5 4 3 2 1 0"
    out, offsets = normalize(text)
    assert out == "9876543210"
    assert [offsets.to_original(i) for i in range(len(out))] == [0, 3, 5, 7, 9, 11, 13, 15, 17, 19]


def test_effects_only_for_real_changes_and_edits_accumulate() -> None:
    assert normalize_detailed("9876543210 x", "paranoid").effects(0, 12) == ()
    text = "९८७६५ 432lO"
    assert normalize_detailed(text, "paranoid").effects(0, len(text)) == ("digits", "homoglyphs")
    assert normalize_detailed("abcd९८").effects(0, 4) == ()


def test_empty_span_with_removals_before_it() -> None:
    removed = OffsetMap.from_removed([(0, 2)])
    assert removed.span_to_original(0, 0) == (2, 2)


def test_maps_are_frozen_and_identity_forms_agree() -> None:
    assert OffsetMap() == OffsetMap.identity() == OffsetMap.from_removed([])
    with pytest.raises(dataclasses.FrozenInstanceError):
        OffsetMap().x = 1  # type: ignore[attr-defined]
    with pytest.raises(dataclasses.FrozenInstanceError):
        normalize_detailed("1").text = "2"  # type: ignore[misc]


def test_error_messages_and_defaults() -> None:
    with pytest.raises(TypeError, match=r"^text must be a str$"):
        normalize_detailed(None)  # type: ignore[arg-type]
    with pytest.raises(
        ConfigurationError, match=r"^unknown profile; use one of strict, balanced, paranoid$"
    ):
        normalize_detailed("1", "x")  # type: ignore[arg-type]
    assert normalize_detailed("9 8 7 6 5 4 3 2 1 0").text == "9876543210"
