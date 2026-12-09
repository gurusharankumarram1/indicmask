"""Install the built packages in throwaway environments and run the doc examples.

The wheel from dist/ goes into a fresh virtual environment, the npm tarball into
a fresh npm project. Every ```python block and every ```ts / ```js block in the
READMEs and the documentation pages (docs/*.md) is then executed against those
installs.
"""

from __future__ import annotations

import json
import sys
import tempfile
import textwrap
from collections.abc import Sequence
from pathlib import Path

from devtasks.env import (
    DIST_DIR,
    IS_WINDOWS,
    PY_DIR,
    ROOT,
    TS_DIR,
    TaskError,
    npm,
    require_venv,
    run,
)

PY_LANGS = {"python", "py"}
JS_LANGS = {"ts", "typescript", "js", "javascript"}
DOCS = [
    ROOT / "README.md",
    PY_DIR / "README.md",
    TS_DIR / "README.md",
    *sorted((ROOT / "docs").glob("*.md")),
]
FENCE = "```"


def extract_blocks(markdown: str, langs: set[str]) -> list[str]:
    """Return the bodies of fenced code blocks whose language is in `langs`."""
    blocks: list[str] = []
    body: list[str] | None = None
    lang = ""
    for line in markdown.splitlines(keepends=True):
        stripped = line.strip()
        if body is None:
            if stripped.startswith(FENCE):
                info = stripped[len(FENCE) :].strip()
                lang = info.split(maxsplit=1)[0].lower() if info else ""
                body = []
        elif stripped == FENCE:
            if lang in langs:
                blocks.append(textwrap.dedent("".join(body)))
            body = None
        else:
            body.append(line)
    if body is not None:
        raise ValueError("unclosed code fence")
    return blocks


def _examples(langs: set[str]) -> list[tuple[str, str]]:
    found = []
    for doc in DOCS:
        rel = doc.relative_to(ROOT).as_posix()
        for index, block in enumerate(extract_blocks(doc.read_text(encoding="utf-8"), langs), 1):
            found.append((f"{rel} example {index}", block))
    return found


def _artifact(pattern: str) -> Path:
    matches = sorted(DIST_DIR.glob(pattern))
    if len(matches) != 1:
        raise TaskError(f"expected one dist/{pattern}, found {len(matches)}; run `make build`")
    return matches[0]


def _run_examples(examples: list[tuple[str, str]], cmd: list[str], suffix: str, cwd: Path) -> int:
    failed = 0
    for number, (label, code) in enumerate(examples, 1):
        script = cwd / f"example_{number}{suffix}"
        script.write_text(code, encoding="utf-8")
        print(f"smoke: running {label}")
        if run([*cmd, script], cwd=cwd) != 0:
            print(f"smoke: FAILED {label}")
            failed += 1
    return failed


def _python_smoke(tmp: Path) -> int:
    venv = tmp / "venv"
    if run([require_venv(), "-m", "venv", venv]) != 0:
        return 1
    python = venv / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    wheel = _artifact("indicmask-*.whl")
    if run([python, "-m", "pip", "install", "-q", "--no-index", "--no-deps", wheel]) != 0:
        return 1
    work = tmp / "py"
    work.mkdir()
    guard = (
        "import indicmask, pathlib, sys; "
        "sys.exit(pathlib.Path(sys.prefix) not in pathlib.Path(indicmask.__file__).parents)"
    )
    if run([python, "-c", guard], cwd=work) != 0:
        print("smoke: indicmask was not imported from the fresh environment")
        return 1
    return _run_examples(_examples(PY_LANGS), [str(python)], ".py", work)


def _js_smoke(tmp: Path) -> int:
    work = tmp / "js"
    work.mkdir()
    manifest = {"name": "indicmask-smoke", "private": True, "type": "module"}
    (work / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    tarball = _artifact("indicmask-*.tgz")
    if run([npm(), "install", "--no-audit", "--no-fund", "--prefer-offline", tarball], cwd=work):
        return 1
    node = ["node", "--experimental-strip-types", "--disable-warning=ExperimentalWarning"]
    return _run_examples(_examples(JS_LANGS), node, ".mts", work)


def main(argv: Sequence[str]) -> int:
    if argv:
        print("usage: python scripts/smoke_test.py", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="indicmask-smoke-", ignore_cleanup_errors=True) as d:
        tmp = Path(d)
        failed = _python_smoke(tmp) + _js_smoke(tmp)
    print("smoke: all examples passed" if failed == 0 else f"smoke: {failed} failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
