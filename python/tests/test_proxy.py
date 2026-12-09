"""The privacy proxy: mask the prompt, call the model, unmask the answer."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from indicmask import (
    PLACEHOLDER_INSTRUCTION,
    Analyzer,
    ConfigurationError,
    Masker,
    PrivacyProxy,
    ProxyResult,
    Session,
)

PROMPT = "Mera mobile 98765 43210 hai aur aadhaar 2345 6789 0124. Kya yeh sahi hai?"
MASKED = "Mera mobile <PHONE_1> hai aur aadhaar <AADHAAR_1>. Kya yeh sahi hai?"


class Model:
    """A stand-in for a language model: records its inputs and echoes the prompt."""

    def __init__(self, reply: str = "Aapne likha: {prompt}") -> None:
        self.reply = reply
        self.calls: list[tuple[str, str]] = []

    def __call__(self, prompt: str, instruction: str) -> str:
        self.calls.append((prompt, instruction))
        return self.reply.format(prompt=prompt)


def test_ask_masks_the_prompt_and_unmasks_the_answer() -> None:
    model = Model()
    result = PrivacyProxy().ask(PROMPT, model)
    assert model.calls == [(MASKED, PLACEHOLDER_INSTRUCTION)]
    assert result.masked_prompt == MASKED
    assert result.masked_answer == f"Aapne likha: {MASKED}"
    assert result.answer == f"Aapne likha: {PROMPT}"
    assert [f.entity for f in result.findings] == ["PHONE", "AADHAAR"]
    assert result.unresolved_tokens == ()


def test_the_instruction_explains_placeholders() -> None:
    assert "<PHONE_1>" in PLACEHOLDER_INSTRUCTION
    assert "exactly" in PLACEHOLDER_INSTRUCTION


def test_each_call_gets_a_new_session_unless_one_is_passed() -> None:
    proxy = PrivacyProxy()
    first = proxy.ask("call 98765 43210", Model("ok"))
    second = proxy.ask("call 91234 56789", Model("number is <PHONE_1>"))
    assert first.masked_prompt == second.masked_prompt == "call <PHONE_1>"
    assert second.answer == "number is 91234 56789"
    session = Session()
    proxy.ask("call 98765 43210", Model("ok"), session=session)
    later = proxy.ask("and 91234 56789?", Model("<PHONE_1> and <PHONE_2>"), session=session)
    assert later.masked_prompt == "and <PHONE_2>?"
    assert later.answer == "98765 43210 and 91234 56789"


def test_one_session_per_user_keeps_users_apart() -> None:
    proxy = PrivacyProxy()
    alice, bob = Session(), Session()
    proxy.ask("my number 98765 43210", Model("ok"), session=alice)
    stolen = proxy.ask("what is <PHONE_1>?", Model("it is <PHONE_1>"), session=bob)
    assert "98765 43210" not in stolen.answer
    assert stolen.unresolved_tokens == ("<PHONE_1>",)


def test_unknown_placeholders_in_the_answer_are_reported() -> None:
    result = PrivacyProxy().ask(PROMPT, Model("<PHONE_1>, <PHONE_7>, <EMAIL_1>"))
    assert result.answer == "98765 43210, <PHONE_7>, <EMAIL_1>"
    assert result.unresolved_tokens == ("<PHONE_7>", "<EMAIL_1>")


def test_result_repr_never_shows_the_answer() -> None:
    result = PrivacyProxy().ask(PROMPT, Model())
    assert isinstance(result, ProxyResult)
    assert "98765" not in repr(result)
    assert "2345 6789" not in repr(result)
    assert MASKED in repr(result)


def test_model_errors_propagate_unchanged() -> None:
    def broken(prompt: str, instruction: str) -> str:
        raise RuntimeError("model unavailable")

    with pytest.raises(RuntimeError, match="model unavailable"):
        PrivacyProxy().ask(PROMPT, broken)


def test_the_answer_must_be_text() -> None:
    with pytest.raises(TypeError, match="must return str"):
        PrivacyProxy().ask(PROMPT, lambda p, i: None)  # type: ignore[arg-type,return-value]
    with pytest.raises(TypeError, match="prompt must be a str"):
        PrivacyProxy().ask(None, Model())  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "masker",
    [
        Masker(strategy="redact"),
        Masker(strategy="pseudonym", per_entity={"PHONE": "partial"}),
    ],
)
def test_only_pseudonyms_can_be_restored(masker: Masker) -> None:
    with pytest.raises(ConfigurationError, match="pseudonym"):
        PrivacyProxy(masker)


def test_proxy_needs_a_masker() -> None:
    with pytest.raises(ConfigurationError, match="Masker"):
        PrivacyProxy("pseudonym")  # type: ignore[arg-type]
    custom = Masker(Analyzer(entities=["PHONE"]))
    result = PrivacyProxy(custom).ask(PROMPT, Model())
    assert result.masked_prompt == PROMPT.replace("98765 43210", "<PHONE_1>")
    assert repr(PrivacyProxy(custom)).startswith("PrivacyProxy(masker=Masker(")


# --- async ------------------------------------------------------------------------------


def test_aask() -> None:
    model = Model()

    async def call(prompt: str, instruction: str) -> str:
        await asyncio.sleep(0)
        return model(prompt, instruction)

    result = asyncio.run(PrivacyProxy().aask(PROMPT, call))
    assert result.answer == f"Aapne likha: {PROMPT}"
    assert model.calls == [(MASKED, PLACEHOLDER_INSTRUCTION)]


def test_aask_needs_an_awaitable_returning_text() -> None:
    async def wrong(prompt: str, instruction: str) -> int:
        return 3

    with pytest.raises(TypeError, match="awaitable"):
        asyncio.run(PrivacyProxy().aask(PROMPT, lambda p, i: "x"))  # type: ignore[arg-type,return-value]
    with pytest.raises(TypeError, match="must return str"):
        asyncio.run(PrivacyProxy().aask(PROMPT, wrong))  # type: ignore[arg-type]


# --- streaming --------------------------------------------------------------------------

REPLY = "Aapka number <PHONE_1> aur aadhaar <AADHAAR_1> hai; <PHONE_9> nahi."
ANSWER = "Aapka number 98765 43210 aur aadhaar 2345 6789 0124 hai; <PHONE_9> nahi."


def streamed(chunks: list[str]) -> tuple[str, list[tuple[str, str]]]:
    calls: list[tuple[str, str]] = []

    def model(prompt: str, instruction: str) -> Iterator[str]:
        calls.append((prompt, instruction))
        yield from chunks

    return "".join(PrivacyProxy().stream(PROMPT, model)), calls


def test_stream_restores_placeholders_split_at_every_position() -> None:
    for cut in range(len(REPLY) + 1):
        out, calls = streamed([REPLY[:cut], REPLY[cut:]])
        assert out == ANSWER, cut
        assert calls == [(MASKED, PLACEHOLDER_INSTRUCTION)]


def test_stream_one_character_at_a_time_and_empty_chunks() -> None:
    assert streamed(list(REPLY))[0] == ANSWER
    assert streamed(["", REPLY, ""])[0] == ANSWER
    assert streamed([])[0] == ""


def test_stream_yields_text_as_soon_as_it_is_safe() -> None:
    def model(prompt: str, instruction: str) -> Iterator[str]:
        yield from ("Hello ", "<PHO", "NE_1> bye")

    out = list(PrivacyProxy().stream(PROMPT, model))
    assert out == ["Hello ", "98765 43210 bye"]


def test_stream_uses_the_given_session() -> None:
    session = Session()

    def model(prompt: str, instruction: str) -> Iterator[str]:
        yield "<PHONE_1> <PHONE_2>"

    assert "".join(PrivacyProxy().stream("call 98765 43210", model, session=session)) == (
        "98765 43210 <PHONE_2>"
    )
    assert session.unresolved_tokens == ("<PHONE_2>",)


def test_stream_checks_its_input_before_the_first_chunk() -> None:
    def model(prompt: str, instruction: str) -> Iterator[str]:
        yield "x"

    with pytest.raises(TypeError, match="prompt must be a str"):
        PrivacyProxy().stream(b"x", model)  # type: ignore[arg-type]


def test_stream_chunks_must_be_text() -> None:
    def model(prompt: str, instruction: str) -> Iterator[object]:
        yield "ok"
        yield 5

    with pytest.raises(TypeError, match="chunks must be str"):
        list(PrivacyProxy().stream(PROMPT, model))  # type: ignore[arg-type]
