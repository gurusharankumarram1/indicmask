"""Build hooks for the documentation site (registered in mkdocs.yml).

MkDocs scans the raw Markdown of every page with an HTML parser to collect
anchor ids. A regular-expression lookbehind in a code example, such as
`(?<![A-Z])`, starts with `<![`: older Python versions' parser raises on it,
and newer ones read everything up to the next `>` as a comment, hiding the
anchors after it. The hook makes that scan treat such text as ordinary data,
which is what it is.
"""

from __future__ import annotations

from typing import Any

from mkdocs.structure import pages


def tolerant(original: Any) -> Any:
    """Wrap `parse_html_declaration` so that `<![` outside CDATA is read as text."""

    def parse_html_declaration(self: Any, i: int) -> int:
        rawdata: str = self.rawdata
        if rawdata.startswith("<![", i) and not rawdata.startswith("<![CDATA[", i):
            self.handle_data("<![")
            return i + 3
        result: int = original(self, i)
        return result

    parse_html_declaration.tolerant = True  # type: ignore[attr-defined]
    return parse_html_declaration


def on_startup(command: str, dirty: bool) -> None:
    """Patch the anchor scanner once per MkDocs process."""
    handler = getattr(pages, "_HTMLHandler")  # noqa: B009 - private class of MkDocs
    if not getattr(handler.parse_html_declaration, "tolerant", False):
        handler.parse_html_declaration = tolerant(handler.parse_html_declaration)
