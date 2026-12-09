"""Masker options, secret keys and record masking."""

from __future__ import annotations

import pickle
import warnings

import pytest

from indicmask import Analyzer, ConfigurationError, Masker, Session

SECRET = "test-secret-for-unit-tests-only-0123456789"
ANALYZER = Analyzer()
TEXT = "Ravi ka mobile 98765 43210 aur aadhaar 2345 6789 0124 hai"


def masker(strategy: str = "pseudonym", **kwargs: object) -> Masker:
    return Masker(ANALYZER, strategy=strategy, secret=SECRET, **kwargs)  # type: ignore[arg-type]


def masked(text: str, strategy: str = "pseudonym", **kwargs: object) -> str:
    return masker(strategy, **kwargs).mask(text).text


# --- options and keys -----------------------------------------------------------------

STRATEGY_ERROR = "strategy must be one of: redact, partial, pseudonym, hash, fake"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"strategy": "mask"}, STRATEGY_ERROR),
        ({"strategy": None}, STRATEGY_ERROR),
        ({"per_entity": {"PHONE": "blur"}}, STRATEGY_ERROR),
        ({"per_entity": {"SSN": "redact"}}, "per_entity: unknown entity 'SSN'"),
        (
            {"per_entity": [("PHONE", "redact")]},
            "per_entity must be a mapping of entity to strategy",
        ),
        ({"secret": "short"}, "secret must be at least 32 bytes long"),
        ({"secret": 12345}, "secret must be str, bytes, 'env' or None"),
        ({"analyzer": "default"}, "analyzer must be an Analyzer"),
        ({"label": 3}, "label must be text of at most 100 characters"),
    ],
)
def test_invalid_options_are_rejected(kwargs: dict[str, object], message: str) -> None:
    options = {"analyzer": ANALYZER, "secret": SECRET, **kwargs}
    analyzer = options.pop("analyzer")
    with pytest.raises(ConfigurationError) as info:
        Masker(analyzer, **options)  # type: ignore[arg-type]
    assert str(info.value) == message


def test_short_secret_is_not_echoed() -> None:
    with pytest.raises(ConfigurationError) as info:
        Masker(ANALYZER, strategy="pseudonym", secret="tiny-secret-value")
    assert "tiny-secret-value" not in str(info.value)


def test_default_analyzer() -> None:
    assert Masker().analyzer.supported_entities == ANALYZER.supported_entities


def test_secret_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    assert Masker(ANALYZER, strategy="hash", secret="env").mask(TEXT).text == masked(TEXT, "hash")
    monkeypatch.delenv("INDICMASK_SECRET")
    with pytest.raises(ConfigurationError, match="INDICMASK_SECRET"):
        Masker(ANALYZER, strategy="hash", secret="env")
    monkeypatch.setenv("INDICMASK_SECRET", "")
    with pytest.raises(ConfigurationError, match="INDICMASK_SECRET"):
        Masker(ANALYZER, strategy="hash", secret="env")


@pytest.mark.parametrize(
    ("strategy", "per_entity"),
    [("hash", None), ("fake", None), ("redact", {"PHONE": "hash"}), ("partial", {"PAN": "fake"})],
)
def test_hash_and_fake_without_a_secret_warn_and_use_a_process_key(
    strategy: str, per_entity: dict[str, str] | None
) -> None:
    with pytest.warns(UserWarning, match="random key for this process") as warned:
        first = Masker(ANALYZER, strategy=strategy, per_entity=per_entity)  # type: ignore[arg-type]
    with pytest.warns(UserWarning, match="random key"):
        second = Masker(ANALYZER, strategy=strategy, per_entity=per_entity)  # type: ignore[arg-type]
    assert str(warned[0].message) == (
        "no secret given: hash and fake use a random key for this process only, "
        "so their output changes between runs; pass secret=... or secret='env'"
    )
    assert warned[0].filename == __file__  # the warning points at the caller
    text = "PAN ABCPE1234F, mobile 98765 43210"
    assert first.mask(text).text == second.mask(text).text
    assert repr(first).endswith("secret='random')")


