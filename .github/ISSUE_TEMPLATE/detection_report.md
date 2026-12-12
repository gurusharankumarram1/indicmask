---
name: Detection report (false positive or false negative)
about: Text that was detected but should not be, or should be detected but was not
labels: detection
---

<!--
Use synthetic data only. Never paste real personal data: change the digits
and letters but keep the format, the separators and the surrounding words.
-->

## Type

- [ ] False positive: something was reported that is not personal data
- [ ] False negative: personal data was not reported
- [ ] Wrong entity or wrong span

## Entity

For example `PHONE`, `AADHAAR`, `NAME`.

## Synthetic input

```text
The text, with every real value replaced by a made-up one.
```

## Expected and actual findings

- Expected:
- Actual:

## Options

- Package: Python / TypeScript / command line
- indicmask version:
- Analyzer options (`profile`, `transcript`, `threshold`, `require_context`, ...):
