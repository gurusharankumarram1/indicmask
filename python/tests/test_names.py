"""Names are found only after a cue: an honorific, a self-introduction or a form field."""

from __future__ import annotations

import re
from functools import partial

import pytest
from helpers import best_seconds, grows_linearly, scan_all

from indicmask import Analyzer
from indicmask._regex_check import check_pattern
from indicmask.context import default_index
from indicmask.names import NameFinder, default_finder, name_patterns
from indicmask.spec import load_spec

ANALYZER = Analyzer()


def names(text: str, analyzer: Analyzer = ANALYZER) -> list[str]:
    return [f.value_in(text) for f in analyzer.analyze(text) if f.entity == "NAME"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Please call Mr Ramesh Kumar today", ["Ramesh Kumar"]),
        ("Mrs. Sunita Devi called", ["Sunita Devi"]),
        ("Dr.Anil Roy is on leave", ["Anil Roy"]),
        ("Ms Priya", ["Priya"]),
        ("Shri Mohan Lal Chopra ne kaha", ["Mohan Lal Chopra"]),
        ("Smt Kavita Fernandes, Pune", ["Kavita Fernandes"]),
        ("Kumari Neha Gill", ["Neha Gill"]),
        ("Sri Vinay Raju", ["Vinay Raju"]),
    ],
)
def test_latin_honorifics(text: str, expected: list[str]) -> None:
    assert names(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("श्री रमेश कुमार ने कहा", ["रमेश कुमार"]),
        ("श्रीमती सुनीता देवी से बात हुई", ["सुनीता देवी"]),
        ("सुश्री अनीता", ["अनीता"]),
        ("डॉ. अनिल दत्ता", ["अनिल दत्ता"]),
        ("डॉ अनिल दत्ता", ["अनिल दत्ता"]),
    ],
)
def test_devanagari_honorifics(text: str, expected: list[str]) -> None:
    assert names(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hi, my name is Rahul Dutta.", ["Rahul Dutta"]),
        ("My Name Is anita desai and I need help", ["anita desai"]),
        ("mera naam Sunita Devi hai", ["Sunita Devi"]),
        ("Mera naam Rahul hai aur", ["Rahul"]),
        ("mera nam priya hai", ["priya"]),
        ("mera naam hai Sameer", ["Sameer"]),
        ("मेरा नाम जोया है।", ["जोया"]),
        ("मेरा नाम रवि प्रकाश है", ["रवि प्रकाश"]),
    ],
)
def test_self_introductions(text: str, expected: list[str]) -> None:
    assert names(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Name: Ramesh Kumar", ["Ramesh Kumar"]),
        ("Full name: Priya Pinto\nCity: Kochi", ["Priya Pinto"]),
        ("Customer name: ANIL KUMAR", ["ANIL KUMAR"]),
        ("Name:arjun", ["arjun"]),
        ("NAME: RAMESH KUMAR", ["RAMESH KUMAR"]),
        ("Full Name: Priya Pinto", ["Priya Pinto"]),
        ("नाम: कविता देवी", ["कविता देवी"]),
        ("Husband's name: Suresh Roy", ["Suresh Roy"]),
        ("Wife's name: Kavya Dutta", ["Kavya Dutta"]),
        ("Wife name: Zoya Khan", ["Zoya Khan"]),
        ("Spouse name: Arif Lobo", ["Arif Lobo"]),
        ("SPOUSE NAME: PAYAL GILL", ["PAYAL GILL"]),
    ],
)
def test_form_fields(text: str, expected: list[str]) -> None:
    assert names(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Ramesh Kumar called yesterday",  # no cue
        "mr ramesh called",  # honorifics are case-sensitive
        "MR Ramesh",
        "Mrs smith",  # honorific needs a capitalized name
        "Username: rahul",  # the cue must be a whole word
        "name: indicmask",  # a lowercase form field is a config key, not a form
        "  - name: Checkout code",
        "customer name: ravi",
        "filename: report",
        "my name is",  # nothing after the cue
        "my name is and",  # only stopwords
        "mera naam hai",
        "Name: 12345",  # digits are never a name
        "Name:\nRamesh",  # a form field stays on one line
        "Drive to Mumbai",
    ],
)
def test_no_name_without_a_proper_cue(text: str) -> None:
    assert names(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "We flew to Sri Lanka in May",  # a place, not a person
        "sent from Colombo, Sri Lanka.",
        "Sri Lankan rupee rates",
        "श्री लंका की यात्रा",
        "open it in Ms Word",
        "Ms Excel sheet attached",
    ],
)
def test_a_non_name_word_right_after_a_cue_is_not_a_name(text: str) -> None:
    assert names(text) == []


def test_a_real_name_after_sri_is_still_found() -> None:
    assert names("Sri Lanka trip booked by Sri Ramesh Gogoi") == ["Ramesh Gogoi"]


def test_a_non_name_word_after_the_first_word_is_part_of_the_name() -> None:
    # Privacy first: a surname that is also a non-name word stays a name.
    assert names("Mr Ravi Lanka called") == ["Ravi Lanka"]
    assert names("Smt Kamla Nagar branch") == ["Kamla Nagar"]
    assert names("श्रीमती कमला नगर ने फोन किया") == ["कमला नगर"]


