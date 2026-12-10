"""Which files `indicmask scan` reads.

Named files are read as given, whatever their size or content. Folders are
walked in sorted order and skip:

- `.git` folders, and paths excluded by `.gitignore` files inside the scanned
  folder (nested files apply below their own folder; a later rule wins;
  `!` re-includes; a trailing `/` matches folders only; a pattern with a
  slash is anchored to its folder; `*`, `?`, `[...]` and `**` work as in git),
  unless the caller turns `.gitignore` files off; a `.gitignore` that is a
  link, or larger than MAX_IGNORE_BYTES, is not read;
- binary files: a NUL byte in the first 8 KB, unless the file starts with a
  UTF-16 or UTF-32 byte order mark;
- files larger than the size limit (MAX_FILE_BYTES unless the caller gives
  another), which are reported as problems so that a scan never claims to
  have checked them.

Symbolic links and Windows junctions are not followed.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

from ._cli_io import ENCODING, text_encoding

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_IGNORE_BYTES = 1024 * 1024
REPARSE_SYMLINK = 0xA000000C
REPARSE_MOUNT_POINT = 0xA0000003
_LINK_TAGS = frozenset((REPARSE_SYMLINK, REPARSE_MOUNT_POINT))
_UNITS = {"GiB": 1024**3, "MiB": 1024**2, "KiB": 1024, "": 1}
BINARY_PROBE = 8192
STDIN = "-"


@dataclass(frozen=True)
class Target:
    """An input to scan: a file path, or None for standard input."""

    path: str | None
    display: str


@dataclass(frozen=True)
class Problem:
    """An input that could not be scanned, and why (never its content)."""

    path: str | None
    display: str
    reason: str


@dataclass(frozen=True)
class _Rule:
    base: tuple[str, ...]
    parts: tuple[str, ...]
    negate: bool
    dir_only: bool
    anchored: bool


def _match(pattern: Sequence[str], path: Sequence[str]) -> bool:
    @cache
    def matches(p: int, s: int) -> bool:
        if p == len(pattern):
            return s == len(path)
        if pattern[p] == "**":
            if p + 1 == len(pattern):
                return s < len(path)
            return any(matches(p + 1, k) for k in range(s, len(path) + 1))
        return s < len(path) and fnmatchcase(path[s], pattern[p]) and matches(p + 1, s + 1)

    return matches(0, 0)


def _rule(base: tuple[str, ...], line: str) -> _Rule | None:
    line = line.rstrip(" ").rstrip("\r")
    if not line or line.startswith("#"):
        return None
    negate = line.startswith("!")
    if negate:
        line = line[1:]
    if line.startswith(("\\#", "\\!")):
        line = line[1:]
    dir_only = line.endswith("/")
    line = line.rstrip("/")
    anchored = "/" in line
    parts = tuple(part for part in line.split("/") if part)
    return _Rule(base, parts, negate, dir_only, anchored) if parts else None


@dataclass
class IgnoreRules:
    """The .gitignore rules seen so far, in order."""

    rules: list[_Rule] = field(default_factory=list)

    def add(self, base: str, lines: Sequence[str]) -> None:
        """Add the lines of the .gitignore file in folder `base` (relative, '/'-separated)."""
        prefix = tuple(part for part in base.split("/") if part)
        self.rules += [rule for line in lines if (rule := _rule(prefix, line)) is not None]

    def ignored(self, path: str, is_dir: bool) -> bool:
        """Whether `path` (relative, '/'-separated) is excluded."""
        parts = tuple(path.split("/"))
        result = False
        for rule in self.rules:
            if rule.dir_only and not is_dir:
                continue
            if parts[: len(rule.base)] != rule.base:
                continue
            rest = parts[len(rule.base) :]
            if not rest:
                continue
            hit = _match(rule.parts, rest) if rule.anchored else _match(rule.parts, rest[-1:])
            if hit:
                result = not rule.negate
        return result


def is_binary(path: str | Path) -> bool:
    """Whether a file holds a NUL byte in its first BINARY_PROBE bytes and is not UTF-16 or -32."""
    with open(path, "rb") as handle:
        start = handle.read(BINARY_PROBE)
    return b"\x00" in start and text_encoding(start) == ENCODING


def entry_kind(entry: os.DirEntry[str]) -> str | None:
    """'dir' or 'file' for a folder entry to walk; None for links, junctions and other kinds."""
    try:
        if entry.is_symlink():
            return None
        if getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) in _LINK_TAGS:
            return None
        if entry.is_dir(follow_symlinks=False):
            return "dir"
        return "file" if entry.is_file(follow_symlinks=False) else None
    except OSError:
        return None


def _read_rules(folder: Path) -> list[str]:
    path = folder / ".gitignore"
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_IGNORE_BYTES:
            return []
        return path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return []


def parse_size(text: str) -> int:
    """Bytes for `123`, `512KiB`, `10MiB` or `1GiB`; raises ValueError otherwise."""
    unit = next((unit for unit in _UNITS if unit and text.endswith(unit)), "")
    number = text.removesuffix(unit) if unit else text
    if not (number.isascii() and number.isdigit()) or int(number) < 1:
        raise ValueError("expected a positive whole number of bytes, KiB, MiB or GiB")
    return int(number) * _UNITS[unit]


def size_text(size: int) -> str:
    """`size` in the largest binary unit that divides it, else in bytes."""
    for unit, factor in _UNITS.items():
        if unit and size % factor == 0:
            return f"{size // factor} {unit}"
    return f"{size} byte{'' if size == 1 else 's'}"


def _walk(
    root: Path, display: str, max_bytes: int, use_gitignore: bool
) -> Iterator[Target | Problem]:
    rules = IgnoreRules()
    stack: list[tuple[Path, str]] = [(root, "")]
    while stack:
        folder, relative = stack.pop()
        if use_gitignore:
            rules.add(relative, _read_rules(folder))
        try:
            entries = sorted(os.scandir(folder), key=lambda entry: entry.name)
        except OSError:
            yield Problem(str(folder), os.path.join(display, relative), "folder cannot be read")
            continue
        folders: list[tuple[Path, str]] = []
        for entry in entries:
            path = f"{relative}/{entry.name}" if relative else entry.name
            shown = os.path.join(display, *path.split("/"))
            kind = entry_kind(entry)
            if kind == "dir":
                if entry.name != ".git" and not rules.ignored(path, True):
                    folders.append((Path(entry.path), path))
            elif kind == "file" and not rules.ignored(path, False):
                yield from _file(entry.path, shown, max_bytes)
        stack += reversed(folders)


def _file(path: str, shown: str, max_bytes: int) -> Iterator[Target | Problem]:
    try:
        if os.path.getsize(path) > max_bytes:
            yield Problem(path, shown, f"larger than {size_text(max_bytes)}; not scanned")
            return
        if is_binary(path):
            return
    except OSError:
        yield Problem(path, shown, "cannot be read")
        return
    yield Target(path, shown)


def scan_targets(
    paths: Sequence[str], max_bytes: int = MAX_FILE_BYTES, use_gitignore: bool = True
) -> Iterator[Target | Problem]:
    """The inputs to scan for the given command-line paths; none or '-' means stdin.

    Files found in folders that are larger than `max_bytes` are problems.
    """
    if not paths:
        yield Target(None, STDIN)
        return
    for given in paths:
        if given == STDIN:
            yield Target(None, STDIN)
        elif os.path.isdir(given):
            yield from _walk(Path(given), given, max_bytes, use_gitignore)
        elif os.path.isfile(given):
            yield Target(given, given)
        else:
            yield Problem(given, given, "no such file or folder")
