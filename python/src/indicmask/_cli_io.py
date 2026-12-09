"""Reading and writing for the command-line tool.

Input is read in blocks of bytes and decoded as UTF-8 with `surrogateescape`,
so bytes that are not UTF-8 pass through unchanged and line endings stay as
they are. Output is encoded the same way. An output file is written to a
temporary file next to it and renamed at the end, so a failed run never leaves
a half-written file behind.
"""

from __future__ import annotations

import codecs
import contextlib
import os
import tempfile
from collections.abc import Iterator
from typing import BinaryIO

BLOCK_BYTES = 65_536
ENCODING = "utf-8"
ERRORS = "surrogateescape"


def decoded_blocks(stream: BinaryIO) -> Iterator[str]:
    """Text of `stream`, block by block."""
    decoder = codecs.getincrementaldecoder(ENCODING)(errors=ERRORS)
    while block := stream.read(BLOCK_BYTES):
        text = decoder.decode(block)
        if text:
            yield text
    tail = decoder.decode(b"", final=True)
    if tail:
        yield tail


def encode(text: str) -> bytes:
    return text.encode(ENCODING, ERRORS)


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
