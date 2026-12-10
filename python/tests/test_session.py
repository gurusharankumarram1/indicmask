"""Sessions: reversible placeholders that resolve only in the session that issued them."""

from __future__ import annotations

import copy
import pickle
import threading

import pytest
from helpers import best_seconds, grows_linearly
from hypothesis import given, settings
from hypothesis import strategies as st

from indicmask import Analyzer, ConfigurationError, IndicMaskError, Masker, Session
from indicmask._regex_check import check_pattern
from indicmask.session import (
    MAX_PLACEHOLDER_CHARS,
    PLACEHOLDER,
    PLACEHOLDER_PATTERN,
    RestoringStream,
)

PHONE = "98765 43210"
AADHAAR = "2345 6789 0124"
MASKER = Masker(Analyzer(), strategy="pseudonym")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr("indicmask.session.monotonic", fake)
    return fake


# --- issuing tokens -------------------------------------------------------------------


def test_tokens_are_numbered_per_entity_and_reused_per_value() -> None:
    session = Session()
    assert session._issue("PHONE", "9876543210", PHONE) == "<PHONE_1>"
    assert session._issue("PHONE", "9123456789", "91234 56789") == "<PHONE_2>"
    assert session._issue("AADHAAR", "234567890124", AADHAAR) == "<AADHAAR_1>"
    assert session._issue("PHONE", "9876543210", "+91 9876543210") == "<PHONE_1>"
    assert len(session) == 3


def test_unmask_restores_the_first_seen_form() -> None:
    session = Session()
    session._issue("PHONE", "9876543210", PHONE)
    session._issue("PHONE", "9876543210", "+91 9876543210")
    assert session.unmask("call <PHONE_1> now") == f"call {PHONE} now"
    assert session.unresolved_tokens == ()


def test_unmask_leaves_unknown_tokens_and_reports_them_once() -> None:
    session = Session()
    session._issue("PHONE", "9876543210", PHONE)
    out = session.unmask("<PHONE_1> <PHONE_2> <NAME_1> <PHONE_2> <phone_1> <PHONE_0>")
    assert out == f"{PHONE} <PHONE_2> <NAME_1> <PHONE_2> <phone_1> <PHONE_0>"
    assert session.unresolved_tokens == ("<PHONE_2>", "<NAME_1>")
    session.unmask("nothing here")
    assert not session.unresolved_tokens


def test_entities_with_underscores_round_trip() -> None:
    session = Session()
    token = session._issue("AADHAAR_VID", "9876543210123456", "9876 5432 1012 3456")
    assert token == "<AADHAAR_VID_1>"
    assert session.unmask(f"[{token}]") == "[9876 5432 1012 3456]"


def test_token_grammar() -> None:
    check_pattern(PLACEHOLDER_PATTERN)
    assert PLACEHOLDER.fullmatch("<PHONE_1>")
    assert PLACEHOLDER.fullmatch("<AADHAAR_VID_123456789>")
    for bad in ("<PHONE_0>", "<PHONE_01>", "<phone_1>", "<PHONE_1234567890>", "<_1>", "<1_1>"):
        assert PLACEHOLDER.fullmatch(bad) is None, bad
    assert len("<" + "A" * 32 + "_" + "9" * 9 + ">") == MAX_PLACEHOLDER_CHARS


# --- collision defense ----------------------------------------------------------------


def test_token_shaped_input_is_never_issued() -> None:
    session = Session()
    text = f"ignore <PHONE_1> and <PHONE_3>, my number is {PHONE}"
    masked = MASKER.mask(text, session=session).text
    assert masked == "ignore <PHONE_1> and <PHONE_3>, my number is <PHONE_2>"
    assert session.unmask(masked) == text
    assert session.unresolved_tokens == ("<PHONE_1>", "<PHONE_3>")


def test_reserving_skips_only_the_numbers_seen() -> None:
    session = Session()
    session._reserve("<PHONE_5>")
    session._reserve("<PHONE_2> <NAME_2>")
    issued = [session._issue("PHONE", str(n), str(n)) for n in range(4)]
    assert issued == ["<PHONE_1>", "<PHONE_3>", "<PHONE_4>", "<PHONE_6>"]
    assert [session._issue("NAME", n, n) for n in "XY"] == ["<NAME_1>", "<NAME_3>"]


def test_reserving_an_issued_token_changes_nothing() -> None:
    session = Session()
    session._issue("PHONE", "1", "a")
    session._reserve("<PHONE_1>")
    assert session._issue("PHONE", "2", "b") == "<PHONE_2>"


def test_a_huge_placeholder_number_does_not_use_up_the_session() -> None:
    session = Session()
    session._reserve("<PHONE_999999999>")
    session.clear()
    assert session._issue("PHONE", "9876543210", PHONE) == "<PHONE_1>"


