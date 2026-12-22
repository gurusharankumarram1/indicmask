# Getting started

## Install

**Python** (3.11 or newer). This also installs the `indicmask` command:

```bash
pip install indicmask
```

**TypeScript / JavaScript** (Node.js 22 or newer, or a current browser):

```bash
npm install indicmask
```

The npm package is ESM only and includes type definitions.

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
  throw new Error("Unexpected findings");
}

const masked = new Masker({ strategy: "redact" }).mask(text).text;
if (masked !== "Mera number [PHONE] hai, PAN [PAN]") throw new Error("Unexpected mask");
```

## On the command line

```bash
echo "Mera mobile 98765 43210 hai" | indicmask mask --strategy partial
# Mera mobile XXXXX X3210 hai

indicmask scan app.log src/      # exit code 1 when anything is found
```

## Next steps

- Use cases: [AI apps](use-ai-apps.md), [logs](use-logs.md),
  [data exports](use-data-exports.md), [repositories](use-repositories.md),
  [support transcripts](use-support-transcripts.md) and
  [browser apps](use-browser-apps.md).
- [How it works](how-it-works.md): normalization, scores and options.
- [Masking strategies](masking.md): choosing a strategy and secrets.
- [Sessions and the privacy proxy](sessions-and-proxy.md): reversible masking
  for prompts to language models.
- [CLI and pre-commit hook](cli.md): scanning files and repositories.
