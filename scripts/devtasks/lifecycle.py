"""Lifecycle targets: setup, fmt, docs, docs-site, sync-spec, build, smoke."""

from __future__ import annotations

import shutil
import sys

import gen_entities_doc
import smoke_test
import sync_spec

from devtasks import gates
from devtasks.env import (
    DIST_DIR,
    PY_DIR,
    ROOT,
    TS_DIR,
    VENV_DIR,
    TaskError,
    npm,
    require_node_modules,
    require_venv,
    run,
    venv_python,
)
from devtasks.quality import sequence

MIN_PYTHON = (3, 11)
SITE_DIR = ROOT / "site"
# Material for MkDocs prints a notice about MkDocs 2 on every build.
MKDOCS_ENV = {"NO_MKDOCS_2_WARNING": "1"}


def _create_venv() -> int:
    if venv_python().is_file():
        return 0
    if sys.version_info < MIN_PYTHON:
        raise TaskError("Python 3.11 or newer is required to create python/.venv")
    return run([sys.executable, "-m", "venv", VENV_DIR])


def _install_python() -> int:
    py = require_venv()
    return sequence(
        lambda: run([py, "-m", "pip", "install", "--upgrade", "pip"]),
        lambda: run([py, "-m", "pip", "install", "-r", PY_DIR / "requirements-dev.txt"]),
        lambda: run(
            [py, "-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", PY_DIR]
        ),
    )


def setup() -> int:
    return sequence(
        _create_venv,
        _install_python,
        lambda: run([npm(), "ci", "--no-audit", "--no-fund"], cwd=TS_DIR),
    )


def fmt() -> int:
    py = require_venv()
    require_node_modules()
    return sequence(
        lambda: run([py, "-m", "ruff", "check", "--fix", "."]),
        lambda: run([py, "-m", "ruff", "format", "."]),
        lambda: run([npm(), "run", "--silent", "format"], cwd=TS_DIR),
    )


def docs() -> int:
    return gen_entities_doc.main([])


def _add_demo_bundle() -> int:
    """The demo page runs the built TypeScript package, copied next to it."""
    bundle = TS_DIR / "dist" / "index.js"
    target = SITE_DIR / "demo-app"
    if not bundle.is_file() or not target.is_dir():
        print("docs-site: the TypeScript bundle or the demo folder is missing")
        return 1
    shutil.copyfile(bundle, target / "indicmask.js")
    print(f"docs-site: site built in {SITE_DIR.name}/, demo bundle added")
    return 0


def benchmark() -> int:
    py = require_venv()
    require_node_modules()
    return sequence(
        lambda: run([npm(), "run", "--silent", "build"], cwd=TS_DIR),
        lambda: run([py, ROOT / "scripts" / "benchmark.py"]),
    )


def docs_site() -> int:
    py = require_venv()
    require_node_modules()
    return sequence(
        lambda: run([npm(), "run", "--silent", "build"], cwd=TS_DIR),
        lambda: run(
            [py, "-m", "mkdocs", "build", "--strict", "--clean", "--site-dir", SITE_DIR],
            cwd=ROOT,
            env=MKDOCS_ENV,
        ),
        _add_demo_bundle,
    )


def sync() -> int:
    return sync_spec.main([])


def _bundle_gate() -> int:
    size = gates.gzip_size(TS_DIR / "dist" / "index.js")
    failures = gates.bundle_size_failures(size)
    print(f"bundle: {size} bytes minified + gzipped (budget {gates.BUNDLE_LIMIT_BYTES})")
    for failure in failures:
        print(f"bundle gate: {failure}")
    return 1 if failures else 0


def build() -> int:
    py = require_venv()
    require_node_modules()
    shutil.rmtree(DIST_DIR, ignore_errors=True)
    DIST_DIR.mkdir()
    return sequence(
        lambda: run([py, "-m", "build", "--no-isolation", "--outdir", DIST_DIR, PY_DIR]),
        lambda: run([npm(), "run", "--silent", "build"], cwd=TS_DIR),
        _bundle_gate,
        lambda: run([npm(), "pack", "--pack-destination", DIST_DIR], cwd=TS_DIR),
    )


def smoke() -> int:
    return smoke_test.main([])
