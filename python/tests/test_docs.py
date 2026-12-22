"""The READMEs and docs cover what users need, and their links resolve."""

from __future__ import annotations

import re

import pytest
import smoke_test
from helpers import REPO_ROOT, TS_DIR

import indicmask

README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
LINK = re.compile(r"\]\(([^)#\s]+)\)")
PIN = re.compile(r"indicmask==([0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4})")


def _headings(text: str) -> list[str]:
    """Markdown headings, without `#` comment lines inside fenced code."""
    headings, in_code = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif line.startswith("#") and not in_code:
            headings.append(line.lstrip("#").strip())
    return headings


def test_the_root_readme_has_every_section() -> None:
    assert README.startswith('<h1 align="center">\n')
    assert '<p align="center">Find and mask Indian personal data' in README
    headings = _headings(README)
    assert headings == [
        "Why indicmask", "Use cases", "Installation", "Quick start", "Python", "TypeScript",
        "Command line", "Supported entities", "Masking strategies", "Performance and accuracy",
        "Security", "Limitations", "Contributing", "License",
    ]  # fmt: skip


def test_the_root_readme_states_the_release_status() -> None:
    assert "0.2.0" in README
    assert "The API may change before 1.0" in README


def _text(*parts: str) -> str:
    return REPO_ROOT.joinpath(*parts).read_text(encoding="utf-8")


def test_the_docs_install_the_published_packages() -> None:
    started = _text("docs", "getting-started.md")
    for text in (README, _text("python", "README.md"), started):
        assert "pip install indicmask" in text
    for text in (README, (TS_DIR / "README.md").read_text(encoding="utf-8"), started):
        assert "npm install indicmask" in text
    pages = ("README.md",), ("python", "README.md"), ("ts", "README.md"), ("docs", "limitations.md")
    for text in (started, *(_text(*page) for page in pages)):
        assert "not yet published" not in text
        assert "pip install ./python" not in text
        assert not re.search(r"\bnpm pack\b", text)


LOCAL_REF = re.compile(r'(?:src|srcset|href)="([^":#]{1,200})"')
LOCAL_IMG = re.compile(r'<img src="([^":#]{1,200})" alt="([^"]{0,300})"')
BANNERS = ("readme-banner", "readme-use-cases")


def test_the_root_readme_html_links_resolve() -> None:
    refs = LOCAL_REF.findall(README)
    assert refs
    for ref in refs:
        assert (REPO_ROOT / ref).is_file(), ref


def test_the_root_readme_images_have_light_and_dark_variants() -> None:
    images = LOCAL_IMG.findall(README)
    assert [src for src, _ in images] == [f"docs/assets/{b}-light.svg" for b in BANNERS]
    for _, alt in images:
        assert len(alt) >= 40, alt
    for name in BANNERS:
        assert f'srcset="docs/assets/{name}-dark.svg"' in README, name


@pytest.mark.parametrize("name", [f"{b}-{theme}" for b in BANNERS for theme in ("light", "dark")])
def test_the_readme_images_are_safe_svg(name: str) -> None:
    svg = (REPO_ROOT / "docs" / "assets" / f"{name}.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg ")
    assert "<title" in svg
    assert "<script" not in svg
    assert "href=" not in svg


def test_the_root_readme_shows_examples_in_every_language() -> None:
    for fence in ("```python", "```ts", "```bash"):
        assert fence in README, fence
    assert "indicmask scan" in README


def test_the_entity_table_lists_every_entity() -> None:
    from indicmask import Analyzer  # noqa: PLC0415

    for entity in Analyzer().supported_entities:
        assert f"| `{entity}` |" in README, entity


def test_the_legal_note_is_present_everywhere() -> None:
    for path in (REPO_ROOT / "README.md", REPO_ROOT / "python" / "README.md", TS_DIR / "README.md"):
        assert "It is not legal advice" in path.read_text(encoding="utf-8"), path


