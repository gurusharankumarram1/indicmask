"""Reading and writing for the command-line tool.

Input is read in blocks of bytes and decoded as UTF-8 with `surrogateescape`,
so bytes that are not UTF-8 pass through unchanged and line endings stay as
they are; `scan` also reads UTF-16 and UTF-32 text that starts with a byte
order mark. Output is encoded the same way; text that cannot be encoded so,
such as a file name with a lone surrogate, is written with backslash escapes.
An output file is written to a temporary file next to it and renamed at the
end, so a failed run never leaves a half-written file behind.
"""

from __future__ import annotations

import codecs
import contextlib
import os
import tempfile
import unicodedata
from collections.abc import Iterator
from typing import BinaryIO

BLOCK_BYTES = 65_536
ENCODING = "utf-8"
ERRORS = "surrogateescape"
_BYTE_ORDER_MARKS = (
    ((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE), "utf-32"),
    ((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE), "utf-16"),
)
_UNPRINTABLE = frozenset(("Cc", "Cf", "Cs", "Zl", "Zp"))


def text_encoding(start: bytes) -> str:
    """UTF-32 or UTF-16 when `start` begins with their byte order mark, else UTF-8."""
    for marks, encoding in _BYTE_ORDER_MARKS:
        if start.startswith(marks):
            return encoding
    return ENCODING


def decoded_blocks(stream: BinaryIO, detect_bom: bool = False) -> Iterator[str]:
    """Text of `stream`, block by block; UTF-16 and UTF-32 too when `detect_bom` is set."""
    block = stream.read(BLOCK_BYTES)
    encoding = text_encoding(block) if detect_bom else ENCODING
    decoder = codecs.getincrementaldecoder(encoding)(errors=ERRORS)
    while block:
        text = decoder.decode(block)
        if text:
            yield text
        block = stream.read(BLOCK_BYTES)
    tail = decoder.decode(b"", final=True)
    if tail:
        yield tail


def encode(text: str) -> bytes:
    try:
        return text.encode(ENCODING, ERRORS)
    except UnicodeEncodeError:
        return text.encode(ENCODING, "backslashreplace")


def printable(text: str) -> str:
    """`text` with control, format and separator characters escaped, for a terminal."""
    if text.isprintable():
        return text
    return "".join(
        ch.encode("unicode_escape", "backslashreplace").decode("ascii")
        if unicodedata.category(ch) in _UNPRINTABLE
        else ch
        for ch in text
    )


@contextlib.contextmanager
def output_file(path: str) -> Iterator[BinaryIO]:
    """A binary file that appears at `path` only when the block finishes without error."""
    folder = os.path.dirname(os.path.abspath(path))
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".indicmask-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            yield handle
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