@pytest.mark.parametrize(
    "text",
    ["I hurt myself Yesterday", "I will fix it myself Tomorrow", "do it myself Sunday"],
)
def test_a_day_word_right_after_a_cue_is_not_a_name(text: str) -> None:
    assert names(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Shri Sagar Traders se maal aaya",
        "Mr Kapoor Medicals open hai",
        "Mr Ravi Kumar Traders ka maal",
        "श्री नवीन मेडिकल से दवा लो",
    ],
)
def test_a_business_word_anywhere_in_a_name_cancels_it(text: str) -> None:
    assert names(text) == []


def test_a_business_word_cancels_only_its_own_name() -> None:
    assert names("Shri Sagar Traders and Shri Ravi Kumar") == ["Ravi Kumar"]


@pytest.mark.parametrize(
    "place",
    [
        "Model Town Masjid", "Model Town Mosque", "Model Town Church", "Model Town Gurudwara",
        "Model Town Gurdwara", "Model Town Dargah", "Model Town Temple", "Model Town Mandir",
        "मॉडल टाउन मस्जिद", "मॉडल टाउन चर्च", "मॉडल टाउन गुरुद्वारा", "मॉडल टाउन दरगाह",
        "मॉडल टाउन मंदिर",
        "Model Town Market", "Model Town Station", "Model Town Stadium", "Model Town Factory",
        "Model Town Warehouse", "Model Town Bakery", "Model Town Museum", "Model Town Library",
        "मॉडल टाउन बाज़ार", "मॉडल टाउन स्टेडियम", "मॉडल टाउन स्टेशन", "मॉडल टाउन संग्रहालय",
        "मॉडल टाउन पुस्तकालय",
    ],
)  # fmt: skip
def test_a_place_word_in_a_form_field_cancels_the_name(place: str) -> None:
    cue = "नाम: " if place.startswith("मॉ") else "Name: "
    assert names(f"{cue}{place}\n") == []
    assert names(f"{cue}Ravi Kumar, {place}\n") == ["Ravi Kumar"]


@pytest.mark.parametrize(
    "label",
    [
        "Bank Account:",
        "Bank  Account:",
        "Bank account number",
        "Hospital:",
        "Store =",
        "Clinic  :",
        "Credit Card:",
    ],
)
def test_next_field_keeps_the_preceding_name(label: str) -> None:
    text = f"Name: Ravi Kumar {label} 1234"
    assert [(f.start, f.end) for f in ANALYZER.analyze(text) if f.entity == "NAME"] == [(6, 16)]
    assert list(ANALYZER.analyze_stream([text[:17], text[17:]])) == ANALYZER.analyze(text)


@pytest.mark.parametrize("label", ["Name:", "Full Name:", "Patient Name:"])
def test_adjacent_name_fields_keep_both_names(label: str) -> None:
    assert names(f"Name: Ravi Kumar {label} Anil") == ["Ravi Kumar", "Anil"]


def test_a_following_field_keeps_the_place_intact() -> None:
    assert names("Name: Blue Library Name: Ravi") == ["Ravi"]
    assert names("Name: Blue Library Phone: 1234") == []


def test_place_words_apply_without_a_locality_prefix() -> None:
    for lexicon in load_spec().lexicons:
        for word in (*lexicon.business_words, *lexicon.place_words, *lexicon.place_suffixes):
            place = f"नीला {word}" if lexicon.language == "hi" else f"Blue {word.title()}"
            assert names(f"Name: {place}\nName: Ravi Kumar") == ["Ravi Kumar"]


def test_locality_alone_does_not_exclude_a_person() -> None:
    assert names("Name: Green Park Roy") == ["Green Park Roy"]
    assert names("नाम: मॉडल टाउन राय") == ["मॉडल टाउन राय"]


def test_place_prefix_does_not_hide_a_name_in_another_field() -> None:
    text = "Name: Green Park Annex\nPatient name: Ravi Park\nनाम: मॉडल टाउन परिसर"
    assert names(text) == ["Ravi Park"]
    assert list(ANALYZER.analyze_stream(text)) == ANALYZER.analyze(text)


def test_generic_name_label_inside_personal_field_keeps_the_name() -> None:
    text = "Name: Green Park Annex\nEmployee Name: Green Park Roy\nमरीज का नाम: मॉडल टाउन राय"
    assert names(text) == ["Green Park Roy", "मॉडल टाउन राय"]
    assert list(ANALYZER.analyze_stream(text)) == ANALYZER.analyze(text)


def test_near_a_person_is_not_a_place_cue() -> None:
    assert names("श्री सागर कुमार के पास") == ["सागर कुमार"]


def test_at_most_three_words() -> None:
    assert names("Mr Vinay Kumar Singh Gill") == ["Vinay Kumar Singh"]


def test_the_name_ends_at_the_first_stopword() -> None:
    assert names("my name is Rahul and I live in Pune") == ["Rahul"]
    assert names("Shri Mohan ne kaha") == ["Mohan"]
    assert names("श्री रमेश जी आए") == ["रमेश"]


