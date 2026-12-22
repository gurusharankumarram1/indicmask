"""Analyzer: detection of every entity, scoring, options, overlaps and offsets."""

from __future__ import annotations

import itertools
import threading

import pytest
from helpers import grows_linearly

from indicmask import Analyzer, Finding
from indicmask.errors import ConfigurationError, InputTooLargeError

ANALYZER = Analyzer()


def found(text: str, analyzer: Analyzer = ANALYZER) -> list[tuple[str, str]]:
    return [(f.entity, f.value_in(text)) for f in analyzer.analyze(text)]


DETECT = [
    ("Aadhaar 2345 6789 0124 hai", "AADHAAR", "2345 6789 0124"),
    ("id 4987-1234-5679.", "AADHAAR", "4987-1234-5679"),
    ("number 372819456039", "AADHAAR", "372819456039"),
    ("aadhaar vid 9123 4567 8901 2346", "AADHAAR_VID", "9123 4567 8901 2346"),
    ("PAN ABCPE1234F", "PAN", "ABCPE1234F"),
    ("firm AAACR5055K ka", "PAN", "AAACR5055K"),
    ("GSTIN: 27AAPFU0939F1ZV", "GSTIN", "27AAPFU0939F1ZV"),
    ("call 98765 43210", "PHONE", "98765 43210"),
    ("Mob +91-9123456789", "PHONE", "+91-9123456789"),
    ("+91 987 654 3210 pe", "PHONE", "+91 987 654 3210"),
    ("09876543210", "PHONE", "09876543210"),
    ("919876543210", "PHONE", "919876543210"),
    ("mail ram.k+1@mail.example.co.in now", "EMAIL", "ram.k+1@mail.example.co.in"),
    ("pay ramesh.k@okaxis.", "UPI", "ramesh.k@okaxis"),
    ("UPI 9876543210@ybl", "UPI", "9876543210@ybl"),
    ("card 4111 1111 1111 1111", "CARD", "4111 1111 1111 1111"),
    ("amex 3782 822463 10005", "CARD", "3782 822463 10005"),
    ("4532015112830366", "CARD", "4532015112830366"),
    ("IFSC SBIN0001234", "IFSC", "SBIN0001234"),
    ("account no 1234567890123", "BANK_ACCOUNT", "1234567890123"),
    ('{"account_number": "123456789012"}', "BANK_ACCOUNT", "123456789012"),
    ("gaadi MH 12 AB 1234", "VEHICLE", "MH 12 AB 1234"),
    ("DL3CAB1234", "VEHICLE", "DL3CAB1234"),
    ("22 BH 1234 AB", "VEHICLE", "22 BH 1234 AB"),
    ("MH14 20110062821", "DRIVING_LICENCE", "MH14 20110062821"),
    ("voter id ABC1234567", "VOTER_ID", "ABC1234567"),
    ("passport no J8369854", "PASSPORT", "J8369854"),
    ("91-2345-6789-0123", "ABHA", "91-2345-6789-0123"),
    ("abha number 91234567890123", "ABHA", "91234567890123"),
    ("pincode 560001", "PINCODE", "560001"),
    ("PIN 110 001", "PINCODE", "110 001"),
    ("DOB 12/05/1990", "DOB", "12/05/1990"),
    ("date of birth: 12th May, 1990", "DOB", "12th May, 1990"),
    ("born on 1990-05-12", "DOB", "1990-05-12"),
]


@pytest.mark.parametrize(("text", "entity", "value"), DETECT)
def test_detects_each_entity(text: str, entity: str, value: str) -> None:
    assert (entity, value) in found(text)


NOT_DETECTED = [
    "2345 6789 0123",
    "1234 5678 9012",
    "2222 2222 2222",
    "ABCXE1234F",
    "27AAPFU0939F1ZX",
    "40AAPFU0939F1ZV",
    "5876543210",
    "9999999999",
    "4111 1111 1111 1112",
    "order 560001 shipped",
    "J8369854",
    "ABC1234567",
    "12/05/1990",
    "91234567890123",
    "1234567890123",
    "XX 12 AB 1234",
    "Company Japan Traders, order id 123456, amount 4500, invoice 8812345678901, "
    "date 2026-11-24 10:32:11",
    "build 20240512_103045 v1.2.3 at 203.192.168.100",
    "price Rs. 1,23,456.78 and 99.5%",
]


@pytest.mark.parametrize("text", NOT_DETECTED)
def test_near_misses_are_not_detected(text: str) -> None:
    assert found(text) == []


def test_indic_digits_are_found_with_exact_original_offsets() -> None:
    text = "फोन नंबर ९८७६५४३२१० और आधार ४९८७ १२३४ ५६७९"
    assert found(text) == [("PHONE", "९८७६५४३२१०"), ("AADHAAR", "४९८७ १२३४ ५६७९")]


