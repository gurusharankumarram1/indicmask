# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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

[0.1.0]: https://github.com/gurusharankumarram1/indicmask/releases/tag/v0.1.0