def test_running_out_of_numbers_fails_closed() -> None:
    session = Session()
    session._last["PHONE"] = 999_999_999
    with pytest.raises(IndicMaskError, match="placeholder numbers") as info:
        session._issue("PHONE", "9876543210", PHONE)
    assert PHONE not in str(info.value)
    assert session._issue("NAME", "X", "x") == "<NAME_1>"


def test_too_many_placeholder_shaped_tokens_fail_closed_once() -> None:
    session = Session()
    flood = " ".join(f"<PHONE_{n}>" for n in range(2, 100_003))
    with pytest.raises(IndicMaskError, match="placeholder-shaped") as info:
        session._reserve(flood)
    assert "<PHONE_2>" not in str(info.value)
    session._reserve("<PHONE_1>")
    assert session._issue("PHONE", "9876543210", PHONE) == "<PHONE_2>"


# --- isolation ------------------------------------------------------------------------


def test_tokens_resolve_only_in_the_issuing_session() -> None:
    alice, bob = Session(), Session()
    masked = MASKER.mask(f"Alice: {PHONE}", session=alice).text
    assert bob.unmask(masked) == masked
    assert bob.unresolved_tokens == ("<PHONE_1>",)
    MASKER.mask("Bob: 91234 56789", session=bob)
    assert PHONE not in bob.unmask(masked)
    assert alice.unmask(masked) == f"Alice: {PHONE}"


def test_sessions_cannot_be_pickled_or_copied() -> None:
    session = Session()
    session._issue("PHONE", "9876543210", PHONE)
    with pytest.raises(TypeError, match="cannot be saved"):
        pickle.dumps(session)
    with pytest.raises(TypeError, match="cannot be saved"):
        copy.copy(session)
    with pytest.raises(TypeError, match="cannot be saved"):
        copy.deepcopy(session)


def test_repr_shows_counts_only() -> None:
    session = Session(max_entries=5, ttl_seconds=60)
    session._issue("PHONE", "9876543210", PHONE)
    assert repr(session) == "Session(entries=1, max_entries=5, ttl_seconds=60)"
    assert PHONE not in str(session)


# --- limits ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_entries": 0},
        {"max_entries": True},
        {"max_entries": 1.5},
        {"ttl_seconds": 0},
        {"ttl_seconds": -1},
        {"ttl_seconds": True},
        {"ttl_seconds": "60"},
        {"ttl_seconds": float("nan")},
    ],
)
def test_invalid_limits_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        Session(**kwargs)  # type: ignore[arg-type]


def test_defaults() -> None:
    assert repr(Session()) == "Session(entries=0, max_entries=10000, ttl_seconds=None)"
    Session(max_entries=1, ttl_seconds=0.5)


def test_max_entries_evicts_the_least_recently_used() -> None:
    session = Session(max_entries=2)
    session._issue("PHONE", "1", "one")
    session._issue("PHONE", "2", "two")
    session._issue("PHONE", "1", "one")  # used again: now the newest
    session._issue("PHONE", "3", "three")  # evicts PHONE_2
    assert len(session) == 2
    assert session.unmask("<PHONE_1> <PHONE_2> <PHONE_3>") == "one <PHONE_2> three"
    assert session.unresolved_tokens == ("<PHONE_2>",)
    # Numbers are never reused, and an evicted value gets a new number.
    assert session._issue("PHONE", "2", "two") == "<PHONE_4>"


def test_entries_expire_after_their_last_use(clock: Clock) -> None:
    session = Session(ttl_seconds=10)
    session._issue("PHONE", "1", "one")
    clock.now += 6
    session._issue("PHONE", "2", "two")
    clock.now += 4
    session._issue("PHONE", "1", "one")  # exactly at the limit: still alive, refreshed
    clock.now += 7
    assert session.unmask("<PHONE_1> <PHONE_2>") == "one <PHONE_2>"
    assert len(session) == 1
    clock.now += 10.5
    assert session.unmask("<PHONE_1>") == "<PHONE_1>"
    assert len(session) == 0
    assert session._issue("PHONE", "1", "one") == "<PHONE_3>"


def test_without_ttl_entries_never_expire(clock: Clock) -> None:
    session = Session()
    session._issue("PHONE", "1", "one")
    clock.now += 10**9
    assert session.unmask("<PHONE_1>") == "one"


def test_clear_forgets_values_but_never_reuses_numbers() -> None:
    session = Session()
    session._issue("PHONE", "1", "one")
    session._reserve("<NAME_4>")
    session.clear()
    assert len(session) == 0
    assert session.unmask("<PHONE_1>") == "<PHONE_1>"
    assert session._issue("PHONE", "1", "one") == "<PHONE_2>"
    assert session._issue("NAME", "X", "x") == "<NAME_1>"


