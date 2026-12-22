# CLI and pre-commit hook

The `indicmask` command is installed with the Python package. `python -m
indicmask` works the same.

```bash
indicmask scan [PATH ...] [--format text|json|sarif] [--profile P] [--threshold F]
               [--entities LIST] [--exclude LIST] [--fail-on LIST]
               [--secret-env VAR] [--max-file-size SIZE] [--no-gitignore]
indicmask mask [PATH] [--strategy S] [--per-entity PHONE=partial,...] [--out PATH]
               [--secret-env VAR]
indicmask entities
indicmask version
```

A missing `PATH` or `-` reads standard input. Input is streamed in blocks, so
memory use stays the same for any input size. Bytes that are not UTF-8 and all
line endings pass through unchanged. `scan` also reads UTF-16 and UTF-32 files
that start with a byte order mark, as PowerShell and Notepad write them.

| Exit code | Meaning |
| --- | --- |
| `0` | success, or no findings |
| `1` | findings (only of the `--fail-on` entities, when given) |
| `2` | usage error, such as an unknown entity or a missing secret |
| `3` | an input could not be read, or a file in a folder was too large to scan |

## scan

```bash
$ indicmask scan support.log
support.log:12:18: PHONE 1.00 XXXXX X3210
support.log:40:5: PAN 1.00 XXXXXX234F
indicmask: 2 findings in 1 input
```

Each finding is reported as `path:line:column: ENTITY score preview`. Lines
and columns start at 1 and count characters; the preview is the `partial`
mask, never the value. `--format json` writes one JSON document with every
finding (position, offsets, score, reasons, preview, whether it fails) and any
problems; `--format sarif` writes SARIF 2.1.0 for code-scanning tools. The
summary line goes to standard error.

Each SARIF rule includes a full description and help in plain text and
Markdown. The help explains what the rule detects and how to replace
personal data with synthetic examples. Rule descriptions and help are
independent of the scanned input.

Folders are walked in sorted order. `.git` folders and paths excluded by
`.gitignore` files inside the scanned folder are skipped, as are binary files
(a NUL byte in the first 8 KB). Symbolic links and Windows junctions are not
followed. In CI, scan with `--no-gitignore`: a `.gitignore` added to the
repository could otherwise hide files from the scan, including files that are
committed. Files larger than 10 MiB are not scanned and
make the exit code 3, so a scan never looks clean when it is not; name such a
file directly to scan it, or raise the limit with `--max-file-size`, given in
bytes or with `KiB`, `MiB` or `GiB` (`--max-file-size 50MiB`).

`--fail-on PAN,AADHAAR` still reports every finding but returns 1 only for
those entities. An empty list is a usage error, so a CI variable that is not
set cannot turn the check off.

## mask

```bash
indicmask mask app.log --out app-masked.log
cat chat.txt | indicmask mask --strategy partial --per-entity EMAIL=redact
INDICMASK_SECRET=... indicmask mask export.csv --strategy hash --out export-hashed.csv
```

The default strategy is `redact`. `hash` and `fake` need a secret of at least
32 bytes from `INDICMASK_SECRET`, or from the variable named by
`--secret-env`; without one the command stops with exit code 2. `--out`
writes the file only when masking succeeds. The output is the same as
`Masker.mask` on the whole input.

With `--strategy pseudonym`, one session covers the whole run and is gone when
the command ends, so the placeholders cannot be reversed. Placeholder-shaped
text in the input is kept out of the session only once the stream reaches it:
a literal `<PHONE_1>` late in a file can be the same text as a placeholder
issued earlier in the output. Use `redact` or `hash` when the output must be
unambiguous.

## Allowlist

A file `.indicmask-allow` in the working directory lists values that `scan`
does not report, such as test data in fixtures. It holds keyed hashes, never
values: one per line, exactly as `indicmask mask --strategy hash` prints them,
computed with the key in `INDICMASK_SECRET` (or in the variable named by
`scan --secret-env`). Lines starting with `#` are comments; a comment must be
on its own line.

```bash
$ printf 'PAN ABCPE1234F' | INDICMASK_SECRET=... indicmask mask --strategy hash
PAN PAN_036445b427dc
$ printf '# test PAN used in fixtures\nPAN_036445b427dc\n' > .indicmask-allow
```

## Pre-commit hook

Add the hook to `.pre-commit-config.yaml` in your repository. pre-commit
installs indicmask from PyPI into the hook's own environment:

```yaml
repos:
  - repo: local
    hooks:
      - id: indicmask
        name: indicmask
        entry: indicmask scan
        language: python
        types: [text]
        additional_dependencies:
          - indicmask==0.2.0
```

The hook runs `indicmask scan` on the text files of a commit and blocks the
commit when personal data is found. Set `INDICMASK_SECRET` when the repository
has an allowlist.

## Speed

`mask` runs in one process and reads its input as a stream, so memory use
does not grow with the input size. On a laptop with 4 logical CPUs it processed
about 1.2-1.4 MB/s of a synthetic application log full of timestamps and ids,
with a peak of about 26 MB of memory; text with fewer numbers is faster.
