# Security design

indicmask handles the data it is meant to protect, so the library itself must
not become a place where that data leaks. This page lists the threats the
design addresses and how. To report a vulnerability, see
the [security policy](https://github.com/gurusharankumarram1/indicmask/blob/main/SECURITY.md).

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Found values leaking through representations, errors, logs or command-line output | A `Finding` stores the entity, span, score and reasons, never the value. Errors describe the problem without quoting input. The CLI prints positions and a partial preview only. Canary tests plant synthetic values and check every representation, error, log line and output format. |
| Evasion: zero-width characters, soft hyphens, direction marks, Unicode spaces, spaced digits, other digit scripts, look-alike letters | Normalization maps Indic and full-width digits to ASCII and every Unicode space to a plain space, and removes invisible format characters between digits in every profile; `balanced` joins separated digits whose count fits an identifier; `paranoid` also reads `O`, `l`, `S`, `B` as digits in mostly-digit runs. Each has golden cases for detection and non-detection. |
| One user unmasking another user's data | Placeholders resolve only in the `Session` that issued them; there is no global store and nothing is written to disk. Before masking, placeholder-shaped text in the input is reserved, so `<PHONE_3>` typed by a user can never be issued and later turned into someone's number. |
| A placeholder split across streamed chunks | The streaming restorer holds back text from the last `<` while it can still become a placeholder (at most 43 characters) and restores it once complete. Tests split at every position. |
| Brute-forcing hashed values (the phone number space is small) | `hash` and `fake` use HMAC-SHA256 with a secret of at least 32 bytes. Without a secret the key is random for the process or page and a warning is given; the key never appears in a representation, error or pickle. |
| Fake values matching a real person | Fakes are drawn again until their canonical value differs from the input; emails always use `@example.com` and UPI IDs `@example`; the documentation says fakes are for test data only. |
| Regular-expression denial of service | Every pattern uses only bounded quantifiers, no backreferences, no inline flags and explicit boundaries. A static check rejects unsafe patterns (custom recognizers raise `UnsafePatternError`), a third-party checker runs in `make audit`, and timing tests run every recognizer on adversarial 100 KB inputs in both packages. |
| Huge inputs | `analyze` refuses input over `max_input_chars` (10 million characters by default) instead of truncating it; `analyze_stream` and the CLI process unlimited input in bounded zones with constant memory. Transcript runs are capped at 40 tokens. |
| Malicious or broken plugins | Plugin results are validated (entity, offsets, score); a plugin that raises produces an error that names the plugin, not the input. |
| Supply chain | Zero runtime dependencies in both packages. Development dependencies are pinned, audited (`pip-audit`, `npm audit`) and limited to an approved list; versions younger than 7 days are not taken except reviewed security fixes. |

## The only ways to get a value back

- `finding.value_in(text)` and `finding.valueIn(text)`: read it from the text
  you analyzed.
- `finding.to_dict(include_value=True, text=...)` and
  `finding.toDict({ includeValue: true, text })`.
- `Session.unmask(...)`: only for placeholders that session issued.
- `ProxyResult.answer`: the model's answer with values restored (left out of
  the representation in Python and of JSON and inspection in TypeScript).

## Secure defaults

- The default masking strategy is `pseudonym`; the CLI defaults to `redact`.
- The CLI refuses `hash` and `fake` without a secret, so its output never
  depends on a random key.
- The logging filter fails closed: when masking fails the record says
  `[indicmask: redaction failed]`, and the filter never raises.
- No `eval`, `exec`, `pickle` of untrusted data or `shell=True`; allowlist
  hashes are compared in constant time.
- No network access or telemetry in either package; the TypeScript package has
  no Node.js APIs and runs entirely in the browser page.

## Limits of protection

indicmask reduces the risk of exposing personal data; it does not guarantee
that every piece of personal data is found. Names without a cue, numbers that
look like other numbers and data in other languages can be missed. Use it as
one layer of protection, not as the only one. It is not legal advice and does
not by itself make a system compliant with any law.