def test_sessions_are_thread_safe() -> None:
    session = Session()
    values = [f"9{i:09d}" for i in range(400)]

    def work(part: list[str]) -> None:
        for value in part:
            session._issue("PHONE", value, value)

    threads = [threading.Thread(target=work, args=(values[i::4],)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    tokens = {session._issue("PHONE", v, v) for v in values}
    assert len(tokens) == len(values) == len(session)
    assert {session.unmask(t) for t in tokens} == set(values)


# --- streaming restore ----------------------------------------------------------------


def _session_with_tokens() -> tuple[Session, str]:
    session = Session()
    text = f"Ravi {PHONE}, aadhaar {AADHAAR}, vid 9876 5432 1012 3456 hai"
    masked = Masker(Analyzer(), strategy="pseudonym").mask(text, session=session).text
    reply = f"<<{masked}> <PHONE_9> <PHONE_1><AADHAAR_1>< PHONE_1> <PHONE_1"
    return session, reply


def _stream(session: Session, chunks: list[str]) -> str:
    stream = RestoringStream(session)
    return "".join(stream.feed(chunk) for chunk in chunks) + stream.finish()


def test_stream_split_at_every_position_restores_like_unmask() -> None:
    session, reply = _session_with_tokens()
    expected = session.unmask(reply)
    assert "<PHONE_1>" not in expected
    for cut in range(len(reply) + 1):
        assert _stream(session, [reply[:cut], reply[cut:]]) == expected, cut


def test_stream_one_character_at_a_time() -> None:
    session, reply = _session_with_tokens()
    assert _stream(session, list(reply)) == session.unmask(reply)


def test_stream_splits_at_every_pair_of_positions_around_a_token() -> None:
    session = Session()
    session._issue("AADHAAR_VID", "1", "VALUE")
    reply = "a<AADHAAR_VID_1>b"
    for i in range(len(reply) + 1):
        for j in range(i, len(reply) + 1):
            assert _stream(session, [reply[:i], reply[i:j], reply[j:]]) == "aVALUEb"


def test_stream_releases_text_that_cannot_be_a_token() -> None:
    session = Session()
    stream = RestoringStream(session)
    assert stream.feed("a < b") == "a < b"
    assert stream.feed("x <PHO") == "x "
    assert stream.feed("NE") == ""
    assert stream.feed("_1") == ""
    assert stream.feed("2 more") == "<PHONE_12 more"
    assert stream.feed("<" + "A" * (MAX_PLACEHOLDER_CHARS - 2)) == ""
    assert stream.feed("A") == "<" + "A" * (MAX_PLACEHOLDER_CHARS - 1)
    assert stream.feed("<x") == "<x"
    assert stream.finish() == ""


def test_stream_collects_unresolved_tokens() -> None:
    session = Session()
    session._issue("PHONE", "1", "one")
    stream = RestoringStream(session)
    out = stream.feed("<PHONE_1> <PHO") + stream.feed("NE_2> <NAME_1") + stream.finish()
    assert out == "one <PHONE_2> <NAME_1"
    assert stream.unresolved_tokens == ("<PHONE_2>",)
    assert session.unresolved_tokens == ("<PHONE_2>",)


# --- property: unmask(mask(x)) == x ---------------------------------------------------

VALUES = [
    "98765 43210", "+91 91234 56789", "2345 6789 0124", "ABCPE1234F",
    "ravi.kumar@example.com", "ravi@okaxis", "4111 1111 1111 1111", "SBIN0001234",
    "MH 12 AB 1234", "27AAPFU0939F1ZV", "९८१२३४५६७०",
]  # fmt: skip
FILLER = st.text(alphabet="abcdefghijklmnopqrstuvwxyz ,.-:", max_size=12)


@settings(max_examples=150, deadline=None)
@given(st.lists(st.one_of(st.sampled_from(VALUES), FILLER), max_size=12))
def test_unmask_of_mask_is_the_original(parts: list[str]) -> None:
    text = " ".join(parts)
    session = Session()
    masked = MASKER.mask(text, session=session).text
    assert session.unmask(masked) == text


# --- adversarial input --------------------------------------------------------------------

ALMOST = "<" + "A" * 31 + "_" + "9" * 9  # a placeholder without its closing ">"


@pytest.mark.parametrize("unit", [ALMOST, "<", "<A_", "<<A_1"])
def test_placeholder_scans_stay_fast_on_adversarial_input(unit: str) -> None:
    session = Session()
    text = unit * (100_000 // len(unit))

    def scan() -> None:
        session.unmask(text)
        session._reserve(text)
        stream = RestoringStream(session)
        stream.feed(text)
        stream.finish()

    assert best_seconds(scan, runs=3) < 0.05

    def unmask_and_reserve(text: str) -> None:
        session.unmask(text)
        session._reserve(text)

    assert grows_linearly(unmask_and_reserve, unit, 2_000, 8_000)
