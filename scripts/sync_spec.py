"""Copy the shared rule spec into both packages.

`spec/` is the single source of truth. Each package keeps a generated copy of
the files it ships. Running this script rewrites the copies; it exits with 1
when anything had drifted so that a stale copy can never pass a check run.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from devtasks.env import PY_DIR, ROOT, TS_DIR

SPEC_DIR = ROOT / "spec"
TARGETS = [PY_DIR / "src" / "indicmask" / "_spec", TS_DIR / "src" / "_spec"]
SHIPPED_GLOBS = (
    "recognizers.json",
    "validators.json",
    "masking.json",
    "lexicon/*.json",
    "numbers/*.json",
)


def shipped_files(spec_dir: Path) -> dict[str, bytes]:
    """Relative path -> content of every spec file the packages ship."""
    files: dict[str, bytes] = {}
    for pattern in SHIPPED_GLOBS:
        for path in sorted(spec_dir.glob(pattern)):
            files[path.relative_to(spec_dir).as_posix()] = path.read_bytes()
    return files


def _target_drift(expected: dict[str, bytes], target: Path) -> tuple[list[str], list[Path]]:
    existing = {p.relative_to(target).as_posix(): p for p in target.rglob("*.json")}
    changed = [rel for rel, data in expected.items() if _read(target / rel) != data]
    extra = [path for rel, path in existing.items() if rel not in expected]
    return changed, extra


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def sync(spec_dir: Path, targets: Sequence[Path], *, write: bool = True) -> list[str]:
    """Bring every target in line with the spec; return what had drifted."""
    expected = shipped_files(spec_dir)
    drift: list[str] = []
    for target in targets:
        changed, extra = _target_drift(expected, target)
        drift += [f"{target}/{rel}" for rel in changed]
        drift += [f"{path} (stale)" for path in extra]
        if not write:
            continue
        for rel in changed:
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            (target / rel).write_bytes(expected[rel])
        for path in extra:
            path.unlink()
    return drift


def run(spec_dir: Path, targets: Sequence[Path]) -> int:
    """Sync and report; exit code 1 when the copies were out of date."""
    drift = sync(spec_dir, targets)
    for item in drift:
        print(f"sync-spec: updated {item}")
    if drift:
        print("sync-spec: package copies were out of date; review and commit the update")
        return 1
    print("sync-spec: package copies match spec/")
    return 0


def main(argv: Sequence[str]) -> int:
    if argv:
        print("usage: python scripts/sync_spec.py", file=sys.stderr)
        return 2
    return run(SPEC_DIR, TARGETS)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
