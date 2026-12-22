"""SARIF 2.1.0 and JSON reports, and the allowlist."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
from pathlib import Path
from typing import Any

import jsonschema  # type: ignore[import-untyped]
import pytest

from indicmask import Analyzer, ConfigurationError, __version__
from indicmask._allowlist import parse_allowlist
from indicmask._cli_report import artifact_uri
from indicmask._keys import Key
from indicmask.cli import main

SECRET = "cli-report-secret-key-0123456789abcd"


def run(*argv: str, stdin: str = "") -> tuple[int, bytes, str]:
    out, err = io.BytesIO(), io.StringIO()
    code = main(list(argv), stdin=io.BytesIO(stdin.encode()), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def _text(minimum: int = 0) -> dict[str, Any]:
    return {"type": "string", "minLength": minimum}


MESSAGE = {"type": "object", "required": ["text"], "properties": {"text": _text(1)}}
POSITIVE = {"type": "integer", "minimum": 1}
# The parts of the SARIF 2.1.0 log format that indicmask writes, with the
# required properties and value constraints the format defines for them.
SARIF_SUBSET: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["version", "runs"],
    "properties": {
        "$schema": {"type": "string", "format": "uri"},
        "version": {"const": "2.1.0"},
        "runs": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["tool"],
                "properties": {
                    "tool": {
                        "type": "object",
                        "required": ["driver"],
                        "properties": {
                            "driver": {
                                "type": "object",
                                "required": ["name"],
                                "properties": {
                                    "name": _text(1),
                                    "version": _text(1),
                                    "rules": {
                                        "type": "array",
                                        "items": {
                                            "type": "object",
                                            "required": ["id"],
                                            "properties": {
                                                "id": _text(1),
                                                "name": _text(1),
                                                "shortDescription": MESSAGE,
                                            },
                                        },
                                    },
                                },
                            }
                        },
                    },
                    "columnKind": {"enum": ["utf16CodeUnits", "unicodeCodePoints"]},
                    "results": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["message"],
                            "properties": {
                                "ruleId": _text(1),
                                "ruleIndex": {"type": "integer", "minimum": -1},
                                "level": {"enum": ["none", "note", "warning", "error"]},
                                "message": MESSAGE,
                                "locations": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "physicalLocation": {
                                                "type": "object",
                                                "properties": {
                                                    "artifactLocation": {
                                                        "type": "object",
                                                        "properties": {"uri": {"type": "string"}},
                                                    },
                                                    "region": {
                                                        "type": "object",
                                                        "properties": {
                                                            "startLine": POSITIVE,
                                                            "startColumn": POSITIVE,
                                                            "endLine": POSITIVE,
                                                            "endColumn": POSITIVE,
                                                        },
                                                    },
                                                },
                                            }
                                        },
                                    },
                                },
                            },
                        },
                    },
                    "invocations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["executionSuccessful"],
                            "properties": {
                                "executionSuccessful": {"type": "boolean"},
                                "toolExecutionNotifications": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "required": ["message"],
                                        "properties": {
                                            "level": {"enum": ["none", "note", "warning", "error"]},
                                            "message": MESSAGE,
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    },
}


def test_sarif_report_is_valid_and_complete(tmp_path: Path) -> None:
    (tmp_path / "a b.log").write_bytes(b"x\nmob 98765 43210, PAN ABCPE1234F\n")
    code, out, _ = run("scan", "--format", "sarif", "--fail-on", "PAN", str(tmp_path / "a b.log"),
                       str(tmp_path / "missing"))  # fmt: skip
    assert code == 3
    log = json.loads(out)
    jsonschema.Draft202012Validator.check_schema(SARIF_SUBSET)
    jsonschema.Draft202012Validator(SARIF_SUBSET).validate(log)
    sarif_run = log["runs"][0]
    driver = sarif_run["tool"]["driver"]
    assert (driver["name"], driver["version"]) == ("indicmask", __version__)
    assert [rule["id"] for rule in driver["rules"]] == Analyzer().supported_entities
    assert sarif_run["columnKind"] == "unicodeCodePoints"
    phone, pan = sarif_run["results"]
    assert phone["ruleId"] == "PHONE"
    assert driver["rules"][phone["ruleIndex"]]["id"] == "PHONE"
    assert (phone["level"], pan["level"]) == ("warning", "error")
    assert phone["message"]["text"] == "PHONE (score 1.00): XXXXX X3210"
    location = phone["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == (tmp_path / "a b.log").as_uri()
    assert location["region"] == {"startLine": 2, "startColumn": 5, "endLine": 2,
                                  "endColumn": 16}  # fmt: skip
    invocation = sarif_run["invocations"][0]
    assert invocation["executionSuccessful"] is False
    assert invocation["toolExecutionNotifications"][0]["message"]["text"].endswith(
        "missing: no such file or folder"
    )


def test_sarif_rules_explain_each_entity_without_input_values() -> None:
    _, out, _ = run("scan", "--format", "sarif", stdin="PAN ABCPE1234F")
    _, clean, _ = run("scan", "--format", "sarif", stdin="")
    rules = json.loads(out)["runs"][0]["tool"]["driver"]["rules"]
    assert rules == json.loads(clean)["runs"][0]["tool"]["driver"]["rules"]
    assert b"ABCPE1234F" not in out
    for rule in rules:
        description = rule["fullDescription"]["text"]
        assert description != rule["shortDescription"]["text"]
        assert description in rule["help"]["text"]
        assert description in rule["help"]["markdown"]
        assert "synthetic" in rule["help"]["text"]
    by_id = {rule["id"]: rule["fullDescription"]["text"] for rule in rules}
    assert "cue" in by_id["NAME"]
    assert "context" in by_id["VOTER_ID"]
    assert "Luhn" in by_id["CARD"]


def test_sarif_without_findings() -> None:
    code, out, _ = run("scan", "--format", "sarif", stdin="nothing here")
    log = json.loads(out)
    jsonschema.Draft202012Validator(SARIF_SUBSET).validate(log)
    assert code == 0
    assert log["runs"][0]["results"] == []
    assert log["runs"][0]["invocations"][0]["executionSuccessful"] is True


def test_artifact_uris() -> None:
    assert artifact_uri("-") == "stdin"
    assert artifact_uri("logs/app 1.log") == "logs/app%201.log"
    assert artifact_uri("logs\\app.log").endswith("app.log")


# --- allowlist ----------------------------------------------------------------------------


def _hash(entity: str, canonical: str) -> str:
    digest = hmac.new(SECRET.encode(), f"hash:{entity}:{canonical}".encode(), hashlib.sha256)
    return f"{entity}_{digest.hexdigest()[:12]}"


def test_allowlisted_values_are_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    allowed = _hash("PAN", "ABCPE1234F")
    (tmp_path / ".indicmask-allow").write_text(f"# test values\n\n{allowed}\n", encoding="utf-8")
    code, out, _ = run("scan", stdin="PAN abcpe1234f aur mob 98765 43210\n")
    assert code == 1
    assert out.decode().splitlines() == ["-:1:24: PHONE 1.00 XXXXX X3210"]
    assert run("scan", stdin="PAN ABCPE1234F\n")[0] == 0


def test_the_hash_strategy_writes_allowlist_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    _, out, _ = run("mask", "--strategy", "hash", stdin="PAN ABCPE1234F")
    assert out.decode() == f"PAN {_hash('PAN', 'ABCPE1234F')}"


def test_allowlist_needs_a_key_and_valid_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("INDICMASK_SECRET", raising=False)
    (tmp_path / ".indicmask-allow").write_text("ABCPE1234F\n", encoding="utf-8")
    code, _, err = run("scan", stdin="x")
    assert code == 2
    assert err == "indicmask: error: .indicmask-allow needs the key in INDICMASK_SECRET\n"
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    code, _, err = run("scan", stdin="x")
    assert code == 2
    assert "line 1 is not a keyed hash" in err
    assert "ABCPE1234F" not in err


def test_an_allowlist_with_a_byte_order_mark_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    allowed = _hash("PAN", "ABCPE1234F")
    (tmp_path / ".indicmask-allow").write_text(f"{allowed}\n", encoding="utf-8-sig")
    assert run("scan", stdin="PAN ABCPE1234F\n")[0] == 0


def test_an_allowlist_that_is_not_utf8_is_a_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INDICMASK_SECRET", SECRET)
    (tmp_path / ".indicmask-allow").write_bytes(b"PAN_\xff\xfe\n")
    code, _, err = run("scan", stdin="x")
    assert code == 2
    assert err == "indicmask: error: .indicmask-allow is not UTF-8 text\n"


def test_scan_reads_the_allowlist_key_from_secret_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("INDICMASK_SECRET", raising=False)
    monkeypatch.delenv("TEAM_KEY", raising=False)
    (tmp_path / ".indicmask-allow").write_text(_hash("PAN", "ABCPE1234F") + "\n", encoding="utf-8")
    code, _, err = run("scan", "--secret-env", "TEAM_KEY", stdin="PAN ABCPE1234F\n")
    assert code == 2
    assert err == "indicmask: error: .indicmask-allow needs the key in TEAM_KEY\n"
    monkeypatch.setenv("TEAM_KEY", SECRET)
    assert run("scan", "--secret-env", "TEAM_KEY", stdin="PAN ABCPE1234F\n")[0] == 0
    monkeypatch.setenv("INDICMASK_SECRET", "another-secret-key-0123456789abcdef")
    assert run("scan", stdin="PAN ABCPE1234F\n")[0] == 1


def test_allowlist_parsing() -> None:
    key = Key(SECRET.encode())
    allowlist = parse_allowlist(f"  {_hash('PHONE', '9876543210')}  \r\n# note\n", key)
    assert len(allowlist) == 1
    assert repr(allowlist) == "Allowlist(entries=1)"
    assert allowlist.allows("PHONE", "+91 98765 43210")
    assert allowlist.allows("PHONE", "nau aath saat chhe paanch chaar teen do ek shunya",
                            spoken=True)  # fmt: skip
    assert not allowlist.allows("PHONE", "91234 56789")
    assert not allowlist.allows("AADHAAR", "9876543210")
    with pytest.raises(ConfigurationError, match="line 2"):
        parse_allowlist("# ok\nPAN_0123\n", key)
