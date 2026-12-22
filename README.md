<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <img src="docs/assets/readme-banner-light.svg" alt="indicmask replaces the Aadhaar number, mobile number and PAN in a Hinglish sentence with the placeholders AADHAAR_1, PHONE_1 and PAN_1" width="960">
  </picture>
</h1>

<p align="center">Find and mask Indian personal data in text, in Python, TypeScript and on the command line.</p>

<p align="center">
  <a href="https://github.com/gurusharankumarram1/indicmask/actions/workflows/ci.yml"><img src="https://github.com/gurusharankumarram1/indicmask/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://pypi.org/project/indicmask/"><img src="https://img.shields.io/pypi/v/indicmask" alt="PyPI version"></a>
  <a href="https://www.npmjs.com/package/indicmask"><img src="https://img.shields.io/npm/v/indicmask" alt="npm version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
</p>

<p align="center">
  <a href="https://gurusharankumarram1.github.io/indicmask/">Documentation</a> ·
  <a href="https://gurusharankumarram1.github.io/indicmask/demo/">Live demo</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

## Why indicmask

indicmask is built for the way people in India write: Hindi and Hinglish
context ("mera aadhaar", "मेरा नंबर"), Indic digits (`४९८७`), spaced or dotted
digits, zero-width characters and numbers written as words ("nau aath saat
...").

- Every match is validated: Verhoeff, Luhn, the GSTIN check character, state
  codes and real dates, with exact offsets into your original text.
- Five masking strategies, including placeholders that only your session can
  reverse, for prompts to AI models and their streamed answers.
- The Python package, the TypeScript package and the command-line tool return
  identical results.
- No runtime dependencies, no network access and no telemetry. Findings never
  contain the value.

## Use cases

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-use-cases-dark.svg">
  <img src="docs/assets/readme-use-cases-light.svg" alt="Logs, chats, AI prompts, records, repositories and browser apps pass through five steps in indicmask; each masking strategy then replaces the Aadhaar number 2345 6789 0124 with a label, a partial mask, a placeholder, a keyed hash or a fake value" width="960">
</picture>

Guides cover common cases: [AI apps](https://gurusharankumarram1.github.io/indicmask/use-ai-apps/),
[logs](https://gurusharankumarram1.github.io/indicmask/use-logs/), [data exports](https://gurusharankumarram1.github.io/indicmask/use-data-exports/),
[repositories](https://gurusharankumarram1.github.io/indicmask/use-repositories/),
[support transcripts](https://gurusharankumarram1.github.io/indicmask/use-support-transcripts/) and
[browser apps](https://gurusharankumarram1.github.io/indicmask/use-browser-apps/). The same steps work for any other text.

## Installation

The current version is 0.2.0. The API may change before 1.0; every change is
listed in the [changelog](CHANGELOG.md).

```bash
pip install indicmask    # Python 3.11+, with the indicmask command
npm install indicmask    # TypeScript for browsers and Node.js 22+
```

## Quick start

### Python

```python
from indicmask import Analyzer, Masker

text = "Mera aadhaar ४९८७ १२३४ ५६७९ hai, mobile +91 98765 43210."
findings = Analyzer().analyze(text)

assert [f.entity for f in findings] == ["AADHAAR", "PHONE"]
assert findings[0].value_in(text) == "४९८७ १२३४ ५६७९"

masked = Masker(strategy="partial").mask(text).text
assert masked == "Mera aadhaar XXXX XXXX ५६७९ hai, mobile +XX XXXXX X3210."
```

A finding holds the entity, the span, a score and the reasons for it, never the
value, so printing or logging findings is safe. Names after a cue and numbers
written as words are found too:

```python
from indicmask import Analyzer

text = "mera naam Sunita Devi hai, number nau aath saat chhe paanch chaar teen do ek shunya"
found = [(f.entity, f.value_in(text)) for f in Analyzer().analyze(text)]
assert found == [
    ("NAME", "Sunita Devi"),
    ("PHONE", "nau aath saat chhe paanch chaar teen do ek shunya"),
]
```

### TypeScript

The same API in the browser or Node.js, with the same results as Python:

```ts
import { Analyzer, Masker } from "indicmask";

const text = "Mera number 98765 43210 hai, PAN ABCPE1234F";
const entities = new Analyzer().analyze(text).map((f) => f.entity);
if (entities.join() !== "PHONE,PAN") throw new Error("Unexpected entities");

const masked = new Masker({ strategy: "partial" }).mask(text).text;
if (masked !== "Mera number XXXXX X3210 hai, PAN XXXXXX234F") throw new Error("Unexpected mask");

const secret = "an-example-secret-of-at-least-32-bytes";
const hashed = (await new Masker({ strategy: "hash", secret }).maskAsync(text)).text;
if (!hashed.includes("PAN_e5f2301b66f5")) throw new Error("Unexpected hash");
```

### Command line

```bash
echo "Mera mobile 98765 43210 hai" | indicmask mask --strategy partial
# Mera mobile XXXXX X3210 hai

indicmask scan app.log src/      # report findings; exit code 1 if any are found
indicmask scan --format sarif . > results.sarif
```

Reports show positions and partial previews only, never the values.

## Supported entities

| Entity | Example (synthetic) | Checked by | Needs a context word |
| --- | --- | --- | --- |
| `AADHAAR` | `2345 6789 0124` | Verhoeff check digit | no |
| `AADHAAR_VID` | `9876 5432 1012 3457` | Verhoeff check digit | yes |
| `PAN` | `ABCPE1234F` | holder type | no |
| `GSTIN` | `27AAPFU0939F1ZV` | state code, check character | no |
| `PHONE` | `+91 98765 43210` | Indian mobile prefix | no |
| `EMAIL` | `ravi@example.com` | | no |
| `UPI` | `ravi@okaxis` | handle format | no |
| `CARD` | `4111 1111 1111 1111` | Luhn | no |
| `IFSC` | `SBIN0001234` | | no |
| `BANK_ACCOUNT` | `123456789012345` | | yes |
| `VEHICLE` | `MH 12 AB 1234`, `22 BH 1234 AA` | state code | no |
| `DRIVING_LICENCE` | `MH12 20110012345` | state code, year | no |
| `VOTER_ID` | `ABC1234567` | | yes |
| `PASSPORT` | `K1234567` | | yes |
| `ABHA` | `12-3456-7890-1234` | | only the 14-digit form |
| `PINCODE` | `560001` | | yes |
| `DOB` | `24/11/1990`, `24 Nov 1990` | real date | yes |
| `NAME` | `Mr Ravi Kumar`, `mera naam Sunita Devi` | | a cue |

Context words count in English, Hindi and Hinglish ("aadhaar", "mera number",
"खाता संख्या"). Scores, recognizers and validators are listed in
[docs/entities.md](docs/entities.md).

## Masking strategies

| Strategy | `2345 6789 0124` becomes | Typical use |
| --- | --- | --- |
| `redact` | `[AADHAAR]` | logs, exports |
| `partial` | `XXXX XXXX 0124` | support screens |
| `pseudonym` | `<AADHAAR_1>` | reversible within one `Session`; prompts to AI models |
| `hash` | `AADHAAR_9b5b4c2830bf` | joining records without the value (HMAC-SHA256 with your secret) |
| `fake` | `6077 0781 6999` | test data: valid, same layout, never the input |

The same value gets the same placeholder, hash or fake value however it is
written: `98765 43210`, `+91-9876543210`, `९८७६५४३२१०` and "nau aath saat chhe
paanch chaar teen do ek shunya" are one phone number. `hash` and `fake` need a
secret of at least 32 bytes; the outputs above use the golden-corpus key.

## Performance and accuracy

On 31,504 samples from our synthetic generator, the default Python analyzer
found 5,128 exact matches in the Aadhaar, PAN, GSTIN and card group, with
one false positive and no missed labels. The results below are from one
Windows 11 laptop with an AMD Ryzen 3 3200U.

| Measure | Result |
| --- | --- |
| Precision and recall for Aadhaar, PAN, GSTIN and cards combined | 0.9998 and 1.0000 |
| Lowest group precision and recall among the other labelled groups | 0.9931 and 0.9989 |
| Findings in 53,732 words of generated clean text | 0 |
| Python `analyze` on a 956-byte support note (median) | 0.88 ms |
| TypeScript `analyze` in Node.js on the same note (median) | 0.22 ms |
| CLI masking on a 20 MiB log | 1.19 MiB/s, 25.6 MiB peak working set |

See the [benchmark method and group results](docs/benchmark.md). Test on
your own data before relying on these figures.

## Security

- Found values never appear in a finding's representation, in errors, in the
  library's log output or in command-line output. Only `value_in`,
  `to_dict(include_value=True)`, `Session.unmask` and `ProxyResult.answer`
  return them.
- Placeholders resolve only in the session that issued them, so one user cannot
  unmask another user's data.
- `hash` and `fake` use HMAC-SHA256 with your secret, so small value spaces
  such as phone numbers cannot be recovered by trying every value.
- Every regular expression is bounded and checked against catastrophic
  backtracking.

See [docs/security.md](docs/security.md) for the threat model, and
[SECURITY.md](SECURITY.md) to report a vulnerability.

## Limitations

- About 1 in 10 random 12-digit numbers passes the Aadhaar checksum. Use
  context words or `Analyzer(require_context={"AADHAAR"})` where that matters.
- Names are found only after a cue: an honorific ("Mr", "Smt", "श्री"), a
  self-introduction ("mera naam") or a form field ("Name:", "नाम:").
- Word lists exist for English, Hindi and Hinglish only.
- Fake values are valid identifiers and can belong to a real person; use them
  only as test data.
- The TypeScript package has no plugins, custom recognizers, `mask_record`,
  logging filter or command-line tool.

All limitations are listed in [docs/limitations.md](docs/limitations.md).

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md).

## License

Licensed under the [Apache License 2.0](LICENSE).

indicmask reduces the risk of exposing personal data. It is not legal advice
and is not a compliance product: using it does not by itself make any system
compliant with a law or regulation.