@pytest.mark.parametrize("strategy", ["redact", "partial", "pseudonym"])
def test_no_warning_when_no_key_is_needed(strategy: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        m = Masker(ANALYZER, strategy=strategy)  # type: ignore[arg-type]
    assert repr(m).endswith("secret=None)")


def test_repr_never_shows_the_secret() -> None:
    m = masker("hash", per_entity={"PHONE": "partial"})
    assert repr(m) == "Masker(strategy='hash', per_entity={'PHONE': 'partial'}, secret='given')"
    assert SECRET not in repr(m)


def test_masker_is_immutable_and_cannot_be_pickled() -> None:
    m = masker()
    message = r"^Masker is immutable; create a new one instead$"
    with pytest.raises(AttributeError, match=message):
        m.strategy = "redact"  # type: ignore[misc]
    with pytest.raises(AttributeError, match=message):
        del m._strategy
    with pytest.raises(TypeError, match=r"^a Masker holds a secret key and cannot be pickled$"):
        pickle.dumps(m)


# --- records ---------------------------------------------------------------------------


def test_mask_record() -> None:
    record = {
        "name": "Ramesh Kumar",
        "phone": 9876543210,
        "note": "call 98765 43210 after 5",
        "city": "Pune",
        "empty": "",
        "none": None,
    }
    rules = {"name": "NAME", "phone": "PHONE", "note": "detect", "empty": "NAME",
             "none": "PHONE", "missing": "PHONE"}  # fmt: skip
    out = masker().mask_record(record, rules=rules)
    assert out == {
        "name": "<NAME_1>",
        "phone": "<PHONE_1>",
        "note": "call <PHONE_1> after 5",
        "city": "Pune",
        "empty": "",
        "none": None,
    }
    assert record["phone"] == 9876543210


def test_mask_record_uses_the_given_session_and_strategies() -> None:
    session = Session()
    m = masker("redact", per_entity={"NAME": "pseudonym"})
    rec = {"name": "Asha <NAME_1>", "pan": "ABCPE1234F"}
    out = m.mask_record(rec, rules={"name": "NAME", "pan": "PAN"}, session=session)
    assert out == {"name": "<NAME_2>", "pan": "[PAN]"}
    assert session.unmask("<NAME_2>") == "Asha <NAME_1>"
    assert m.mask_record({"pan": "ABCPE1234F"}, rules={"pan": "detect"}) == {"pan": "[PAN]"}


@pytest.mark.parametrize(
    ("record", "rules", "message"),
    [
        ({"a": "x"}, {"a": "SSN"}, "rules: unknown entity 'SSN'"),
        (
            {"a": "x"},
            [("a", "NAME")],
            "rules must be a mapping of field name to entity or 'detect'",
        ),
        ({"a": "x"}, {1: "NAME"}, "rules: field names must be str"),
        ({"a": ["x"]}, {"a": "NAME"}, "field 'a' holds a list; mask str or int"),
        ({"a": True}, {"a": "NAME"}, "field 'a' holds a bool; mask str or int"),
        ({"a": 1.5}, {"a": "detect"}, "field 'a' holds a float; mask str or int"),
    ],
)
def test_mask_record_errors(record: object, rules: object, message: str) -> None:
    with pytest.raises(ConfigurationError) as info:
        masker().mask_record(record, rules=rules)  # type: ignore[arg-type]
    assert str(info.value) == message


def test_whole_field_values_are_not_read_as_spoken_numbers() -> None:
    out = masker("partial").mask_record({"p": "98765 43210"}, rules={"p": "PHONE"})
    assert out == {"p": "XXXXX X3210"}


def test_mask_record_needs_a_mapping() -> None:
    with pytest.raises(TypeError, match=r"^record must be a mapping$"):
        masker().mask_record([("a", "b")], rules={})  # type: ignore[arg-type]
    with pytest.raises(TypeError, match=r"^session must be a Session$"):
        masker().mask_record({}, rules={}, session="s")  # type: ignore[arg-type]


# --- fake categories ------------------------------------------------------------------------

CATEGORY_TEXT = "GSTIN 27AAPFU0939F1ZV, gaadi MH 12 AB 1234"


def test_fakes_keep_categories_only_on_request() -> None:
    kept = masker("fake", keep_categories=True).mask(CATEGORY_TEXT).text
    assert kept.startswith("GSTIN 27")
    assert kept[11] == "F"  # PAN holder type inside the GSTIN
    assert kept.split("gaadi ")[1].startswith("MH ")
    random = [
        Masker(ANALYZER, strategy="fake", secret=SECRET + str(i)).mask(CATEGORY_TEXT).text
        for i in range(12)
    ]
    assert len({text.split("gaadi ")[1][:2] for text in random}) > 3
    assert len({text[6:8] for text in random}) > 3


def test_keep_categories_must_be_a_bool() -> None:
    with pytest.raises(ConfigurationError) as info:
        masker("fake", keep_categories="yes")
    assert str(info.value) == "keep_categories must be True or False"
    assert repr(masker("fake", keep_categories=True)).endswith(
        "secret='given', keep_categories=True)"
    )
    assert repr(masker("fake")).endswith("secret='given')")
