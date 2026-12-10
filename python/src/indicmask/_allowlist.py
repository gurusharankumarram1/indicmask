"""The allowlist: known values that `indicmask scan` does not report.

`.indicmask-allow` in the working directory holds one keyed hash per line,
exactly as the `hash` strategy writes it (`PAN_036445b427dc`), and `#`
comments. It never holds the values themselves. The key comes from
INDICMASK_SECRET, the same key that produced the hashes. A finding is allowed
when its own keyed hash equals a line; each comparison takes constant time.
"""

from __future__ import annotations

import hmac
import re
from collections.abc import Sequence
from pathlib import Path

from ._keys import Key
from .errors import ConfigurationError
from .masking import canonical, keyed_hash
from .spec import masking_data

ALLOWLIST_FILE = ".indicmask-allow"
_LINE = re.compile(f"[A-Z][A-Z0-9_]{{0,31}}_[0-9a-f]{{{masking_data().hash_hex_chars}}}")


class Allowlist:
    """Keyed hashes of allowed values."""

    __slots__ = ("_entries", "_key")

    def __init__(self, key: Key, entries: Sequence[str]) -> None:
        self._key = key
        self._entries = tuple(entries)

    def __repr__(self) -> str:
        return f"Allowlist(entries={len(self._entries)})"

    def __len__(self) -> int:
        return len(self._entries)

    def allows(self, entity: str, value: str, *, spoken: bool = False) -> bool:
        candidate = keyed_hash(self._key, entity, canonical(entity, value, spoken=spoken))
        matched = False
        for entry in self._entries:
            matched |= hmac.compare_digest(candidate, entry)
        return matched


def parse_allowlist(text: str, key: Key) -> Allowlist:
    """An allowlist from the file's text; a bad line raises without quoting it."""
    entries = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _LINE.fullmatch(line) is None:
            raise ConfigurationError(
                f"{ALLOWLIST_FILE} line {number} is not a keyed hash such as PAN_036445b427dc"
            )
        entries.append(line)
    return Allowlist(key, entries)


def allowlist_text(folder: Path) -> str | None:
    """The allowlist file's text in `folder`, or None when there is none."""
    path = folder / ALLOWLIST_FILE
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigurationError(f"{ALLOWLIST_FILE} is not UTF-8 text") from None
