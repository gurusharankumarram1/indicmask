# TypeScript package

The TypeScript package runs entirely in the browser or in Node.js 22+. It has
the same detection and masking as the Python package and gives the same
results: every golden case and thousands of generated cases are checked
against the Python package, including hash and fake values for the same
secret. It has no dependencies, uses no Node.js APIs and makes no network
requests; the rules are compiled into the package, so no text leaves the page.

See [Getting started](getting-started.md) for building and installing it.

```ts
import { Analyzer, Masker, Session } from "indicmask";

const text =
  "Mera aadhaar ४९८७ १२३४ ५६७९ hai, mobile nau aath saat chhe paanch chaar teen do ek shunya";
const analyzer = new Analyzer({ profile: "balanced", transcript: "auto" });
const entities = analyzer.analyze(text).map((f) => f.entity);
if (entities.join() !== "AADHAAR,PHONE") throw new Error("Unexpected entities");

const session = new Session();
const safe = new Masker({ analyzer }).mask(text, { session }).text;
if (safe !== "Mera aadhaar <AADHAAR_1> hai, mobile <PHONE_1>") throw new Error("Unexpected mask");
if (session.unmask(safe) !== text) throw new Error("unmask failed");

const secret = "an-example-secret-of-at-least-32-bytes";
const fake = (await new Masker({ strategy: "fake", secret }).maskAsync("mobile 98765 43210")).text;
if (!/^mobile [6-9][0-9]{4} [0-9]{5}$/u.test(fake)) throw new Error("Unexpected format");
```

## Scope

| Included | Python package only |
| --- | --- |
| Detection of every entity, with context words in English, Hindi and Hinglish | Plugins and custom recognizers |
| Normalization profiles `strict`, `balanced`, `paranoid` | `mask_record` for records and table rows |
| Names after cues and transcript mode | The logging filter |
| Streaming analysis (`analyzeStream`) | The command-line tool and pre-commit hook |
| All five masking strategies, sessions and the privacy proxy | |

## API

| Export | Description |
| --- | --- |
| `Analyzer` | `new Analyzer({ threshold, profile, transcript, entities, exclude, requireContext, maxInputChars })`; `analyze(text)`, `analyzeStream(chunks)`, `supportedEntities` |
| `Finding` | `entity`, `start`, `end`, `score`, `reasons`, `recognizerId`; `valueIn(text)`, `toDict({ includeValue, text })` |
| `Masker` | `new Masker({ analyzer, strategy, perEntity, secret, label, keepCategories })`; `mask(text, { session })`, `maskAsync(text, { session })` |
| `Session` | `new Session({ maxEntries, ttlSeconds })`; `unmask(text)`, `unresolvedTokens`, `clear()`, `size` |
| `PrivacyProxy` | `new PrivacyProxy(masker?)`; `ask(prompt, llmFn, { session })`, `stream(prompt, llmStreamFn, { session })` |
| `PLACEHOLDER_INSTRUCTION` | The instruction for the model |
| Errors | `IndicMaskError`, `ConfigurationError`, `InputTooLargeError`, `SpecValidationError` |
| `VERSION` | Package version |

## Differences from the Python package

| Python | TypeScript |
| --- | --- |
| keyword arguments (`threshold=0.6`, `require_context=...`) | one options object with camelCase names (`{ threshold: 0.6, requireContext: [...] }`) |
| `analyze_stream(chunks)` | `analyzeStream(chunks)` |
| `Masker.mask` for every strategy | `mask` for `redact`, `partial` and `pseudonym`; `maskAsync` for every strategy, because Web Crypto is asynchronous |
| `secret="env"` reads `INDICMASK_SECRET` | pass the key itself: a string (UTF-8) or a `Uint8Array` of at least 32 bytes |
| a missing secret gives a `UserWarning` | a missing secret calls `console.warn` once per Masker |
| `PrivacyProxy.ask`, `aask`, `stream` | `ask` and `stream`, both asynchronous |
| offsets count code points | offsets are string indices (UTF-16 code units), so `text.slice(f.start, f.end)` is the value |

Character counts that decide a result, such as the distance between a context
word and a value or `maxInputChars`, count code points in both packages, so
text with emoji gives the same findings. Only the offsets differ.

A finding never holds the value: `valueIn(text)` reads it from the text you
analyzed, and `JSON.stringify(finding)` leaves it out.

## Browser support

The package is ESM only, with type definitions. It runs in Node.js 22+ and in
current browsers (Chrome and Edge 94+, Firefox 91+, Safari 16.4+). A headless
browser test runs the golden cases, every masking strategy and streaming in
Edge or Chrome. The [demo](demo.md) runs the package in your browser.
