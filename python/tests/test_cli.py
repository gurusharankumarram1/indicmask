"""The command-line tool: commands, options, streams and exit codes."""

from __future__ import annotations

import io
import json
import random
from pathlib import Path
from typing import Any

import pytest

from indicmask import Analyzer, Masker, __version__, _cli_scan
from indicmask._cli_files import Target
from indicmask.cli import main

SECRET = "cli-tests-secret-key-0123456789abcdef"
PHONE_LINE = "mob 98765 43210\n"


class Run:
    def __init__(self, code: int, out: bytes, err: str) -> None:
        self.code, self.out, self.err = code, out, err

    @property
    def text(self) -> str:
        return self.out.decode("utf-8", "surrogateescape")

    def json(self) -> Any:
        return json.loads(self.out)


def run(*argv: str, stdin: bytes | str = b"") -> Run:
    data = stdin.encode() if isinstance(stdin, str) else stdin
    out, err = io.BytesIO(), io.StringIO()
    code = main(list(argv), stdin=io.BytesIO(data), stdout=out, stderr=err)
    return Run(code, out.getvalue(), err.getvalue())


def write(path: Path, content: str | bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


# --- scan -------------------------------------------------------------------------------


def test_scan_stdin_reports_findings_with_previews_and_exits_1() -> None:
    result = run("scan", stdin="hello\nmob 98765 43210 aur PAN ABCPE1234F\n")
    assert result.code == 1
    assert result.text == ("-:2:5: PHONE 1.00 XXXXX X3210\n-:2:25: PAN 1.00 XXXXXX234F\n")
    assert result.err == "indicmask: 2 findings in 1 input\n"


def test_scan_without_findings_exits_0() -> None:
    result = run("scan", "-", stdin="nothing to see\n")
    assert (result.code, result.text, result.err) == (0, "", "indicmask: 0 findings in 1 input\n")


def test_fail_on_limits_which_entities_fail() -> None:
    assert run("scan", "--fail-on", "PAN", stdin=PHONE_LINE).code == 0
    assert run("scan", "--fail-on", "PAN,PHONE", stdin=PHONE_LINE).code == 1
    report = run("scan", "--format", "json", "--fail-on", "PAN", stdin=PHONE_LINE).json()
    assert [f["fails"] for f in report["findings"]] == [False]


@pytest.mark.parametrize(
    ("value", "entity"),
    [("234123412346", "AADHAAR"), ("4012888888881881", "CARD")],
    ids=["aadhaar", "card"],
)
@pytest.mark.parametrize(("separator", "profile"), [("\n", "balanced"), (" | ", "paranoid")])
def test_neighboring_bank_field_does_not_bypass_fail_on(
    value: str, entity: str, separator: str, profile: str
) -> None:
    text = f"{value}{separator}Account number: 234123412347"
    result = run(
        "scan", "--profile", profile, "--format", "json", "--fail-on", entity, "-", stdin=text
    )
    assert result.code == 1
    assert [(f["entity"], f["fails"]) for f in result.json()["findings"]] == [
        (entity, True),
        ("BANK_ACCOUNT", False),
    ]
    assert value not in result.text


def test_entity_filters_profile_and_threshold() -> None:
    text = "mob 98765 43210, PAN ABCPE1234F, 9 8 7 6 5 4 3 2 1 0\n"
    assert run("scan", "--entities", "PAN", stdin=text).text.count("\n") == 1
    assert "PHONE" not in run("scan", "--exclude", "PHONE", stdin=text).text
    assert run("scan", "--profile", "strict", stdin=text).text.count("PHONE") == 1
    assert run("scan", "--profile", "balanced", stdin=text).text.count("PHONE") == 2
    assert run("scan", "--threshold", "1.0", stdin="98765 43210\n").code == 0


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["scan", "--entities", "PHONE,SSN"], "unknown entity 'SSN'"),
        (["scan", "--fail-on", "SSN"], "unknown entity 'SSN'"),
        (["scan", "--threshold", "2"], "threshold must be a number between 0 and 1"),
        (["scan", "--threshold", "abc"], "invalid float value"),
        (["scan", "--profile", "loose"], "invalid choice"),
        (["scan", "--format", "xml"], "invalid choice"),
        (["mask", "--strategy", "blur"], "invalid choice"),
        (["mask", "--per-entity", "PHONE"], "--per-entity needs ENTITY=STRATEGY"),
        (["mask", "--per-entity", "PHONE=blur"], "strategy must be one of"),
        (["mask", "--per-entity", "SSN=redact"], "unknown entity 'SSN'"),
        (["mask", "a.txt", "b.txt"], "unrecognized arguments"),
        ([], "a command is required"),
        (["frobnicate"], "invalid choice"),
    ],
)
def test_usage_errors_exit_2(argv: list[str], message: str) -> None:
    result = run(*argv, stdin=PHONE_LINE)
    assert result.code == 2
    assert message in result.err
    assert result.out == b""


