# Adding a recognizer or language

Detection rules live in the shared spec under `spec/`. Both packages load
generated copies of it, so a new recognizer is written once and must then pass
the same golden corpus in Python and TypeScript. Adding one takes four steps.

## 1. Spec entry

Add an entry to `spec/recognizers.json`:

```json
{
  "id": "ifsc.default",
  "entity": "IFSC",
  "pattern": "(?<![A-Za-z0-9])[A-Z]{4}0[A-Z0-9]{6}(?![A-Za-z0-9])",
  "flags": [],
  "group": 0,
  "trigger": "upper_run",
  "base_score": 0.6,
  "validator": null,
  "postprocess": null,
  "context_key": "IFSC",
  "max_len": 11,
  "requires_context": false
}
```

- `pattern` runs on normalized text (ASCII digits, plain spaces). It must stay
  in the subset that Python `re` and JavaScript `RegExp` treat alike: bounded
  quantifiers only (`{m,n}`, never `*` or `+` on a group), no backreferences,
  no inline flags such as `(?i)`, and explicit boundaries like
  `(?<![A-Za-z0-9])` instead of `\b`. Variable-width parts that can match the
  same characters, such as `[0-9]{0,9}[0-9]{0,9}`, need a part between them
  that neither can match. Every match must contain a digit or an `@`. The spec
  tests reject anything else.
- `flags` may hold `IGNORECASE`; nothing else.
- `trigger` is `digits`, `at_sign` or `upper_run`: the recognizer is skipped
  when the text has none.
- `max_len` is the longest match; streaming uses it to size the overlap
  between chunks.
- `requires_context: true` means the recognizer reports nothing unless a
  context word for `context_key` is near. Add the context words to the
  `context` lists in `spec/lexicon/*.json` (English, Hindi, Hinglish).
- A new entity also needs canonical-value and masking rules in both packages
  (`masking.py` / `_fakes.py`, `canonical.ts` / `fakes.ts`).

## 2. Validator (both languages, if new)

If the identifier has a check digit or another rule beyond its shape, add a
validator with the same name in:

- `python/src/indicmask/validators.py` (the `VALIDATORS` mapping), and
- `ts/src/validators.ts` (the `VALIDATORS` object),

and set `"validator"` in the spec entry. A validator receives the matched,
normalized text and returns true or false. Shared data such as state codes or
month names belongs in `spec/validators.json` under `data`, not in code.

## 3. Validator vectors

Add the validator to `spec/validators.json` under `validators`, with a short
description and synthetic `valid` and `invalid` values, including the near
misses you want to reject (a broken check digit, a wrong letter, a value one
digit too long). Both test suites run every vector against their validator.

## 4. Golden cases

Add cases to `spec/golden/` (one JSON object per line): the entity found in
plain text, in Hindi and Hinglish sentences, with Indic digits, inside logs
and JSON, and the near misses that must not be found. Cases in
`masking.jsonl` also record the masked output of every strategy. The format
is described under [Golden case format](#golden-case-format) below.

## Then

```bash
make sync-spec                   # copy spec/ into both packages
make docs                        # regenerate docs/entities.md
python scripts/gen_parity.py     # regenerate the Python/TypeScript parity cases
make check
```

Update `CHANGELOG.md`: a new recognizer changes what is detected, which is at
least a minor version. All values in tests and examples must be synthetic.

## Language words

Context words, name cues, stopwords and the other word lists are data in
`spec/lexicon/<language>.json`, one file per language (`en`, `hi`,
`hinglish`), checked against `spec/lexicon.schema.json`:

| List | Used for |
| --- | --- |
| `context` | words near a value that raise its score, per entity |
| `honorifics` | name cues such as `Mr`, `Smt`, `श्री` |
| `name_cues` | self-introductions and form fields that come before a name |
| `stopwords` | words that end a name |
| `non_names` | words that, right after a cue, show it is not followed by a name |
| `business_words` | shop and company terms that suppress a candidate person name |
| `place_words` | optional place and institution terms that suppress a candidate person name |
| `place_suffixes` | optional place words matched after another word at the end of a field |

Number words for transcript mode are in `spec/numbers/<language>.json`.

To add words or a language:

1. Edit the lists. For a new language, copy an existing file; Python loads
   every file in the folder, and TypeScript needs an import in
   `ts/src/spec.ts`.
2. Add golden cases that show the effect, including text that must not be
   detected.
3. A word list is loaded only when its `review` field is `approved`. Ask a
   fluent speaker of the language to check the words before setting it.
4. Run `make sync-spec`, `python scripts/gen_parity.py` and `make check`.

## Golden case format

Exact expected findings for both engines. Every case must pass in Python and
in TypeScript.

Each `*.jsonl` file holds one case per line:

```json
{
  "id": "entities-001",
  "tags": ["aadhaar", "detect"],
  "options": { "profile": "balanced" },
  "text": "Mera aadhaar 2345 6789 0124 hai",
  "expect": [
    { "entity": "AADHAAR", "start": 13, "end": 27, "value": "2345 6789 0124" }
  ]
}
```

- `id`: unique; starts with the file name.
- `options` (optional): analyzer options `profile`, `transcript`, `threshold`,
  `entities`, `exclude`, `require_context`.
- `expect`: every finding, sorted by `start`. An empty list means nothing may be
  found.
- `start` and `end` count Unicode code points, as Python string indices do.
  The TypeScript runner converts them to UTF-16 indices.
- `value` repeats `text[start:end]` so a reviewer can read the case; a test
  checks that it matches.

Cases in `masking.jsonl` also carry `masked`: the expected output of each
masking strategy for the case text, with the analyzer options of the case.
An optional `masker` object holds extra Masker options (`keep_categories`).
`pseudonym` starts with a new session; `hash` and `fake` use the synthetic
key `indicmask-golden-corpus-secret-not-for-real-data` (UTF-8), so both
engines must produce exactly the same hashes and fake values.

```json
{
  "id": "masking-001",
  "tags": ["aadhaar", "masking", "detect"],
  "text": "Mera aadhaar 2345 6789 0124 hai",
  "expect": [{ "entity": "AADHAAR", "start": 13, "end": 27, "value": "2345 6789 0124" }],
  "masked": { "redact": "Mera aadhaar [AADHAAR] hai", "partial": "...", "pseudonym": "...", "hash": "...", "fake": "..." }
}
```

All values are synthetic test data. When a bug is fixed, add a case for it to
`spec/golden/regressions.jsonl`.
