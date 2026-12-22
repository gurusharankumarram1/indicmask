"""Repository hygiene: pins, licences, project documents and configuration."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]
from helpers import PYTHON_DIR, REPO_ROOT, TS_DIR, committable_files, read_text_or_none

import indicmask

REPO = "https://github.com/gurusharankumarram1/indicmask"
DOCS_URL = "https://gurusharankumarram1.github.io/indicmask/"

ALLOWED_PY_DEV = {
    "pytest", "pytest-cov", "hypothesis", "ruff", "mypy",
    "bandit", "pip-audit", "regexploit", "jsonschema", "hatchling", "editables", "build",
    "pre-commit", "mkdocs", "mkdocs-material",
}  # fmt: skip
ALLOWED_TS_DEV = {
    "typescript", "vitest", "@vitest/coverage-v8", "fast-check", "eslint",
    "typescript-eslint", "prettier", "tsup", "@types/node",
}  # fmt: skip


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _text_files() -> list[tuple[str, str]]:
    out = []
    for path in committable_files():
        text = read_text_or_none(path)
        if text is not None:
            out.append((_rel(path), text))
    return out


def _py_dev_pins() -> dict[str, str]:
    pins = {}
    for raw in (PYTHON_DIR / "requirements-dev.txt").read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            name, sep, version = line.partition("==")
            assert sep, f"not pinned exactly: {line}"
            pins[name.strip().lower()] = version.strip()
    return pins


def _ts_package() -> dict[str, object]:
    data = json.loads((TS_DIR / "package.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_gitignore_has_required_patterns() -> None:
    lines = set((REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
    required = {
        "dist/", ".venv/", "node_modules/", ".coverage", "coverage/", "site/", "ts/*.tgz",
        "*.tsbuildinfo", ".eslintcache",
    }  # fmt: skip
    assert required <= lines


def test_text_files_use_lf_line_endings() -> None:
    assert [name for name, text in _text_files() if "\r\n" in text] == []


def test_license_copies_are_identical_apache_2() -> None:
    root = (REPO_ROOT / "LICENSE").read_bytes()
    assert b"Apache License" in root[:200]
    assert b"Version 2.0, January 2004" in root[:200]
    assert (PYTHON_DIR / "LICENSE").read_bytes() == root
    assert (TS_DIR / "LICENSE").read_bytes() == root


def test_python_and_ts_versions_match() -> None:
    assert _ts_package()["version"] == indicmask.__version__


def test_ts_package_has_no_runtime_dependencies() -> None:
    pkg = _ts_package()
    for key in ("dependencies", "peerDependencies", "optionalDependencies", "bundleDependencies"):
        assert not pkg.get(key), key


def test_python_package_declares_no_runtime_dependencies() -> None:
    meta = tomllib.loads((PYTHON_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"].get("dependencies", []) == []
    assert "optional-dependencies" not in meta["project"]


def test_python_dev_dependencies_are_pinned_and_allowed() -> None:
    pins = _py_dev_pins()
    assert set(pins) == ALLOWED_PY_DEV


def test_ts_dev_dependencies_are_pinned_and_allowed() -> None:
    dev = _ts_package()["devDependencies"]
    assert isinstance(dev, dict)
    assert set(dev) == ALLOWED_TS_DEV
    assert all(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v) for v in dev.values()), dev


@pytest.mark.parametrize(
    "name",
    [
        "README.md", "CHANGELOG.md", "LICENSE", "SECURITY.md", "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md", ".editorconfig", ".gitattributes", "Makefile",
        "python/README.md", "ts/README.md", "docs/index.md", "docs/entities.md",
        "mkdocs.yml", ".github/workflows/ci.yml", ".github/workflows/docs.yml",
    ],
)  # fmt: skip
def test_required_project_file_exists(name: str) -> None:
    assert (REPO_ROOT / name).is_file()


def test_security_policy_uses_private_reporting_and_lists_versions() -> None:
    text = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "## Supported versions" in text
    assert "| 0.2.x | Yes |" in text
    assert f"{REPO}/security/advisories/new" in text
    assert "Report a vulnerability" in text
    assert "@" not in text  # reports go through GitHub, not email


# Root and GitHub Markdown files: exactly the standard set. Other Markdown
# lives in docs/ (the documentation site) and the package READMEs.
ISSUE_TEMPLATES = (
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/detection_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md",
)
MARKDOWN_SET = {
    "README.md", "CHANGELOG.md", "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "SECURITY.md",
    "python/README.md", "ts/README.md", ".github/PULL_REQUEST_TEMPLATE.md", *ISSUE_TEMPLATES,
}  # fmt: skip


def test_markdown_files_are_the_standard_set_and_docs() -> None:
    markdown = {_rel(p) for p in committable_files() if p.suffix == ".md"}
    assert {m for m in markdown if not m.startswith("docs/")} == MARKDOWN_SET


@pytest.mark.parametrize("name", ISSUE_TEMPLATES)
def test_issue_templates_ask_for_synthetic_data_only(name: str) -> None:
    assert "synthetic" in (REPO_ROOT / name).read_text(encoding="utf-8").lower()


def test_issue_forms_send_vulnerabilities_to_private_reporting() -> None:
    config = (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
    assert "blank_issues_enabled: false" in config
    assert f"{REPO}/security/advisories/new" in config


PROMISE = re.compile(
    r"within [0-9]{1,3} (hours|days|business days)|we will fix|guarantee", re.IGNORECASE
)
MARKETING = re.compile(r"fastest|best-in-class|100% accura|blazing", re.IGNORECASE)


@pytest.mark.parametrize("name", sorted(MARKDOWN_SET))
def test_project_documents_make_no_promises_or_marketing_claims(name: str) -> None:
    text = (REPO_ROOT / name).read_text(encoding="utf-8")
    assert not PROMISE.search(text)
    assert not MARKETING.search(text)


def test_code_of_conduct_is_contributor_covenant_2_1_with_a_contact() -> None:
    text = (REPO_ROOT / "CODE_OF_CONDUCT.md").read_text(encoding="utf-8")
    assert "Contributor Covenant" in text
    assert "version 2.1" in text
    assert "[INSERT CONTACT METHOD]" not in text
    contact = re.compile(r"responsible for enforcement at\s{1,3}\S{1,80}@", re.MULTILINE)
    assert contact.search(text)


def test_ci_workflow_only_runs_setup_and_check() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "setup" in text
    assert "check" in text
    assert "publish" not in text.lower()


def test_ci_runs_both_supported_node_versions() -> None:
    ci = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    job = ci["jobs"]["check"]
    assert job["strategy"]["matrix"]["node"] == [22, 24]
    (node,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/setup-node@")]
    assert node["with"]["node-version"] == "${{ matrix.node }}"
    assert _ts_package()["engines"] == {"node": ">=22"}


@pytest.mark.parametrize("workflow", ["ci.yml", "docs.yml", "release.yml"])
def test_actions_use_commit_shas_with_release_comments(workflow: str) -> None:
    text = (REPO_ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    actions = [step["uses"] for job in jobs.values() for step in job["steps"] if "uses" in step]
    assert actions
    pin = r"uses: ([\w./-]{1,256}@[0-9a-f]{40}) # v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$"
    assert re.findall(pin, text, re.MULTILINE) == actions


def test_dependabot_has_seven_day_cooldown_for_actions() -> None:
    config = yaml.safe_load((REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    (actions,) = [u for u in config["updates"] if u["package-ecosystem"] == "github-actions"]
    assert actions["directory"] == "/"
    assert actions["schedule"]["interval"] == "weekly"
    assert actions["cooldown"] == {"default-days": 7}


def test_changelog_follows_keep_a_changelog() -> None:
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "keepachangelog.com" in text
    assert "semver.org" in text


RELEASE_HEADING = re.compile(
    r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\] - ([0-9]{4}-[0-9]{2}-[0-9]{2})$", re.MULTILINE
)


def test_changelog_newest_release_is_the_package_version() -> None:
    text = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    releases = RELEASE_HEADING.findall(text)
    assert releases, "no release heading"
    version = indicmask.__version__
    assert releases[0][0] == version
    assert f"[{version}]: {REPO}/releases/tag/v{version}" in text


def test_version_is_the_current_release() -> None:
    assert indicmask.__version__ == "0.2.0"


def test_ts_library_source_is_type_checked_without_node_types() -> None:
    config = json.loads((TS_DIR / "tsconfig.src.json").read_text(encoding="utf-8"))
    assert config["include"] == ["src"]
    assert config["compilerOptions"]["types"] == []
    assert "tsconfig.src.json" in str(_ts_package()["scripts"])
    assert not (TS_DIR / "test" / "support" / "node-shim.d.ts").exists()


def test_project_links_point_to_the_repository_and_the_docs_site() -> None:
    meta = tomllib.loads((PYTHON_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    urls = meta["project"]["urls"]
    assert urls["Source"] == REPO
    assert urls["Documentation"] == DOCS_URL
    pkg = _ts_package()
    repository = pkg["repository"]
    assert isinstance(repository, dict)
    assert repository["url"] == f"git+{REPO}.git"
    assert pkg["homepage"] == DOCS_URL
    mkdocs = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert f"repo_url: {REPO}" in mkdocs
    assert f"site_url: {DOCS_URL}" in mkdocs


def test_no_file_links_to_another_repository_location() -> None:
    other = re.compile(
        r"github\.com/(?!gurusharankumarram1/indicmask)[A-Za-z0-9_-]{1,40}/indicmask"
    )
    assert [name for name, text in _text_files() if other.search(text)] == []