def test_files_and_folders_with_lines_and_columns(tmp_path: Path) -> None:
    write(tmp_path / "a.txt", "line one\n  मेरा नंबर 98765 43210\r\n")
    write(tmp_path / "logs" / "b.log", "PAN ABCPE1234F\n")
    write(tmp_path / "logs" / "skip.bin", b"\x00PAN ABCPE1234F")
    result = run("scan", str(tmp_path))
    a, b = tmp_path / "a.txt", tmp_path / "logs" / "b.log"
    assert result.code == 1
    assert result.text == f"{a}:2:13: PHONE 1.00 XXXXX X3210\n{b}:1:5: PAN 1.00 XXXXXX234F\n"
    assert result.err == "indicmask: 2 findings in 2 inputs\n"


def test_unreadable_or_too_large_inputs_exit_3(tmp_path: Path) -> None:
    good = write(tmp_path / "good.txt", "PAN ABCPE1234F\n")
    result = run("scan", str(good), str(tmp_path / "missing.txt"))
    assert result.code == 3
    assert result.text.startswith(f"{good}:1:5: PAN")
    assert f"indicmask: {tmp_path / 'missing.txt'}: no such file or folder\n" in result.err
    big = tmp_path / "folder" / "big.log"
    write(big, b"x" * (10 * 1024 * 1024 + 1))
    result = run("scan", str(tmp_path / "folder"))
    assert result.code == 3
    assert "big.log: larger than 10 MiB; not scanned" in result.err


def test_max_file_size_changes_the_folder_limit(tmp_path: Path) -> None:
    write(tmp_path / "small.log", b"PAN ABCPE1234F\n" + b"x" * 1009)
    write(tmp_path / "large.log", b"PAN ABCPE1234F\n" + b"x" * 1010)
    result = run("scan", "--max-file-size", "1KiB", str(tmp_path))
    assert result.code == 3
    assert result.text.startswith(f"{tmp_path / 'small.log'}:1:5: PAN")
    assert "large.log: larger than 1 KiB; not scanned" in result.err
    assert run("scan", "--max-file-size", "1025", str(tmp_path)).code == 1
    big = write(tmp_path / "f" / "big.log", b"x" * (10 * 1024 * 1024 + 1))
    assert run("scan", "--max-file-size", "11MiB", str(big.parent)).code == 0


@pytest.mark.parametrize("value", ["0", "-1", "ten", "1.5MiB", "1 MiB", "1mb", "", "1TiB"])
def test_max_file_size_rejects_bad_values(value: str) -> None:
    result = run("scan", "--max-file-size", value, stdin="x")
    assert result.code == 2
    assert "--max-file-size" in result.err


def test_invalid_utf8_is_scanned_and_kept(tmp_path: Path) -> None:
    path = write(tmp_path / "x.log", b"\xc3\x28 junk mob 98765 43210\n")
    assert run("scan", str(path)).text == f"{path}:1:13: PHONE 1.00 XXXXX X3210\n"


def test_json_report() -> None:
    report = run("scan", "--format", "json", stdin="x\nPAN ABCPE1234F\n").json()
    assert report == {
        "tool": "indicmask",
        "version": __version__,
        "findings": [
            {
                "path": "-",
                "line": 2,
                "column": 5,
                "end_line": 2,
                "end_column": 15,
                "start": 6,
                "end": 16,
                "entity": "PAN",
                "score": 1.0,
                "recognizer_id": "pan.default",
                "reasons": ["recognizer:pan.default", "validator:pan_holder_type", "context:pan"],
                "preview": "XXXXXX234F",
                "fails": True,
            }
        ],
        "problems": [],
    }


def test_json_report_lists_problems(tmp_path: Path) -> None:
    report = run("scan", "--format", "json", str(tmp_path / "none")).json()
    assert report["problems"] == [
        {"path": str(tmp_path / "none"), "reason": "no such file or folder"}
    ]
    assert report["findings"] == []


# --- mask -------------------------------------------------------------------------------

MIXED = "Ravi: 98765 43210\r\nmail ravi@example.com\nPAN ABCPE1234F aur फिर 98765 43210\n"


def test_mask_stdin_to_stdout_redacts_by_default() -> None:
    result = run("mask", stdin=MIXED)
    assert result.code == 0
    assert result.text == "Ravi: [PHONE]\r\nmail [EMAIL]\nPAN [PAN] aur फिर [PHONE]\n"
    assert result.err == ""


