"""The documentation site: its build target, configuration, pages and demo."""

from __future__ import annotations

import re
import types
from pathlib import Path
from typing import Any

import mkdocs_hooks
import pytest
import smoke_test
import tasks
from devtasks import lifecycle
from helpers import REPO_ROOT
from mkdocs.structure import pages

DOCS = REPO_ROOT / "docs"
DEMO = DOCS / "demo-app"
MKDOCS = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "docs.yml"


def _pages() -> set[str]:
    return {p.relative_to(DOCS).as_posix() for p in DOCS.rglob("*.md")}


def test_check_builds_the_docs_site() -> None:
    assert "docs-site" in tasks.TARGETS
    assert "docs-site" in tasks.CHECK_STEPS


def test_docs_site_builds_the_package_then_the_site_and_adds_the_demo_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []
    bundle = tmp_path / "ts" / "dist" / "index.js"
    site = tmp_path / "site"

    def fake_run(command: list[object], **_kwargs: object) -> int:
        commands.append([str(part) for part in command])
        if "mkdocs" in commands[-1]:
            (site / "demo-app").mkdir(parents=True)
        else:
            bundle.parent.mkdir(parents=True)
            bundle.write_text("export const VERSION = '0.1.0';\n", encoding="utf-8")
        return 0

    monkeypatch.setattr(lifecycle, "run", fake_run)
    monkeypatch.setattr(lifecycle, "require_venv", lambda: Path("python"))
    monkeypatch.setattr(lifecycle, "require_node_modules", lambda: None)
    monkeypatch.setattr(lifecycle, "TS_DIR", tmp_path / "ts")
    monkeypatch.setattr(lifecycle, "SITE_DIR", site)
    assert lifecycle.docs_site() == 0
    assert commands[0][-2:] == ["--silent", "build"]
    assert commands[1][1:5] == ["-m", "mkdocs", "build", "--strict"]
    copied = site / "demo-app" / "indicmask.js"
    assert copied.read_bytes() == bundle.read_bytes()


def test_docs_site_stops_when_the_site_build_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "run", lambda command, **_kwargs: 1)
    monkeypatch.setattr(lifecycle, "require_venv", lambda: Path("python"))
    monkeypatch.setattr(lifecycle, "require_node_modules", lambda: None)
    monkeypatch.setattr(lifecycle, "SITE_DIR", tmp_path / "site")
    assert lifecycle.docs_site() == 1
    assert not (tmp_path / "site").exists()


LOOKBEHIND = 'pattern `(?<![A-Z0-9])EMP[0-9]{5}` and <a id="kept">link</a>'


def _anchors(declaration: Any | None = None) -> set[str]:
    handler = getattr(pages, "_HTMLHandler")()  # noqa: B009
    if declaration is not None:
        handler.parse_html_declaration = types.MethodType(declaration, handler)
    handler.feed(LOOKBEHIND)
    handler.close()
    anchors: set[str] = handler.present_anchor_ids
    return anchors


def _comment_until_gt(self: Any, i: int) -> int:
    """Python 3.12.16+ html.parser: `<![` opens a comment that ends at the next `>`."""
    end: int = self.rawdata.find(">", i + 3)
    self.handle_comment(self.rawdata[i + 2 : end])
    return end + 1


def test_the_hook_lets_code_examples_with_lookbehinds_through() -> None:
    mkdocs_hooks.on_startup("build", dirty=False)
    mkdocs_hooks.on_startup("build", dirty=False)  # patching twice is harmless
    assert "kept" in _anchors()


def test_the_hook_lets_lookbehinds_through_parsers_that_read_them_as_comments() -> None:
    assert "kept" not in _anchors(_comment_until_gt)
    assert "kept" in _anchors(mkdocs_hooks.tolerant(_comment_until_gt))


def test_the_site_is_strict_uses_no_web_fonts_and_registers_the_hook() -> None:
    assert "\nstrict: true\n" in MKDOCS
    assert "font: false" in MKDOCS
    assert "  - scripts/mkdocs_hooks.py\n" in MKDOCS
    assert "site_url: https://gurusharankumarram1.github.io/indicmask/" in MKDOCS