@pytest.mark.parametrize("path", [REPO_ROOT / "python" / "README.md", TS_DIR / "README.md"])
def test_package_readmes_stand_alone(path: object) -> None:
    text = REPO_ROOT.joinpath(str(path)).read_text(encoding="utf-8")
    headings = _headings(text)
    for section in ("Install", "Quick start", "API summary", "License"):
        assert section in headings, section
    assert "project root `README.md`" in text


def test_the_docs_exist_and_cover_their_topics() -> None:
    docs = REPO_ROOT / "docs"
    for name in ("getting-started.md", "entities.md", "security.md", "adding-a-recognizer.md"):
        assert (docs / name).is_file(), name
    steps = _headings((docs / "adding-a-recognizer.md").read_text(encoding="utf-8"))
    assert steps[1:5] == [
        "1. Spec entry",
        "2. Validator (both languages, if new)",
        "3. Validator vectors",
        "4. Golden cases",
    ]
    security = (docs / "security.md").read_text(encoding="utf-8")
    for topic in ("unmask", "HMAC-SHA256", "denial of service", "streamed", "Fake values"):
        assert topic in security, topic


@pytest.mark.parametrize(
    "path",
    [
        REPO_ROOT / "README.md",
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "SECURITY.md",
        REPO_ROOT / "docs" / "getting-started.md",
        REPO_ROOT / "docs" / "security.md",
        REPO_ROOT / "docs" / "adding-a-recognizer.md",
    ],
    ids=lambda p: p.name,
)
def test_relative_links_resolve(path: object) -> None:
    file = REPO_ROOT.joinpath(str(path))
    for target in LINK.findall(file.read_text(encoding="utf-8")):
        if "://" in target:
            continue
        assert (file.parent / target).exists(), f"{file.name}: {target}"


def test_documented_installs_pin_the_current_version() -> None:
    pages = [REPO_ROOT / "README.md", *sorted((REPO_ROOT / "docs").glob("*.md"))]
    pins = {pin for page in pages for pin in PIN.findall(page.read_text(encoding="utf-8"))}
    assert pins == {indicmask.__version__}


def test_typescript_quick_start_does_not_log_findings() -> None:
    readme = (TS_DIR / "README.md").read_text(encoding="utf-8")
    first = smoke_test.extract_blocks(readme, {"ts"})[0]
    assert "console." not in first
    assert ".valueIn(" not in first


def test_typescript_examples_use_fixed_error_messages() -> None:
    for path in smoke_test.DOCS:
        for block in smoke_test.extract_blocks(path.read_text(encoding="utf-8"), {"ts"}):
            for line in block.splitlines():
                if "throw new Error(" in line:
                    message = line.split("throw new Error(", 1)[1]
                    assert re.fullmatch(r'"[^"]{1,100}"\);', message), path.name


def test_export_guide_warns_about_ambiguous_numbers() -> None:
    analyzer = indicmask.Analyzer()
    assert analyzer.analyze("234123412346")[0].entity == "AADHAAR"
    assert analyzer.analyze("4012888888881881")[0].entity == "CARD"
    guide = _text("docs", "use-data-exports.md")
    assert "Aadhaar or card" in guide


def test_export_guide_explains_fake_addresses() -> None:
    masker = indicmask.Masker(strategy="fake", secret="synthetic-benchmark-test-key-of-32-bytes")
    original = "a@b.co"
    assert len(masker.mask(original).text) != len(original)
    guide = _text("docs", "use-data-exports.md")
    assert "same layout" not in guide
    assert "email addresses" in guide


def test_transcript_guide_explains_when_restoration_is_possible() -> None:
    session = indicmask.Session()
    text = "mobile 98765 43210"
    saved = indicmask.Masker().mask(text, session=session).text
    assert session.unmask(saved) == text
    guide = _text("docs", "use-support-transcripts.md")
    assert "while the session retains" in guide