@pytest.mark.parametrize("strategy", ["redact", "partial", "pseudonym", "hash", "fake"])
def test_mask_matches_the_library(strategy: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    secret = SECRET if strategy in ("hash", "fake") else None
    expected = Masker(Analyzer(), strategy=strategy, secret=secret).mask(MIXED).text  # type: ignore[arg-type]
    assert run("mask", "--strategy", strategy, stdin=MIXED).text == expected


def test_pseudonyms_are_consistent_across_the_whole_input() -> None:
    out = run("mask", "--strategy", "pseudonym", stdin=MIXED).text
    assert out.count("<PHONE_1>") == 2


def test_per_entity_strategies() -> None:
    out = run("mask", "--per-entity", "PHONE=partial,EMAIL=pseudonym", stdin=MIXED).text
    assert out == "Ravi: XXXXX X3210\r\nmail <EMAIL_1>\nPAN [PAN] aur फिर XXXXX X3210\n"


def test_keyed_strategies_need_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INDICMASK_SECRET", raising=False)
    result = run("mask", "--strategy", "hash", stdin=MIXED)
    assert result.code == 2
    assert "set INDICMASK_SECRET or pass --secret-env" in result.err
    monkeypatch.setenv("MY_KEY", SECRET)
    via_flag = run("mask", "--strategy", "hash", "--secret-env", "MY_KEY", stdin=MIXED)
    assert via_flag.code == 0
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    assert run("mask", "--strategy", "hash", stdin=MIXED).text == via_flag.text
    monkeypatch.setenv("MY_KEY", "short")
    short = run("mask", "--strategy", "fake", "--secret-env", "MY_KEY", stdin=MIXED)
    assert short.code == 2
    assert "at least 32 bytes" in short.err
    assert "short" not in short.err.replace("--secret-env", "")


def test_mask_file_to_out_file(tmp_path: Path) -> None:
    source = write(tmp_path / "in.log", b"\xffmob 98765 43210\r\n")
    target = tmp_path / "out" / "masked.log"
    target.parent.mkdir()
    result = run("mask", str(source), "--out", str(target))
    assert (result.code, result.out) == (0, b"")
    assert target.read_bytes() == b"\xffmob [PHONE]\r\n"
    assert sorted(p.name for p in target.parent.iterdir()) == ["masked.log"]


def test_mask_of_a_missing_file_exits_3_and_writes_nothing(tmp_path: Path) -> None:
    target = tmp_path / "masked.log"
    result = run("mask", str(tmp_path / "missing.log"), "--out", str(target))
    assert result.code == 3
    assert "missing.log: no such file or folder" in result.err
    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_mask_streams_long_input_exactly_like_the_library() -> None:
    rng = random.Random(7)  # noqa: S311 - reproducible test text, not security
    pieces = [
        "mob 98765 43210 ",
        "PAN ABCPE1234F ",
        "plain words here ",
        "\n",
        "x" * 50,
        "nau aath saat chhe paanch chaar teen do ek shunya ",
        "ravi@example.com ",
    ]
    text = "".join(rng.choice(pieces) for _ in range(12_000))
    assert len(text) > 200_000
    expected = Masker(Analyzer(), strategy="redact").mask(text).text
    assert run("mask", stdin=text).text == expected


# --- other commands ---------------------------------------------------------------------


def test_entities_and_version() -> None:
    entities = run("entities")
    assert entities.code == 0
    assert entities.text.splitlines() == Analyzer().supported_entities
    version = run("version")
    assert (version.code, version.text) == (0, f"indicmask {__version__}\n")


def test_help_exits_0() -> None:
    result = run("--help")
    assert result.code == 0
    assert "scan" in result.text
    assert "mask" in result.text


# --- regressions --------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["", ",", " , "])
def test_an_empty_fail_on_list_is_a_usage_error(value: str) -> None:
    result = run("scan", "--fail-on", value, stdin=PHONE_LINE)
    assert result.code == 2
    assert "--fail-on" in result.err


@pytest.mark.parametrize("encoding", ["utf-16", "utf-32"])
def test_files_with_a_byte_order_mark_are_decoded(tmp_path: Path, encoding: str) -> None:
    path = write(tmp_path / "data.csv", f"name\n{PHONE_LINE}".encode(encoding))
    result = run("scan", str(path))
    assert result.code == 1
    assert result.text == f"{path}:2:5: PHONE 1.00 XXXXX X3210\n"


def test_no_gitignore_scans_ignored_files(tmp_path: Path) -> None:
    write(tmp_path / "sub" / ".gitignore", "*\n")
    write(tmp_path / "sub" / "notes.txt", PHONE_LINE)
    assert run("scan", str(tmp_path)).code == 0
    assert run("scan", "--no-gitignore", str(tmp_path)).code == 1


def test_control_characters_in_names_are_escaped() -> None:
    result = run("scan", "missing\x1b]52;c;eA==\x07\r\nfake.txt")
    assert result.code == 3
    for raw in ("\x1b", "\r", "\x07"):
        assert raw not in result.err
    assert "missing\\x1b]52;c;eA==\\x07\\r\\nfake.txt" in result.err


def test_names_that_cannot_be_encoded_do_not_stop_the_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    targets = [Target(None, "bad\ud800")]
    monkeypatch.setattr(_cli_scan, "scan_targets", lambda *_a, **_k: iter(targets))
    for kind in ("text", "json"):
        result = run("scan", "--format", kind, stdin=PHONE_LINE)
        assert result.code == 1, kind
        assert b"\\ud800" in result.out, kind
    sarif = run("scan", "--format", "sarif", stdin=PHONE_LINE)
    location = sarif.json()["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == "bad%ED%A0%80"