def test_context_words_and_number_words_end_a_name() -> None:
    # Regression: the name ran on into "mob" in a log line.
    assert names("Customer name: ANIL KUMAR mob 98765 43210") == ["ANIL KUMAR"]
    assert names("my name is Rahul nine eight seven") == ["Rahul"]
    assert names("mera naam Sunita aadhaar 2345 6789 0124") == ["Sunita"]


def test_common_words_end_hindi_and_hinglish_names() -> None:
    # Regression: Devanagari has no capitals, so "आज" (today) was read as a name.
    assert names("डॉ. अनिल दत्ता आज नहीं आएंगे") == ["अनिल दत्ता"]
    assert names("mera naam rahul kal aaya tha") == ["rahul"]


def test_an_honorific_is_never_part_of_a_name() -> None:
    # Regression: "Mr Mr Mr" was read as a three-word name after each "Mr".
    assert names("Mr Mr Mr") == []
    assert names("Dr Mrs Roy") == ["Roy"]  # the second honorific is a cue itself
    assert names("Mr Ravi Mr Arun") == ["Ravi", "Arun"]


def test_danda_and_digits_are_never_included() -> None:
    assert names("मेरा नाम जोया।") == ["जोया"]
    assert names("Name: Ravi9") == []
    assert names("Mr Ravi 98765 43210") == ["Ravi"]


def test_finding_details() -> None:
    text = "Customer: Mr Ramesh Kumar"
    (finding,) = [f for f in ANALYZER.analyze(text) if f.entity == "NAME"]
    assert (finding.start, finding.end) == (13, 25)
    assert finding.recognizer_id == "name.honorific"
    assert finding.reasons == ("recognizer:name.honorific", "cue:mr")
    assert finding.score == 0.7


def test_cue_kinds_have_their_scores() -> None:
    by_id = {c.id: c.base_score for c in load_spec().names.cues}
    assert by_id == {"name.honorific": 0.7, "name.self_intro": 0.75, "name.form_field": 0.7}
    (finding,) = ANALYZER.analyze("mera naam Rahul hai")
    assert (finding.recognizer_id, finding.score) == ("name.self_intro", 0.75)


def test_offsets_with_emoji_and_mixed_scripts() -> None:
    text = "🙏 नमस्ते, my name is Kiran 😊"
    (finding,) = ANALYZER.analyze(text)
    assert finding.value_in(text) == "Kiran"


def test_name_options() -> None:
    assert "NAME" in ANALYZER.supported_entities
    assert names("Mr Ramesh", Analyzer(exclude=["NAME"])) == []
    only = Analyzer(entities=["NAME"])
    assert [f.entity for f in only.analyze("Mr Ramesh, mob 98765 43210")] == ["NAME"]


def test_the_cue_counts_as_context() -> None:
    assert names("Mr Ramesh", Analyzer(require_context=["NAME"])) == ["Ramesh"]


def test_name_patterns_pass_the_safety_checks() -> None:
    for pattern in name_patterns(load_spec().names, load_spec().lexicons).values():
        check_pattern(pattern)


def test_finder_without_cue_hits_finds_nothing() -> None:
    finder = NameFinder(load_spec().names, ())  # no lexicons, so no cue words
    assert finder.find("Mr Ramesh", "mr ramesh", default_index().scan("Mr Ramesh").items()) == []


def test_patterns_run_only_when_the_scan_found_their_cue_words() -> None:
    finder = default_finder()
    assert finder.find("Mr Ramesh", "mr ramesh", []) == []
    hits = default_index().scan("Mr Ramesh").items()
    assert [m.cue for m in finder.find("Mr Ramesh", "mr ramesh", hits)] == ["mr"]


SHRI = "\u0936\u094d\u0930\u0940"
KA = "\u0915"
DANDA = "\u0964"
ADVERSARIAL = {
    "honorifics": "Mr ",
    "honorific_names": "Mr Ab ",
    "self_intro": "my name is ",
    "long_words": "Name: " + "A" * 30 + " ",
    "devanagari_words": SHRI + " " + KA * 30 + " ",
    "danda": SHRI + " " + (KA + DANDA) * 3 + " ",
}


PATTERNS = name_patterns(load_spec().names, load_spec().lexicons)
LIMIT_SECONDS = 0.200


@pytest.mark.parametrize("cue", sorted(PATTERNS))
@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_name_patterns_are_fast_on_adversarial_input(cue: str, name: str) -> None:
    regex = re.compile(PATTERNS[cue])
    text = ADVERSARIAL[name] * (100_000 // len(ADVERSARIAL[name]))
    for target in (text, text.lower()):
        elapsed = best_seconds(partial(scan_all, regex, target))
        assert elapsed < LIMIT_SECONDS, f"{cue} on {name}: {elapsed * 1000:.1f} ms"


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_name_detection_grows_linearly(name: str) -> None:
    analyzer = Analyzer(entities=["NAME"])
    unit = ADVERSARIAL[name]
    assert grows_linearly(analyzer.analyze, unit, 4_000 // len(unit), 16_000 // len(unit))