def test_scores_context_boost_and_rounding() -> None:
    plain = ANALYZER.analyze("2345 6789 0124")[0]
    boosted = ANALYZER.analyze("aadhaar 2345 6789 0124")[0]
    assert plain.score == 0.75
    assert boosted.score == 1.0
    phone = ANALYZER.analyze("mobile 98765 43210")[0]
    assert phone.score == 1.0
    pin = ANALYZER.analyze("pin 560001")[0]
    assert pin.score == 0.65


def test_reasons_explain_the_finding() -> None:
    (finding,) = ANALYZER.analyze("aadhaar ४९८७ १२३४ ५६७९")
    assert finding.reasons == (
        "recognizer:aadhaar.default",
        "validator:aadhaar_verhoeff",
        "context:aadhaar",
        "normalized:digits",
    )
    (pan,) = ANALYZER.analyze("ABCPE1234F")
    assert pan.reasons == ("recognizer:pan.default", "validator:pan_holder_type")
    (ifsc,) = ANALYZER.analyze("SBIN0001234")
    assert ifsc.reasons == ("recognizer:ifsc.default",)
    assert ifsc.recognizer_id == "ifsc.default"


def test_threshold() -> None:
    text = "a@b.co 98765 43210"
    assert [f.entity for f in Analyzer(threshold=0.9).analyze(text)] == ["EMAIL"]
    assert [f.entity for f in Analyzer(threshold=0.0).analyze(text)] == ["EMAIL", "PHONE"]
    assert Analyzer(threshold=0.7).analyze("98765 43210")
    assert not Analyzer(threshold=0.71).analyze("98765 43210")


@pytest.mark.parametrize("bad", [-0.01, 1.01, float("nan"), "0.5", True])
def test_threshold_must_be_a_number_between_0_and_1(bad: object) -> None:
    with pytest.raises(ConfigurationError, match="threshold"):
        Analyzer(threshold=bad)  # type: ignore[arg-type]


def test_context_entities_need_context_even_with_low_threshold() -> None:
    assert found("560001", Analyzer(threshold=0.0)) == []
    assert found("pin 560001", Analyzer(threshold=0.0)) == [("PINCODE", "560001")]


def test_require_context_option() -> None:
    strict = Analyzer(require_context={"AADHAAR", "PHONE"})
    assert found("2345 6789 0124 or 98765 43210", strict) == []
    assert found("aadhaar 2345 6789 0124", strict) == [("AADHAAR", "2345 6789 0124")]


def test_entities_and_exclude_options() -> None:
    text = "PAN ABCPE1234F mobile 9876543210 mail a@b.co"
    assert found(text, Analyzer(entities=["PAN"])) == [("PAN", "ABCPE1234F")]
    assert [e for e, _ in found(text, Analyzer(exclude=["PHONE"]))] == ["PAN", "EMAIL"]
    assert found(text, Analyzer(entities=["PAN", "PHONE"], exclude=["PHONE"])) == [
        ("PAN", "ABCPE1234F")
    ]


@pytest.mark.parametrize("option", ["entities", "exclude", "require_context"])
def test_unknown_entity_names_are_rejected(option: str) -> None:
    with pytest.raises(ConfigurationError, match="unknown entity"):
        Analyzer(**{option: ["AADHAR"]})  # type: ignore[arg-type]


def test_entity_option_rejects_a_plain_string() -> None:
    with pytest.raises(ConfigurationError, match="collection"):
        Analyzer(entities="PAN")


def test_supported_entities() -> None:
    assert ANALYZER.supported_entities == sorted(ANALYZER.supported_entities)
    assert len(ANALYZER.supported_entities) == 18
    assert "NAME" in ANALYZER.supported_entities
    assert Analyzer(entities=["PAN", "IFSC"]).supported_entities == ["IFSC", "PAN"]
    assert "PHONE" not in Analyzer(exclude=["PHONE"]).supported_entities


@pytest.mark.parametrize("bad", ["loose", None, 1])
def test_unknown_profile_is_rejected(bad: object) -> None:
    with pytest.raises(ConfigurationError, match="profile"):
        Analyzer(profile=bad)  # type: ignore[arg-type]


def test_profiles_change_what_is_found() -> None:
    spaced = "call 9 8 7 6 5 4 3 2 1 0"
    glyphs = "call 98765 432lO"
    assert found(spaced, Analyzer(profile="strict")) == []
    assert found(spaced) == [("PHONE", "9 8 7 6 5 4 3 2 1 0")]
    assert found(glyphs) == []
    assert found(glyphs, Analyzer(profile="paranoid")) == [("PHONE", "98765 432lO")]
    (finding,) = Analyzer(profile="paranoid").analyze(glyphs)
    assert "normalized:homoglyphs" in finding.reasons


def test_input_size_guard_never_truncates() -> None:
    analyzer = Analyzer(max_input_chars=20)
    assert analyzer.analyze("x" * 6 + "98765 43210" + "x" * 3) == []
    with pytest.raises(InputTooLargeError) as info:
        analyzer.analyze("98765 43210 " + "1" * 9)
    assert "98765" not in str(info.value)
    assert "21" in str(info.value)


