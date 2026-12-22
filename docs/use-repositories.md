# Repositories and CI

Real customer data ends up in repositories through fixtures, log samples and
exported files. Scan before a commit and again in CI.

## Before each commit

The [pre-commit hook](cli.md#pre-commit-hook) runs `indicmask scan` on the
text files of a commit and blocks the commit when it finds personal data.

## In GitHub Actions

This workflow scans the checked-out files and uploads the findings to GitHub
code scanning. The job fails when there are findings.

```yaml
name: personal-data
on: [push, pull_request]

permissions:
  contents: read
  security-events: write
  actions: read # Required for private repositories.

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: pip install indicmask==0.2.0
      - name: Scan for personal data
        run: indicmask scan --no-gitignore --format sarif . > "$RUNNER_TEMP/indicmask.sarif"
      - name: Upload the findings
        if: always()
        uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: ${{ runner.temp }}/indicmask.sarif
```

- Scan before you build or install your project's dependencies, so only
  committed files are scanned; installing indicmask itself does not add files
  to the checkout. `--no-gitignore` keeps a `.gitignore` from hiding committed
  files.
- The report goes to the runner's temporary folder, so the scan does not read
  its own output.
- The report holds only partial previews such as `XXXXX X3210`, but GitHub's
  alert view shows the committed line itself.
- On private repositories, code scanning needs GitHub Code Security. Without
  it, drop the upload step: the scan alone still fails the job.

## Test data in fixtures

To let known synthetic values through, list their keyed hashes in
`.indicmask-allow` and give the scan step the key:
`env: INDICMASK_SECRET: ${{ secrets.INDICMASK_SECRET }}`. Without the key, a
repository with an allowlist stops with exit code 2; this includes pull
requests from forks, which GitHub runs without secrets. See
[Allowlist](cli.md#allowlist). To fail only on some entities, use
`--fail-on PAN,AADHAAR`.

## Limits

- The scan reads the current files, not the git history. Data committed
  earlier stays in the history until you rewrite it.
- In a folder, binary files and files larger than 10 MiB are skipped, and a
  skipped large file makes the exit code 3. See [CLI](cli.md#scan).
