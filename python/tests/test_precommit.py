"""The pre-commit hook blocks commits that add personal data, in a local sample repository."""

from __future__ import annotations

import hashlib
import hmac
import os
import subprocess
import sys
from pathlib import Path

import pytest
import smoke_test
import yaml  # type: ignore[import-untyped]
from helpers import REPO_ROOT

import indicmask

SECRET = "precommit-tests-secret-0123456789abcd"
SOURCE = "git+https://github.com/gurusharankumarram1/indicmask"


def _documented_config() -> dict[str, object]:
    """The `.pre-commit-config.yaml` example in docs/cli.md."""
    text = (REPO_ROOT / "docs" / "cli.md").read_text(encoding="utf-8")
    (block,) = smoke_test.extract_blocks(text, {"yaml"})
    config = yaml.safe_load(block)
    assert isinstance(config, dict)
    return config


def _hook() -> dict[str, object]:
    repos = _documented_config()["repos"]
    assert isinstance(repos, list)
    assert len(repos) == 1
    repo = repos[0]
    assert repo["repo"] == "local"
    hooks = repo["hooks"]
    assert len(hooks) == 1
    hook: dict[str, object] = hooks[0]
    return hook


def test_documented_hook_installs_the_tagged_python_package() -> None:
    hook = _hook()
    assert hook["id"] == "indicmask"
    assert hook["entry"] == "indicmask scan"
    assert hook["language"] == "python"
    assert hook["types"] == ["text"]
    version = indicmask.__version__
    package = f"indicmask @ {SOURCE}@v{version}#subdirectory=python"
    assert hook["additional_dependencies"] == [package]


def test_no_remote_hook_definition_without_an_installable_root() -> None:
    # Remote hooks need an installable root; the package lives in python/.
    assert not (REPO_ROOT / ".pre-commit-hooks.yaml").exists()
    assert not (REPO_ROOT / "pyproject.toml").exists()


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


@pytest.fixture
def sample(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "sample"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "tests@example.invalid")
    _git(repo, "config", "user.name", "Sample")
    _git(repo, "config", "commit.gpgsign", "false")
    # Runs the installed command offline instead of installing from the tag.
    hook = {k: v for k, v in _hook().items() if k != "additional_dependencies"}
    hook["language"] = "system"
    config = {"repos": [{"repo": "local", "hooks": [hook]}]}
    (repo / ".pre-commit-config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    (repo / "README.md").write_text("A sample project.\n", encoding="utf-8")
    scripts = str(Path(sys.executable).parent)
    env = {
        **os.environ,
        "PATH": scripts + os.pathsep + os.environ.get("PATH", ""),
        "PRE_COMMIT_HOME": str(tmp_path / "cache"),
    }
    env.pop("INDICMASK_SECRET", None)
    pre_commit = [sys.executable, "-m", "pre_commit"]
    subprocess.run([*pre_commit, "install"], cwd=repo, env=env, check=True, capture_output=True)
    return repo, env


def _commit(
    repo: Path, env: dict[str, str], name: str, content: str
) -> subprocess.CompletedProcess[str]:
    (repo / name).write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    return subprocess.run(
        ["git", "commit", "-q", "-m", f"add {name}"],
        cwd=repo, env=env, capture_output=True, text=True, check=False,
    )  # fmt: skip


def test_hook_blocks_personal_data_and_allows_clean_files(
    sample: tuple[Path, dict[str, str]],
) -> None:
    repo, env = sample
    clean = _commit(repo, env, "notes.txt", "Meeting at 10:30, room 4.\n")
    assert clean.returncode == 0, clean.stdout + clean.stderr
    blocked = _commit(repo, env, "customer.txt", "Customer PAN ABCPE1234F\n")
    output = blocked.stdout + blocked.stderr
    assert blocked.returncode != 0
    assert "customer.txt:1:14: PAN 1.00 XXXXXX234F" in output
    assert "ABCPE1234F" not in output
    assert "customer.txt" in _git(repo, "status", "--porcelain").stdout


def test_hook_respects_the_allowlist(sample: tuple[Path, dict[str, str]]) -> None:
    repo, env = sample
    digest = hmac.new(SECRET.encode(), b"hash:PAN:ABCPE1234F", hashlib.sha256).hexdigest()
    (repo / ".indicmask-allow").write_text(f"# test PAN\nPAN_{digest[:12]}\n", encoding="utf-8")
    env = {**env, "INDICMASK_SECRET": SECRET}
    allowed = _commit(repo, env, "fixture.txt", "Test PAN ABCPE1234F\n")
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
