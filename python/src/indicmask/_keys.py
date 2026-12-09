"""Secret keys, keyed hashes and the byte stream that fake values are drawn from.

The `hash` and `fake` strategies use HMAC-SHA256 with a secret key, so their
outputs cannot be recomputed by someone who only knows the possible values
(the space of phone numbers is small enough to try them all). Both engines
derive everything from the same messages, which makes their outputs equal for
the same key:

- hash: HMAC(key, "hash:" + ENTITY + ":" + canonical value)
- fake: the blocks HMAC(key, "fake:" + ENTITY + ":" + canonical value + ":" + n)
  for n = 0, 1, 2, ... form a byte stream. A choice among k options takes the
  next byte b, skips it when b >= 256 - 256 % k (so every option is equally
  likely), and otherwise picks option b % k.

Messages are UTF-8 encoded. A key is never part of a repr, an error or a
pickle.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from collections.abc import Sequence
from typing import NoReturn, TypeVar

from .errors import ConfigurationError

KEY_ENV = "INDICMASK_SECRET"
FROM_ENV = "env"  # this value of `secret` means: read the key from KEY_ENV
MIN_KEY_BYTES = 32
T = TypeVar("T")


class Key:
    """A secret key for HMAC-SHA256."""

    __slots__ = ("_secret", "random")

    def __init__(self, secret: bytes, *, random: bool = False) -> None:
        self._secret = secret
        self.random = random  # True for the per-process key used when none was given

    def __repr__(self) -> str:
        return "Key(<hidden>)"

    def __reduce__(self) -> NoReturn:
        raise TypeError("secret keys cannot be pickled")

    def digest(self, message: str) -> bytes:
        return hmac.new(self._secret, message.encode("utf-8"), hashlib.sha256).digest()


_PROCESS_KEY = Key(os.urandom(MIN_KEY_BYTES), random=True)


def resolve_secret(secret: object) -> Key:
    """A Key from str or bytes, from INDICMASK_SECRET for "env", or the process key for None."""
    if secret is None:
        return _PROCESS_KEY
    if secret == FROM_ENV:
        from_env = os.environ.get(KEY_ENV)
        if not from_env:
            raise ConfigurationError(f"secret='env' needs the {KEY_ENV} environment variable")
        secret = from_env
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    if not isinstance(secret, bytes):
        raise ConfigurationError("secret must be str, bytes, 'env' or None")
    if len(secret) < MIN_KEY_BYTES:
        raise ConfigurationError(f"secret must be at least {MIN_KEY_BYTES} bytes long")
    return Key(secret)


class ByteStream:
    """Deterministic bytes for one value: HMAC blocks of a label and a counter."""

    __slots__ = ("_block", "_buffer", "_key", "_label", "_pos")

    def __init__(self, key: Key, label: str) -> None:
        self._key, self._label = key, label
        self._block, self._buffer, self._pos = 0, b"", 0

    def byte(self) -> int:
        if self._pos == len(self._buffer):
            self._buffer = self._key.digest(f"{self._label}:{self._block}")
            self._block += 1
            self._pos = 0
        value = self._buffer[self._pos]
        self._pos += 1
        return value

    def below(self, count: int) -> int:
        """A number from 0 to count - 1, each equally likely (count at most 256)."""
        if not 1 <= count <= 256:
            raise ValueError("count must be between 1 and 256")
        limit = 256 - 256 % count
        while True:
            value = self.byte()
            if value < limit:
                return value % count

    def choice(self, options: Sequence[T]) -> T:
        return options[self.below(len(options))]
