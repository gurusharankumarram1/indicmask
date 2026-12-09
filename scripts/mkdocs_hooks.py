"""Build hooks for the documentation site (registered in mkdocs.yml).

MkDocs scans the raw Markdown of every page with an HTML parser to collect
anchor ids. Some Python versions' parser raises on text such as `(?<![A-Z])`,
a regular-expression lookbehind in a code example, because it reads `<![` as
the start of an unknown marked section. The hook makes that scan treat such
text as ordinary data, which is what it is.
"""

from __future__ import annotations

from typing import Any

from mkdocs.structure import pages


def _tolerant(original: Any) -> Any:
    def parse_marked_section(self: Any, i: int, report: int = 1) -> int:
        try:
            result: int = original(self, i, report)
        except AssertionError:
            self.handle_data(self.rawdata[i : i + 3])
            return i + 3
        return result

    parse_marked_section.tolerant = True  # type: ignore[attr-defined]
    return parse_marked_section


def on_startup(command: str, dirty: bool) -> None:
    """Patch the anchor scanner once per MkDocs process."""
    handler = getattr(pages, "_HTMLHandler")  # noqa: B009 - private class of MkDocs
    if not getattr(handler.parse_marked_section, "tolerant", False):
        handler.parse_marked_section = _tolerant(handler.parse_marked_section)
