# indicmask (JavaScript / TypeScript)

Find and mask Indian personal data in text: chats, logs, records, text
transcripts and prompts sent to AI models, entirely in the browser or in
Node.js. It is built for how people in India actually write, including Hindi,
Hinglish, Indic digits and numbers written as words.

The current version is 0.1.0. The API may change before 1.0; every change is
listed in the changelog.

## Install

indicmask is not yet published on npm; a package is planned. Until then, build
it from a clone of the source repository (Node.js 22+):

```bash
git clone https://github.com/gurusharankumarram1/indicmask.git
cd indicmask/ts
npm ci
npm run build
npm pack        # creates indicmask-0.1.0.tgz
```

and add the file to your project with
`npm install <path-to-indicmask>/ts/indicmask-0.1.0.tgz`.

ESM only, with type definitions. Runs in Node.js 22+ and modern browsers
(Chrome and Edge 94+, Firefox 91+, Safari 16.4+). No runtime dependencies; the
rules are compiled into the package, so nothing is loaded at run time and no
text ever leaves the page.

## Quick start

```ts
import { Analyzer, Masker } from "indicmask";

const text = "Mera number 98765 43210 hai, PAN ABCPE1234F. Mera naam Sunita Devi.";

const found = new Analyzer().analyze(text).map((f) => [f.entity, f.valueIn(text)]);
console.log(found); // [["PHONE", "98765 43210"], ["PAN", "ABCPE1234F"], ["NAME", "Sunita Devi"]]

const masked = new Masker({ strategy: "partial" }).mask(text).text;
if (masked !== "Mera number XXXXX X3210 hai, PAN XXXXXX234F. Mera naam S. D..") {
  throw new Error(masked);
}

// hash and fake use Web Crypto (HMAC-SHA256), which is asynchronous.
const secret = "an-example-secret-of-at-least-32-bytes";
const hashed = (await new Masker({ strategy: "hash", secret }).maskAsync("PAN ABCPE1234F")).text;
if (hashed !== "PAN PAN_e5f2301b66f5") throw new Error(hashed);
```

The same text gives exactly the same findings, hashes and fake values as the
Python package with the same secret.

## Privacy proxy for AI models

```ts
import { PrivacyProxy, Session } from "indicmask";

async function callModel(prompt: string, instruction: string): Promise<string> {
  // Send `instruction` as the system message and `prompt` as the user message.
  return "Sure, I will call <PHONE_1>.";
}

const proxy = new PrivacyProxy();
const session = new Session({ ttlSeconds: 3600 }); // one session per end user
const result = await proxy.ask("Call me on 98765 43210", callModel, { session });
if (result.answer !== "Sure, I will call 98765 43210.") throw new Error("unexpected answer");

// Streamed answers: placeholders split across chunks are restored.
let streamed = "";
for await (const part of proxy.stream("Call 98765 43210", (prompt) => [
  "Calling <PHO",
  "NE_1> now",
])) {
  streamed += part;
}
if (streamed !== "Calling 98765 43210 now") throw new Error(streamed);
```

## API summary

| Export                    | Description                                                                                                                                                                                                                    |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Analyzer`                | `new Analyzer({ threshold, profile, transcript, entities, exclude, requireContext, maxInputChars })`; `analyze(text)`, `analyzeStream(chunks)`, `supportedEntities`                                                            |
| `Finding`                 | `entity`, `start`, `end` (string indices), `score`, `reasons`, `recognizerId`; `valueIn(text)`, `toDict({ includeValue, text })`                                                                                               |
| `Masker`                  | `new Masker({ analyzer, strategy, perEntity, secret, label, keepCategories })`; `mask(text, { session })` for `redact`, `partial`, `pseudonym`; `maskAsync(text, { session })` for every strategy, including `hash` and `fake` |
| `Session`                 | `new Session({ maxEntries, ttlSeconds })`; `unmask(text)`, `unresolvedTokens`, `clear()`, `size`                                                                                                                               |
| `PrivacyProxy`            | `new PrivacyProxy(masker?)`; `ask(prompt, llmFn, { session })`, `stream(prompt, llmStreamFn, { session })`                                                                                                                     |
| `PLACEHOLDER_INSTRUCTION` | The instruction the proxy sends to the model                                                                                                                                                                                   |
| Errors                    | `IndicMaskError`, `ConfigurationError`, `InputTooLargeError`, `SpecValidationError`                                                                                                                                            |
| `VERSION`                 | Package version string                                                                                                                                                                                                         |

## What this package includes

| Included                                                                       | Not included (Python package only)                    |
| ------------------------------------------------------------------------------ | ----------------------------------------------------- |
| Detection of every entity, with context scoring in English, Hindi and Hinglish | Plugins and custom recognizers                        |
| Normalization profiles `strict`, `balanced`, `paranoid`                        | `mask_record` for records and table rows              |
| Names after cues, numbers written as words (transcript mode)                   | The logging filter                                    |
| Streaming analysis (`analyzeStream`)                                           | The `indicmask` command-line tool and pre-commit hook |
| All five masking strategies, sessions, the privacy proxy (async and streaming) |                                                       |

## Differences from the Python package

The same text gives the same findings, hashes and fake values in both
packages. The API follows JavaScript conventions:

- **Offsets are JavaScript string indices** (UTF-16 code units), so
  `text.slice(f.start, f.end)` is the value. Python counts code points, so the
  numbers differ for text with characters outside the Basic Multilingual Plane,
  such as emoji. Counts that decide a result (the distance between a context
  word and a value, `maxInputChars`) count code points in both packages, so
  the findings themselves are the same.
- **`hash` and `fake` need `maskAsync`.** They use Web Crypto, which is
  asynchronous; `mask` refuses a masker that uses them.
- **No `secret: "env"`.** Browsers have no environment variables, so pass the
  key itself: a string (UTF-8) or a `Uint8Array` of at least 32 bytes.
- **A missing secret warns once per Masker.** Without a secret, `hash` and
  `fake` use a random key for this page or process only, so their output
  changes between runs; each Masker that would use it calls `console.warn`
  once, where Python emits a `UserWarning`.
- Options are one object with camelCase names (`requireContext`,
  `maxInputChars`, `perEntity`, `keepCategories`).

Other notes:

- A finding never holds the value: `valueIn(text)` reads it from the text you
  analyzed, and `JSON.stringify(finding)` leaves it out.
- Fake values are valid identifiers and can belong to a real person; use them
  only as test data.

## More

Full documentation, the Python package and the command-line tool are described
in the project root `README.md` and the `docs/` folder of the source repository:
<https://github.com/gurusharankumarram1/indicmask>.

indicmask reduces the risk of exposing personal data. It is not legal advice and
does not by itself make any system compliant with a law or regulation.

## License

Apache-2.0