def test_the_site_brand_files_are_local() -> None:
    lines = ("  logo: assets/logo.svg", "  favicon: assets/favicon.svg", "  - assets/extra.css")
    for line in lines:
        assert f"\n{line}\n" in MKDOCS, line
    css = (DOCS / "assets" / "extra.css").read_text(encoding="utf-8")
    assert "@import" not in css
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css)
    assert (DEMO / "favicon.svg").read_bytes() == (DOCS / "assets" / "favicon.svg").read_bytes()
    assert (DOCS / "assets" / "logo.svg").is_file()


def test_the_home_page_leads_to_getting_started_and_the_demo() -> None:
    home = (DOCS / "index.md").read_text(encoding="utf-8")
    assert "[Get started](getting-started.md){ .md-button .md-button--primary }" in home
    assert "[Try the demo](demo.md){ .md-button }" in home
    assert "pip install indicmask" in home
    assert "npm install indicmask" in home
    assert "[Benchmark](benchmark.md)" in home


def test_the_navigation_lists_every_page() -> None:
    listed = set(re.findall(r"(?:: |- )([a-z0-9/_-]+\.md)$", MKDOCS, flags=re.MULTILINE))
    assert listed == _pages()


@pytest.mark.parametrize(
    "page",
    [
        "index.md", "getting-started.md", "how-it-works.md", "transcript-mode.md", "entities.md",
        "masking.md", "sessions-and-proxy.md", "cli.md", "logging-filter.md", "typescript.md",
        "security.md", "limitations.md", "adding-a-recognizer.md", "changelog.md", "demo.md",
        "benchmark.md",
    ],
)  # fmt: skip
def test_every_required_page_exists(page: str) -> None:
    assert (DOCS / page).is_file()


def test_the_docs_are_one_flat_folder_of_user_pages() -> None:
    assert {p.parent for p in DOCS.rglob("*.md")} == {DOCS}


def test_the_changelog_page_includes_the_changelog() -> None:
    assert (DOCS / "changelog.md").read_text(encoding="utf-8") == '--8<-- "CHANGELOG.md"\n'


def test_every_docs_page_with_code_is_run_by_the_smoke_test() -> None:
    covered = {path.resolve() for path in smoke_test.DOCS}
    for page in DOCS.glob("*.md"):
        text = page.read_text(encoding="utf-8")
        if "```python" in text or "```ts" in text:
            assert page.resolve() in covered, page.name


def test_the_demo_has_a_restrictive_content_security_policy() -> None:
    html = (DEMO / "index.html").read_text(encoding="utf-8")
    policy = re.search(r'http-equiv="Content-Security-Policy"\s+content="([^"]+)"', html)
    assert policy is not None
    rules = dict(rule.strip().split(" ", 1) for rule in policy.group(1).split(";"))
    assert rules["default-src"] == "'none'"
    assert rules["connect-src"] == "'none'"
    assert rules["script-src"] == "'self'"
    assert rules["form-action"] == "'none'"
    assert html.index("Content-Security-Policy") < html.index("<script")


@pytest.mark.parametrize("name", ["index.html", "demo.js", "demo.css"])
def test_the_demo_loads_nothing_from_other_sites(name: str) -> None:
    text = (DEMO / name).read_text(encoding="utf-8")
    assert not re.search(r"(src|href)=\"(https?:)?//", text)
    assert "@import" not in text
    assert "fetch(" not in text


def test_the_demo_never_stores_or_shares_the_input() -> None:
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    apis = (
        "localStorage", "sessionStorage", "indexedDB", "cookie", "history.", "location",
        "postMessage", "sendBeacon", "XMLHttpRequest", "WebSocket",
    )  # fmt: skip
    for api in apis:
        assert api not in script, api
    html = (DEMO / "index.html").read_text(encoding="utf-8")
    assert "<form" not in html
    assert 'spellcheck="false"' in html


def test_the_docs_workflow_builds_and_deploys_to_pages_from_main() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "branches: [main]" in text
    assert "docs-site" in text
    assert "actions/upload-pages-artifact@" in text
    assert "actions/deploy-pages@" in text
    assert "pages: write" in text
    assert "id-token: write" in text
    assert "path: site" in text