@pytest.mark.parametrize("bad", [0, -1, 1.5, True])
def test_max_input_chars_must_be_a_positive_integer(bad: object) -> None:
    with pytest.raises(ConfigurationError, match="max_input_chars"):
        Analyzer(max_input_chars=bad)  # type: ignore[arg-type]


def test_non_string_input_raises_type_error() -> None:
    with pytest.raises(TypeError):
        ANALYZER.analyze(b"98765 43210")  # type: ignore[arg-type]


def test_empty_text() -> None:
    assert ANALYZER.analyze("") == []


# --- overlaps ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "entity"), [("234123412346", "AADHAAR"), ("4012888888881881", "CARD")]
)
def test_bank_account_cue_resolves_checksum_collision(value: str, entity: str) -> None:
    text = f"account number {value}"
    (finding,) = ANALYZER.analyze(text)
    assert (finding.entity, finding.score) == ("BANK_ACCOUNT", 0.55)
    assert ANALYZER.analyze(f"{entity} {value}")[0].entity == entity
    assert Analyzer(threshold=0.7).analyze(text)[0].entity == entity
    assert Analyzer(exclude=["BANK_ACCOUNT"]).analyze(text)[0].entity == entity


@pytest.mark.parametrize("separator", ["\n", "\r\n", ", ", "; ", " | ", "\t", "। ", "\u2028"])
@pytest.mark.parametrize(
    ("value", "entity"), [("234123412346", "AADHAAR"), ("4012888888881881", "CARD")]
)
def test_bank_priority_stays_in_its_field(separator: str, value: str, entity: str) -> None:
    account = f"account number: {value}"
    for left in (value, f"{entity}: {value}"):
        for first, second, expected in [
            (left, account, [entity, "BANK_ACCOUNT"]),
            (account, left, ["BANK_ACCOUNT", entity]),
        ]:
            text = first + separator + second
            assert [f.entity for f in ANALYZER.analyze(text)] == expected
            assert [
                f.entity for f in ANALYZER.analyze_stream([first, separator, second])
            ] == expected


def test_bank_priority_does_not_cross_another_number() -> None:
    text = "Account number 234123412347 and 4012888888881881"
    assert [f.entity for f in ANALYZER.analyze(text)] == ["BANK_ACCOUNT", "CARD"]


def test_higher_score_wins_an_overlap() -> None:
    text = "vid 3456 1278 9012 3459"
    assert found(text) == [("AADHAAR_VID", "3456 1278 9012 3459")]
    card = "virtual id 4111 1111 1111 1111"
    assert found(card) == [("CARD", "4111 1111 1111 1111")]


def test_context_entity_found_when_no_stronger_candidate_overlaps() -> None:
    text = "account number 1234567890123"
    assert found(text) == [("BANK_ACCOUNT", "1234567890123")]


def test_findings_are_sorted_and_do_not_overlap() -> None:
    text = "PAN ABCPE1234F, mob 98765 43210, aadhaar 2345 6789 0124, a@b.co"
    findings = ANALYZER.analyze(text)
    assert [f.start for f in findings] == sorted(f.start for f in findings)
    for a, b in itertools.pairwise(findings):
        assert a.end <= b.start
    assert [f.entity for f in findings] == ["PAN", "PHONE", "AADHAAR", "EMAIL"]


def test_gstin_wins_over_the_pan_inside_it() -> None:
    assert found("27AAPFU0939F1ZV") == [("GSTIN", "27AAPFU0939F1ZV")]


def test_email_and_upi_are_told_apart() -> None:
    text = "mail a.b@gmail.com and pay via upi a.b@okaxis."
    assert found(text) == [("EMAIL", "a.b@gmail.com"), ("UPI", "a.b@okaxis")]


@pytest.mark.parametrize("unit", ["ph 98765.43210 ", "फोन ९८७६५ ४३२१० "])
def test_many_normalized_findings_grow_linearly(unit: str) -> None:
    assert grows_linearly(Analyzer().analyze, unit, 1_000, 4_000)


# --- immutability and threads ------------------------------------------------


def test_analyzer_is_immutable() -> None:
    analyzer = Analyzer()
    with pytest.raises(AttributeError):
        analyzer.threshold = 0.1  # type: ignore[misc]
    with pytest.raises(AttributeError):
        analyzer.new_attribute = 1
    assert analyzer.threshold == 0.5
    assert analyzer.profile == "balanced"


def test_concurrent_use_gives_identical_results() -> None:
    texts = [f"mob 98765 4321{i} aadhaar 2345 6789 0124 PAN ABCPE1234F" for i in range(10)]
    expected = [ANALYZER.analyze(t) for t in texts]
    results: list[list[list[Finding]]] = []

    def work() -> None:
        results.append([ANALYZER.analyze(t) for t in texts])

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [expected] * 8
