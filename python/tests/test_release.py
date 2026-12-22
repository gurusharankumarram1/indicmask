"""Release workflow and tag validation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]
from helpers import REPO_ROOT

import indicmask


def workflow() -> dict[str, Any]:
    path = REPO_ROOT / ".github/workflows/release.yml"
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def test_release_publishes_only_prebuilt_artifacts() -> None:
    release = workflow()
    assert release["on"] == {"push": {"tags": ["v*"]}}
    assert release["permissions"] == {"contents": "read"}
    jobs = release["jobs"]
    steps = jobs["build"]["steps"]
    assert "id-token" not in jobs["build"].get("permissions", {})
    assert [s.get("run") for s in steps].count("make build") == 1
    assert any(s.get("run") == "make smoke" for s in steps)
    for target in ("pypi", "npm"):
        job = jobs[target]
        assert job["needs"] == "build"
        assert job["environment"] == "release"
        assert job["permissions"]["id-token"] == "write"
        assert any("download-artifact@" in s.get("uses", "") for s in job["steps"])
        assert "checkout@" not in str(job)
        assert "secrets." not in str(job)
    publish = jobs["pypi"]["steps"][-1]
    assert publish["uses"].startswith("pypa/gh-action-pypi-publish@")
    assert publish["with"]["attestations"] is True
    assert "npm publish" in jobs["npm"]["steps"][-1]["run"]
    assert "--provenance" in jobs["npm"]["steps"][-1]["run"]


@pytest.mark.parametrize("mismatch", ["none", "tag", "python", "npm"])
def test_release_tag_must_match_both_packages(tmp_path: Path, mismatch: str) -> None:
    version = indicmask.__version__
    other = "9.9.9"
    for relative, text in [
        (
            "python/src/indicmask/__init__.py",
            f'__version__ = "{other if mismatch == "python" else version}"',
        ),
        ("ts/package.json", json.dumps({"version": other if mismatch == "npm" else version})),
    ]:
        path = tmp_path / relative
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    tag = "v" + (other if mismatch == "tag" else version)
    steps = workflow()["jobs"]["build"]["steps"]
    guard = next(s for s in steps if s.get("name") == "Check release tag")
    assert guard["shell"] == "python"
    proc = subprocess.run(
        [sys.executable, "-c", guard["run"]],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_REF_NAME": tag},
        check=False,
    )
    assert proc.returncode == (0 if mismatch == "none" else 1)
