# Contributing to indicmask

Thank you for contributing. By taking part you agree to follow the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Ground rules

- **Synthetic data only.** Never put real personal data in code, tests,
  issues, commits or screenshots. Use well-known test values or generated
  ones.
- **Tests first.** Write a failing test, then make it pass. A bug fix comes
  with a test that reproduces the bug, and that test stays.
- **No skipped, flaky or commented-out tests.** The test run fails if a test is
  skipped.
- **No raw values in output.** Found values must never appear in
  representations, errors, logs or command-line output. Only `value_in`,
  `to_dict(include_value=True)`, `Session.unmask` and `ProxyResult.answer`
  return them.
- **No runtime dependencies, network access or telemetry** in either package.
  The TypeScript source must not use Node.js APIs, so it runs in browsers.
- **Bounded regular expressions only:** bounded quantifiers, no
  backreferences, no inline flags.

## Development setup

You need Python 3.11+ (3.12 for the static ReDoS check), Node.js 22+, git, and
Edge, Chrome or Chromium for the browser test. `make` is optional: every target
also runs as `python scripts/tasks.py <target>`.

```bash
git clone https://github.com/gurusharankumarram1/indicmask.git
cd indicmask
make setup      # python/.venv, development tools and npm ci
make quick      # lint, type checks and unit tests
make check      # everything a pull request must pass
```

| Target | What it does |
| --- | --- |
| `setup` | create `python/.venv`, install development dependencies and run `npm ci` |
| `quick` | lint, type checks and unit tests |
| `fmt` | format Python and TypeScript |
| `lint` | ruff, eslint, prettier, file size and complexity limits |
| `type` | mypy (strict) and tsc |
| `test` | all Python and TypeScript tests |
| `cov` | tests with coverage thresholds |
| `audit` | bandit, static ReDoS check, pip-audit and npm audit |
| `docs` | regenerate `docs/entities.md` from the spec; fails if it was stale |
| `docs-site` | build the TypeScript package and the documentation site into `site/` (MkDocs, strict mode), with the demo |
| `sync-spec` | copy `spec/` into both packages; fails if the copies were stale |
| `build` | wheel, sdist and npm tarball in `dist/`, with the bundle size gate |
| `smoke` | install the built packages in fresh environments and run every documented example |
| `check` | all of the above except `setup`, `fmt` and `quick` |
| `benchmark` | run the full synthetic [benchmark](docs/benchmark.md) separately |

`make check` works offline after `make setup`; only the dependency audit needs
the network, and it prints a warning when offline.

## Tests and quality gates

A pull request must pass `make check`. The gates are:

- Python: `mypy --strict`, line coverage at least 95% and branch coverage at
  least 90%. TypeScript: `strict` compilation, coverage at least 95% of lines,
  statements and functions and 90% of branches.
- Files at most 400 lines, functions at most 50 lines, cyclomatic complexity
  at most 10.
- The TypeScript bundle stays under 30 KB minified and gzipped.
- Every golden case in `spec/golden/` passes in both packages.

### Python and TypeScript parity

Both packages must return exactly the same results. After a change to
detection or masking, regenerate the parity cases from Python and run both
test suites:

```bash
python scripts/gen_parity.py   # rewrites ts/test/parity/cases.jsonl
make test
```

The browser test runs the package in a headless Edge, Chrome or Chromium found
in the usual install locations. Set `INDICMASK_BROWSER` to the browser's
executable if it is installed elsewhere. The test fails when no browser is
found.

## Documentation site

The site is built with MkDocs from `docs/` and `mkdocs.yml`; `make docs-site`
builds it into `site/` in strict mode, so any warning fails. Run
`python -m mkdocs serve` (from `python/.venv`) to preview it. Every Python and
TypeScript example on the pages is run by `make smoke`.

## Adding a recognizer or language words

Detection rules and word lists live in the shared spec under `spec/`. Follow
[docs/adding-a-recognizer.md](docs/adding-a-recognizer.md). Ask a fluent
speaker to check new words before a word list's `review` field is set to
`approved`.

## Commits and pull requests

- Keep commits small and use
  [Conventional Commits](https://www.conventionalcommits.org/): `feat:`,
  `fix:`, `test:`, `docs:`, `perf:`, `security:`, `chore:`.
- Add an entry for every change in behaviour to `CHANGELOG.md`, under an
  `## [Unreleased]` heading above the latest release.

## Dependencies

- Development dependencies are pinned to exact versions and limited to an
  approved list, which a test enforces.
- Do not add or update a dependency (direct or in a lockfile) to a version
  released less than 7 days ago. The exception is a fix for a reported
  vulnerability: compare the new version's package contents with the old one,
  check that the changes match the fix, that the dependencies are unchanged
  and that no install scripts were added, and say so in the commit message.

## Release

Run `make check` and merge the release branch into `main` with a merge
commit. The tag `vX.Y.Z` must match both package versions. Before pushing
it, configure the protected GitHub environment `release` for tags matching
`v*` and require reviewer approval. On PyPI and npm, register the GitHub
repository, workflow `release.yml` and environment `release` as a trusted
publisher. Allow direct publishing on npm.

The tag workflow builds and smoke-tests the distributions once. Review the
commit and approve the publishing jobs. They use OIDC to publish the wheel
and source distribution with PyPI attestations and the npm tarball with
provenance. Verify both registry entries before announcing the release.

## Windows notes

- Run the targets from PowerShell, Command Prompt or through `make`.
- Vitest fails to start from Git Bash when the project is on a drive path such
  as `/d/...`; run `npm test` from PowerShell or use `make test`.
- Text files use LF line endings (see `.gitattributes`); a test checks this.

## Security issues

Do not open public issues for vulnerabilities. See [SECURITY.md](SECURITY.md).
