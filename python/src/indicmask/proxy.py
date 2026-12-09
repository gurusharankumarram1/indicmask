"""PrivacyProxy: talk to a language model without sending it personal data.

The prompt is masked with placeholders (`<PHONE_1>`), the model gets the
masked prompt and an instruction to keep placeholders as written, and the
placeholders in its answer are put back. The model is any function you pass;
indicmask depends on no model SDK:

- `ask(prompt, llm_fn)`: `llm_fn(masked_prompt, instruction) -> str`
- `aask(prompt, async_llm_fn)`: the same, returning an awaitable
- `stream(prompt, llm_stream_fn)`: `llm_stream_fn(...)` yields str chunks;
  placeholders split across chunks are restored correctly.

Every call uses a new Session unless one is passed. Pass one Session per end
user to let a conversation refer back to earlier placeholders; never share a
session between users.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field

from .errors import ConfigurationError
from .findings import Finding
from .masking import Masker, MaskResult
from .session import RestoringStream, Session
from .spec import masking_data

PLACEHOLDER_INSTRUCTION = masking_data().placeholder_instruction

LlmFn = Callable[[str, str], str]
AsyncLlmFn = Callable[[str, str], Awaitable[str]]
LlmStreamFn = Callable[[str, str], Iterable[str]]


@dataclass(frozen=True)
class ProxyResult:
    """The model's answer with values restored, and what was actually sent and received."""

    answer: str = field(repr=False)  # holds original values: never part of the repr
    masked_prompt: str
    masked_answer: str
    findings: list[Finding]
    unresolved_tokens: tuple[str, ...]


def _reply(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("the model function must return str")
    return value


class PrivacyProxy:
    """Masks prompts with placeholders and restores them in the model's answer."""

    __slots__ = ("_masker",)

    def __init__(self, masker: Masker | None = None) -> None:
        masker = Masker(strategy="pseudonym") if masker is None else masker
        if not isinstance(masker, Masker):
            raise ConfigurationError("masker must be a Masker")
        strategies = {masker.strategy, *masker.per_entity.values()}
        if strategies != {"pseudonym"}:
            raise ConfigurationError(
                "PrivacyProxy needs the pseudonym strategy for every entity to restore answers"
            )
        self._masker = masker

    def __repr__(self) -> str:
        return f"PrivacyProxy(masker={self._masker!r})"

    def ask(self, prompt: str, llm_fn: LlmFn, *, session: Session | None = None) -> ProxyResult:
        """Mask `prompt`, call `llm_fn`, and unmask its answer."""
        masked, store = self._mask(prompt, session)
        return self._result(masked, _reply(llm_fn(masked.text, PLACEHOLDER_INSTRUCTION)), store)

    async def aask(
        self, prompt: str, async_llm_fn: AsyncLlmFn, *, session: Session | None = None
    ) -> ProxyResult:
        """Like `ask`, for a model function that returns an awaitable."""
        masked, store = self._mask(prompt, session)
        pending = async_llm_fn(masked.text, PLACEHOLDER_INSTRUCTION)
        if not inspect.isawaitable(pending):
            raise TypeError("async_llm_fn must return an awaitable")
        return self._result(masked, _reply(await pending), store)

    def stream(
        self, prompt: str, llm_stream_fn: LlmStreamFn, *, session: Session | None = None
    ) -> Iterator[str]:
        """Mask `prompt` now; yield the model's streamed answer with values restored."""
        masked, store = self._mask(prompt, session)
        return self._restored(llm_stream_fn(masked.text, PLACEHOLDER_INSTRUCTION), store)

    @staticmethod
    def _restored(chunks: Iterable[str], session: Session) -> Iterator[str]:
        restorer = RestoringStream(session)
        for chunk in chunks:
            if not isinstance(chunk, str):
                raise TypeError("streamed chunks must be str")
            text = restorer.feed(chunk)
            if text:
                yield text
        rest = restorer.finish()
        if rest:
            yield rest

    def _mask(self, prompt: str, session: Session | None) -> tuple[MaskResult, Session]:
        if not isinstance(prompt, str):
            raise TypeError("prompt must be a str")
        store = Session() if session is None else session
        return self._masker.mask(prompt, session=store), store

    @staticmethod
    def _result(masked: MaskResult, reply: str, session: Session) -> ProxyResult:
        answer = session.unmask(reply)
        return ProxyResult(answer, masked.text, reply, masked.findings, session.unresolved_tokens)
