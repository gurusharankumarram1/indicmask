"""Code examples are extracted from Markdown so the smoke test can run them."""

from __future__ import annotations

import pytest
import smoke_test
from helpers import REPO_ROOT

DOC = """# Title

```python
print(1)
```

```bash
pip install indicmask
```

```ts title="example"
const a: number = 1;
```

```js
console.log(2);
```
"""


def test_extracts_python_blocks_only() -> None:
    assert smoke_test.extract_blocks(DOC, {"python"}) == ["print(1)\n"]


def test_extracts_ts_and_js_blocks_with_language() -> None:
    blocks = smoke_test.extract_blocks(DOC, {"ts", "js"})
    assert blocks == ["const a: number = 1;\n", "console.log(2);\n"]


def test_shell_blocks_are_never_run() -> None:
    blocks = smoke_test.extract_blocks(DOC, {"python", "ts", "js"})
    assert not any("pip install" in block for block in blocks)


def test_unclosed_fence_is_an_error() -> None:
    with pytest.raises(ValueError, match="unclosed"):
        smoke_test.extract_blocks("```python\nprint(1)\n", {"python"})


@pytest.mark.parametrize(
    ("doc", "langs"),
    [
        ("README.md", smoke_test.PY_LANGS),
        ("README.md", smoke_test.JS_LANGS),
        ("python/README.md", smoke_test.PY_LANGS),
        ("ts/README.md", smoke_test.JS_LANGS),
        ("docs/getting-started.md", smoke_test.PY_LANGS),
        ("docs/getting-started.md", smoke_test.JS_LANGS),
        ("docs/how-it-works.md", smoke_test.PY_LANGS),
        ("docs/masking.md", smoke_test.JS_LANGS),
        ("docs/sessions-and-proxy.md", smoke_test.JS_LANGS),
        ("docs/typescript.md", smoke_test.JS_LANGS),
    ],
)
def test_docs_contain_runnable_examples(doc: str, langs: set[str]) -> None:
    text = (REPO_ROOT / doc).read_text(encoding="utf-8")
    assert smoke_test.extract_blocks(text, langs)


def test_smoke_covers_every_documented_file() -> None:
    names = {p.relative_to(REPO_ROOT).as_posix() for p in smoke_test.DOCS}
    pages = {p.relative_to(REPO_ROOT).as_posix() for p in (REPO_ROOT / "docs").glob("*.md")}
    assert names == {"README.md", "python/README.md", "ts/README.md"} | pages
