"""Finding the files to scan: .gitignore rules, binary files and the size limit."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import best_seconds

from indicmask._cli_files import (
    MAX_FILE_BYTES,
    MAX_IGNORE_BYTES,
    REPARSE_MOUNT_POINT,
    REPARSE_SYMLINK,
    IgnoreRules,
    Problem,
    entry_kind,
    is_binary,
    parse_size,
    scan_targets,
    size_text,
)


def write(root: Path, relative: str, content: str | bytes = "x\n") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_bytes(content.encode())
    return path


def found(root: Path) -> list[str]:
    targets = [t for t in scan_targets([str(root)]) if not isinstance(t, Problem)]
    return sorted(Path(t.path).relative_to(root).as_posix() for t in targets if t.path)


@pytest.mark.parametrize(
    ("pattern", "path", "is_dir", "ignored"),
    [
        ("*.log", "app.log", False, True),
        ("*.log", "logs/app.log", False, True),
        ("*.log", "app.txt", False, False),
        ("/build", "build", True, True),
        ("/build", "src/build", True, False),
        ("build/", "build", True, True),
        ("build/", "build", False, False),  # dir-only pattern, file path
        ("docs/*.md", "docs/a.md", False, True),
        ("docs/*.md", "docs/sub/a.md", False, False),
        ("docs/*.md", "x/docs/a.md", False, False),  # a slash anchors the pattern
        ("**/tmp", "a/b/tmp", True, True),
        ("**/tmp", "tmp", True, True),
        ("a/**/z", "a/z", False, True),
        ("a/**/z", "a/b/c/z", False, True),
        ("a/**", "a/b/c", False, True),
        ("a/**", "a", True, False),
        ("secret?.txt", "secret1.txt", False, True),
        ("secret?.txt", "secret10.txt", False, False),
        ("[ab].txt", "b.txt", False, True),
        ("[ab].txt", "c.txt", False, False),
        ("# comment", "# comment", False, False),
        ("", "anything", False, False),
        ("\\#hash", "#hash", False, True),
        ("name   ", "name", False, True),  # trailing spaces are ignored
    ],
)
def test_single_patterns(pattern: str, path: str, is_dir: bool, ignored: bool) -> None:
    rules = IgnoreRules()
    rules.add("", pattern.split("\n"))
    assert rules.ignored(path, is_dir) is ignored


def test_later_rules_win_and_negation_reincludes() -> None:
    rules = IgnoreRules()
    rules.add("", ["*.log", "!keep.log", "!\\!bang.log"])
    assert rules.ignored("a.log", False)
    assert not rules.ignored("keep.log", False)
    assert not rules.ignored("sub/keep.log", False)
    rules.add("", ["keep.log"])
    assert rules.ignored("keep.log", False)


def test_nested_gitignore_files_apply_below_their_folder(tmp_path: Path) -> None:
    write(tmp_path, ".gitignore", "*.tmp\nbuild/\n")
    write(tmp_path, "a.txt")
    write(tmp_path, "a.tmp")
    write(tmp_path, "build/out.txt")
    write(tmp_path, "src/.gitignore", "/local.txt\n!keep.tmp\n")
    write(tmp_path, "src/local.txt")
    write(tmp_path, "src/keep.tmp")
    write(tmp_path, "src/deeper/local.txt")
    write(tmp_path, "other/local.txt")
    write(tmp_path, ".git/config", "secret")
    assert found(tmp_path) == [
        ".gitignore",
        "a.txt",
        "other/local.txt",
        "src/.gitignore",
        "src/deeper/local.txt",
        "src/keep.tmp",
    ]


def test_binary_files_are_skipped(tmp_path: Path) -> None:
    write(tmp_path, "text.txt", "mob 98765 43210\n")
    write(tmp_path, "image.png", b"\x89PNG\r\n\x1a\n\x00\x00binary")
    write(tmp_path, "late.bin", b"a" * 9000 + b"\x00")  # NUL after the probe: text
    assert found(tmp_path) == ["late.bin", "text.txt"]
    assert is_binary(tmp_path / "image.png")
    assert not is_binary(tmp_path / "text.txt")


def test_large_files_found_in_folders_are_problems(tmp_path: Path) -> None:
    write(tmp_path, "big.log", b"a" * (MAX_FILE_BYTES + 1))
    write(tmp_path, "ok.log", b"a" * MAX_FILE_BYTES)
    targets = list(scan_targets([str(tmp_path)]))
    problems = [t for t in targets if isinstance(t, Problem)]
    assert [Path(p.path or "").name for p in problems] == ["big.log"]
    assert problems[0].reason == "larger than 10 MiB; not scanned"
    assert [Path(t.path or "").name for t in targets if not isinstance(t, Problem)] == ["ok.log"]


def test_the_folder_size_limit_can_be_changed(tmp_path: Path) -> None:
    write(tmp_path, "a.log", b"a" * 2048)
    write(tmp_path, "b.log", b"a" * 2049)
    targets = list(scan_targets([str(tmp_path)], max_bytes=2048))
    assert [type(t).__name__ for t in targets] == ["Target", "Problem"]
    assert isinstance(targets[1], Problem)
    assert targets[1].reason == "larger than 2 KiB; not scanned"


@pytest.mark.parametrize(
    ("text", "size"),
    [("1", 1), ("2048", 2048), ("1KiB", 1024), ("10MiB", 10 * 1024**2), ("2GiB", 2 * 1024**3)],
)
def test_parse_size(text: str, size: int) -> None:
    assert parse_size(text) == size


@pytest.mark.parametrize(
    "text", ["0", "0KiB", "-5", "1.5MiB", "1 MiB", "1mb", "MiB", "", "1TiB", "١"]
)
def test_parse_size_rejects(text: str) -> None:
    with pytest.raises(ValueError, match="positive whole number"):
        parse_size(text)


@pytest.mark.parametrize(
    ("size", "text"),
    [(1, "1 byte"), (1000, "1000 bytes"), (1024, "1 KiB"), (1536, "1536 bytes"),
     (10 * 1024**2, "10 MiB"), (1024**3, "1 GiB")],
)  # fmt: skip
def test_size_text(size: int, text: str) -> None:
    assert size_text(size) == text


def test_named_files_have_no_size_limit_and_are_read_as_given(tmp_path: Path) -> None:
    big = write(tmp_path, "big.log", b"a" * (MAX_FILE_BYTES + 1))
    image = write(tmp_path, "data.bin", b"\x00\x01")
    targets = list(scan_targets([str(big), str(image)]))
    assert [t.display for t in targets] == [str(big), str(image)]
    assert not any(isinstance(t, Problem) for t in targets)


def test_missing_paths_and_stdin(tmp_path: Path) -> None:
    targets = list(scan_targets([str(tmp_path / "nope.txt"), "-"]))
    assert isinstance(targets[0], Problem)
    assert targets[0].reason == "no such file or folder"
    assert targets[1].path is None
    assert targets[1].display == "-"
    assert [t.display for t in scan_targets([])] == ["-"]


def test_gitignore_outside_the_scanned_folder_is_not_read(tmp_path: Path) -> None:
    write(tmp_path, ".gitignore", "*.txt\n")
    write(tmp_path, "sub/a.txt")
    targets = list(scan_targets([str(tmp_path / "sub")]))
    assert [Path(t.path or "").name for t in targets] == ["a.txt"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-8-sig"])
def test_text_with_a_byte_order_mark_is_not_binary(tmp_path: Path, encoding: str) -> None:
    text = "mob 98765 43210\n".encode(encoding)
    if encoding in ("utf-16-le", "utf-16-be"):
        text = "﻿mob 98765 43210\n".encode(encoding)
    write(tmp_path, "notes.txt", text)
    assert not is_binary(tmp_path / "notes.txt")
    assert found(tmp_path) == ["notes.txt"]


class _Entry:
    """A stand-in for os.DirEntry: what kind of entry it is, without touching the disk."""

    def __init__(self, kind: str, link: bool = False, tag: int = 0) -> None:
        self.kind, self.link, self.tag = kind, link, tag

    def is_symlink(self) -> bool:
        return self.link

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return self.kind == "dir" and (follow_symlinks or not self.link)

    def is_file(self, follow_symlinks: bool = True) -> bool:
        return self.kind == "file" and (follow_symlinks or not self.link)

    def stat(self, follow_symlinks: bool = True) -> object:
        return SimpleNamespace(st_reparse_tag=self.tag)


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        (_Entry("dir"), "dir"),
        (_Entry("file"), "file"),
        (_Entry("dir", link=True), None),
        (_Entry("file", link=True), None),
        (_Entry("dir", tag=REPARSE_MOUNT_POINT), None),
        (_Entry("dir", tag=REPARSE_SYMLINK), None),
        (_Entry("other"), None),
    ],
)
def test_links_junctions_and_special_files_are_not_walked(entry: _Entry, kind: str | None) -> None:
    assert entry_kind(entry) == kind  # type: ignore[arg-type]


def test_a_linked_folder_outside_the_tree_is_not_scanned(tmp_path: Path) -> None:
    outside = write(tmp_path, "outside/secret.txt", "PAN ABCPE1234F\n").parent
    root = write(tmp_path, "root/notes.txt").parent
    link = root / "linked"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True,
                       capture_output=True)  # fmt: skip
    else:
        link.symlink_to(outside, target_is_directory=True)
    assert found(root) == ["notes.txt"]


def test_gitignore_rules_can_be_turned_off(tmp_path: Path) -> None:
    write(tmp_path, "sub/.gitignore", "*\n")
    write(tmp_path, "sub/notes.txt", "PAN ABCPE1234F\n")
    assert found(tmp_path) == []
    targets = scan_targets([str(tmp_path)], use_gitignore=False)
    shown = sorted(Path(t.path).relative_to(tmp_path).as_posix() for t in targets if t.path)
    assert shown == ["sub/.gitignore", "sub/notes.txt"]


def test_an_oversized_gitignore_is_not_read(tmp_path: Path) -> None:
    write(tmp_path, ".gitignore", "*.txt\n" + "#" * MAX_IGNORE_BYTES)
    write(tmp_path, "notes.txt")
    assert "notes.txt" in found(tmp_path)


def test_double_star_patterns_take_polynomial_time() -> None:
    rules = IgnoreRules()
    rules.add("", ["/".join(["**"] * 12) + "/x"])
    path = "/".join(["d"] * 18) + "/y"
    assert best_seconds(lambda: rules.ignored(path, False)) < 0.5
