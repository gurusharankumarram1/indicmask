"""The TypeScript parity cases are generated from this engine and must be current.

The file must be deterministic: regenerating it gives no diff unless behaviour
changed. Hash randomization changes the order of set iteration between
processes, so the generator runs under two different hash seeds.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import gen_parity
from helpers import REPO_ROOT


def test_parity_cases_are_up_to_date() -> None:
    assert gen_parity.main(["--check"]) == 0, "run: python scripts/gen_parity.py"


def test_generation_is_identical_under_any_hash_seed() -> None:
    script = REPO_ROOT / "scripts" / "gen_parity.py"
    for seed in ("1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run(
            [sys.executable, str(script), "--check"],
            env=env, capture_output=True, text=True, check=False,
        )  # fmt: skip
        assert done.returncode == 0, done.stdout + done.stderr


def test_the_file_has_one_stable_json_line_per_case() -> None:
    text = gen_parity.PARITY_FILE.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert "\r" not in text
    lines = text.splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids[0] == "meta"
    assert len(ids) == len(set(ids))
    assert all(line == json.dumps(json.loads(line), ensure_ascii=False) for line in lines)
    assert gen_parity.render() == text
