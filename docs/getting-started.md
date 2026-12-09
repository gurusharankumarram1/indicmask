# Getting started

## Install

indicmask is not yet published on PyPI or npm; packages for both are planned.
Until then, install it from source.

**Python** (3.11 or newer). This also installs the `indicmask` command:

```bash
git clone https://github.com/gurusharankumarram1/indicmask.git
cd indicmask
pip install ./python
```

**TypeScript / JavaScript** (Node.js 22 or newer to build). Build the package
and pack it into a file:

```bash
cd indicmask/ts
npm ci
npm run build
npm pack        # creates indicmask-0.1.0.tgz
```

Then add it to your project with
`npm install <path-to-indicmask>/ts/indicmask-0.1.0.tgz`. The package is ESM
only, includes type definitions and runs in Node.js 22+ and current browsers.

## Find personal data

An `Analyzer` returns findings: the entity, the span in your text, a score and
the reasons for the score.

```python
from indicmask import Analyzer

text = "Mera aadhaar ४९८७ १२३४ ५६७९ hai, mobile +91 98765 43210."
findings = Analyzer().analyze(text)

assert [f.entity for f in findings] == ["AADHAAR", "PHONE"]
assert (findings[1].start, findings[1].end) == (40, 55)
assert findings[0].value_in(text) == "४९८७ १२३४ ५६७९"
```

A finding never stores the value it found, so printing or logging findings is
safe. Use `finding.value_in(text)` when you need the value.

## Mask it

A `Masker` replaces every finding:

```python
from indicmask import Masker

text = "Ravi ka mobile 98765 43210, aadhaar 2345 6789 0124"
assert Masker(strategy="partial").mask(text).text == (
    "Ravi ka mobile XXXXX X3210, aadhaar XXXX XXXX 0124"
)
assert Masker(strategy="redact").mask(text).text == "Ravi ka mobile [PHONE], aadhaar [AADHAAR]"
```

## In TypeScript

The TypeScript package has the same API, with options in one object:

```ts
import { Analyzer, Masker } from "indicmask";

const text = "Mera number 98765 43210 hai, PAN ABCPE1234F";
const found = new Analyzer().analyze(text).map((f) => [f.entity, f.valueIn(text)]);
if (JSON.stringify(found) !== '[["PHONE","98765 43210"],["PAN","ABCPE1234F"]]') {
  throw new Error(JSON.stringify(found));
}

const masked = new Masker({ strategy: "redact" }).mask(text).text;
if (masked !== "Mera number [PHONE] hai, PAN [PAN]") throw new Error(masked);
```

## On the command line

```bash
echo "Mera mobile 98765 43210 hai" | indicmask mask --strategy partial
# Mera mobile XXXXX X3210 hai

indicmask scan app.log src/      # exit code 1 when anything is found
```

## Next steps

- [How it works](how-it-works.md): normalization, scores and options.
- [Masking strategies](masking.md): choosing a strategy and secrets.
- [Sessions and the privacy proxy](sessions-and-proxy.md): reversible masking
  for prompts to language models.
- [CLI and pre-commit hook](cli.md): scanning files and repositories.
