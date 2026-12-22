# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-22

### Added

- The `benchmark` task measures accuracy on synthetic text, Python and Node.js
  latency, and CLI throughput and peak memory.
- CI tests Node.js 22 and 24. The minimum supported version stays at 22.
- Tag releases use trusted publishing for PyPI and npm.
- SARIF reports include full descriptions and plain text and Markdown help
  for each entity.

### Changed

- English and Hindi name detection uses separate word lists for places
  and businesses to reduce false matches. Phone extension labels stay
  outside detected names.
- CI and documentation workflows pin actions to commit SHAs. Dependabot
  checks weekly for action versions at least seven days old.

### Fixed

- A following field such as `Bank Account:` or `Hospital:` no longer
  prevents masking the preceding name on the same line.
- The TypeScript quick start checks entity types without logging matched values.
- Documentation examples use fixed error messages to keep personal data
  out of exception text. The export and transcript guides explain account
  number ambiguity, generated email formats and session lifetime.
- A preceding bank account cue takes precedence over an Aadhaar or card
  checksum on the same number when neither competing entity has a cue in
  that field. A separate account field no longer changes a preceding
  card or Aadhaar match or its `scan --fail-on` result.
- In `paranoid`, a standalone vertical bar between a number and the next
  field label no longer becomes part of the number.
- Voter IDs are recognized after `EPIC` and `EPIC number` as well as `EPIC no`.

## [0.1.1] - 2026-12-11

### Security

- Numbers with Unicode spaces (such as the en space or ideographic space) or
  invisible characters (soft hyphens, direction marks, variation selectors)
  between their digits are found.
- `indicmask scan` reads UTF-16 and UTF-32 files that start with a byte order
  mark; before, they reported no findings.
- `indicmask scan` does not follow Windows junctions or symbolic links to
  files, and the new `--no-gitignore` option scans files that `.gitignore`
  rules would hide. Use it in CI.
- `indicmask scan --fail-on` with an empty list is a usage error instead of a
  check that never fails.
- The pattern checker rejects custom patterns whose variable-width parts can
  split the same text in too many ways, and folds case like Python beyond
  ASCII (for example the Kelvin sign).
- Text with many normalized findings is analyzed in linear instead of
  quadratic time.
- A placeholder-shaped token with a large number, such as `<PHONE_999999999>`,
  no longer uses up a session; a session keeps at most 100,000 reserved
  numbers.
- File names in the text report and in error messages have control
  characters escaped, and names that cannot be encoded no longer stop a scan.
- A plugin's error is no longer kept as the context of the analyzer's error.

### Changed

- Pseudonyms skip the numbers of placeholder-shaped tokens in the input
  instead of starting above the highest one: after `<PHONE_1>` and
  `<PHONE_3>`, the next phone number is `<PHONE_2>`.

### Fixed

- Error classes in the npm package keep their `name` after minification.
- `Session(ttl_seconds=float("nan"))` is rejected, as in the TypeScript
  package.
- An allowlist file with a UTF-8 byte order mark is read; one that is not
  UTF-8 is a usage error.
- Large or linked `.gitignore` files are not read, and `**` patterns are
  matched in polynomial time.

## [0.1.0] - 2026-12-10

First public release. The API may change before 1.0.

### Added

- Python package (Python 3.11+) and TypeScript package (browsers and
  Node.js 22+) with identical results and no runtime dependencies.
- Detection of 18 kinds of Indian personal data, from Aadhaar, PAN and UPI IDs
  to names after a cue, validated by checksums and format rules.
- English, Hindi and Hinglish context words, Indic digits and numbers written
  as words.
- Masking strategies `redact`, `partial`, `pseudonym`, `hash` and `fake`,
  reversible sessions, a privacy proxy for AI models and a Python logging
  filter.
- Command-line tool `indicmask` with text, JSON and SARIF reports, and a
  pre-commit hook.
- Documentation site with an in-browser demo.

[0.2.0]: https://github.com/gurusharankumarram1/indicmask/releases/tag/v0.2.0
[0.1.1]: https://github.com/gurusharankumarram1/indicmask/releases/tag/v0.1.1
[0.1.0]: https://github.com/gurusharankumarram1/indicmask/releases/tag/v0.1.0
