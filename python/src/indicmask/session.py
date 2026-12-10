"""Sessions: reversible placeholders for one conversation or one end user.

A session hands out placeholders such as `<PHONE_1>` while text is masked and
puts the original values back with `unmask`. Placeholders resolve only in the
session that issued them; there is no global store and nothing is written to
disk, and a session cannot be pickled or copied.

The same value (by its canonical form) always gets the same placeholder in a
session, and `unmask` restores the form that was seen first. Numbers are never
reused, not even after `clear()` or when an entry was evicted or expired, so a
placeholder can never come back with a different value.

Collision defense: before masking, placeholder-shaped strings in the input are
reserved. The session then skips those numbers for that entity, so text that
already contained `<PHONE_3>` can never be turned into someone's phone number
by `unmask`. A session keeps at most 100,000 reserved numbers; input that would
reserve more raises IndicMaskError and leaves the session as it was.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from time import monotonic
from typing import NamedTuple, NoReturn

from .errors import ConfigurationError, IndicMaskError

PLACEHOLDER_PATTERN = "<([A-Z][A-Z0-9_]{0,31})_([1-9][0-9]{0,8})>"
PLACEHOLDER = re.compile(PLACEHOLDER_PATTERN)
MAX_PLACEHOLDER_CHARS = 44  # "<" + 32-character entity + "_" + 9 digits + ">"
_PLACEHOLDER_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
_MAX_NUMBER = 999_999_999
_MAX_RESERVED = 100_000


class _Entry(NamedTuple):
    value: str
    key: tuple[str, str]
    used: float


def _limits(max_entries: object, ttl_seconds: object) -> tuple[int, float | None]:
    if not isinstance(max_entries, int) or isinstance(max_entries, bool) or max_entries < 1:
        raise ConfigurationError("max_entries must be a positive whole number")
    if ttl_seconds is not None and (
        not isinstance(ttl_seconds, int | float)
        or isinstance(ttl_seconds, bool)
        or not ttl_seconds > 0
    ):
        raise ConfigurationError("ttl_seconds must be a positive number or None")
    return max_entries, ttl_seconds


class Session:
    """Placeholders issued while masking, and their original values."""

    __slots__ = (
        "_by_key", "_entries", "_last", "_lock", "_max", "_reserved", "_ttl", "_unresolved",
    )  # fmt: skip

    def __init__(self, *, max_entries: int = 10_000, ttl_seconds: float | None = None) -> None:
        self._max, self._ttl = _limits(max_entries, ttl_seconds)
        self._entries: OrderedDict[str, _Entry] = OrderedDict()  # oldest use first
        self._by_key: dict[tuple[str, str], str] = {}
        self._last: dict[str, int] = {}  # highest number issued per entity
        self._reserved: dict[str, set[int]] = {}  # numbers seen in input, above _last
        self._unresolved: tuple[str, ...] = ()
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return (
            f"Session(entries={len(self._entries)}, max_entries={self._max}, "
            f"ttl_seconds={self._ttl})"
        )

    def __len__(self) -> int:
        return len(self._entries)

    def __reduce__(self) -> NoReturn:
        raise TypeError("a Session holds original values and cannot be saved or copied")

    def __copy__(self) -> NoReturn:
        self.__reduce__()

    def __deepcopy__(self, memo: object) -> NoReturn:
        self.__reduce__()

    @property
    def unresolved_tokens(self) -> tuple[str, ...]:
        """Placeholders in the last `unmask` input that this session cannot resolve."""
        return self._unresolved

    def unmask(self, text: str) -> str:
        """`text` with every placeholder this session issued replaced by its value."""
        unresolved: list[str] = []
        restored = self._restore(text, unresolved)
        self._unresolved = tuple(unresolved)
        return restored

    def clear(self) -> None:
        """Forget all values. Placeholder numbers already used stay used."""
        with self._lock:
            self._entries.clear()
            self._by_key.clear()

    def _restore(self, text: str, unresolved: list[str]) -> str:
        def value(match: re.Match[str]) -> str:
            token = match.group()
            entry = self._entries.get(token)
            if entry is not None:
                return entry.value
            if token not in unresolved:
                unresolved.append(token)
            return token

        with self._lock:
            self._expire(monotonic())
            return PLACEHOLDER.sub(value, text)

    def _reserve(self, text: str) -> None:
        """Never issue placeholders that already appear in `text`."""
        with self._lock:
            seen: dict[str, set[int]] = {}
            for match in PLACEHOLDER.finditer(text):
                entity, number = match.group(1), int(match.group(2))
                if number > self._last.get(entity, 0):
                    seen.setdefault(entity, set()).add(number)
            for entity, numbers in seen.items():
                numbers.update(self._reserved.get(entity, ()))
            total = sum(len(numbers) for numbers in {**self._reserved, **seen}.values())
            if total > _MAX_RESERVED:
                raise IndicMaskError("too many placeholder-shaped tokens for one session")
            self._reserved.update(seen)

    def _issue(self, entity: str, canonical: str, value: str) -> str:
        """The placeholder for a value, issuing a new one when needed."""
        key = (entity, canonical)
        with self._lock:
            now = monotonic()
            self._expire(now)
            token = self._by_key.get(key)
            if token is None:
                token = self._next(entity)
            else:
                value = self._entries.pop(token).value
            self._entries[token] = _Entry(value, key, now)
            self._by_key[key] = token
            while len(self._entries) > self._max:
                self._drop_oldest()
            return token

    def _next(self, entity: str) -> str:
        number = self._last.get(entity, 0) + 1
        reserved = self._reserved.get(entity, set())
        while number in reserved:
            reserved.discard(number)
            number += 1
        if number > _MAX_NUMBER:
            raise IndicMaskError("this session has no placeholder numbers left for this entity")
        self._last[entity] = number
        return f"<{entity}_{number}>"

    def _expire(self, now: float) -> None:
        if self._ttl is None:
            return
        while self._entries and now - next(iter(self._entries.values())).used > self._ttl:
            self._drop_oldest()

    def _drop_oldest(self) -> None:
        _, entry = self._entries.popitem(last=False)
        del self._by_key[entry.key]


class RestoringStream:
    """Unmasks text that arrives in chunks, even when a placeholder is split.

    Text from the last `<` on is held back while it can still become a
    placeholder; at most MAX_PLACEHOLDER_CHARS - 1 characters are ever held.
    """

    __slots__ = ("_held", "_session", "_unresolved")

    def __init__(self, session: Session) -> None:
        self._session = session
        self._held = ""
        self._unresolved: list[str] = []

    @property
    def unresolved_tokens(self) -> tuple[str, ...]:
        return tuple(self._unresolved)

    def feed(self, chunk: str) -> str:
        """Restored text that is safe to release after `chunk`."""
        text = self._held + chunk
        cut = text.rfind("<")
        tail = text[cut + 1 :]
        if (
            cut < 0
            or len(tail) > MAX_PLACEHOLDER_CHARS - 2
            or not _PLACEHOLDER_CHARS.issuperset(tail)
        ):
            cut = len(text)
        self._held = text[cut:]
        return self._session._restore(text[:cut], self._unresolved)

    def finish(self) -> str:
        """The rest of the text, at the end of the stream."""
        text, self._held = self._held, ""
        restored = self._session._restore(text, self._unresolved)
        self._session._unresolved = tuple(self._unresolved)
        return restored
