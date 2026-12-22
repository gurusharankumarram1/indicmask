# Masking strategies

A `Masker` replaces every finding. Choose one strategy, and optionally a
different one per entity.

| Strategy | Example | Notes |
| --- | --- | --- |
| `redact` | `[AADHAAR]` | the label can be changed with `label="[{entity}]"` |
| `partial` | `XXXX XXXX 0124` | keeps the last 4 characters when there are 10 or more, otherwise the last 2; email and UPI keep the first character and the domain; names keep initials |
| `pseudonym` (default) | `<AADHAAR_1>` | reversible inside a `Session` only, see [Sessions](sessions-and-proxy.md) |
| `hash` | `AADHAAR_7c1e9a04d2b3` | HMAC-SHA256 of the canonical value with your secret |
| `fake` | `9575 8597 2141` | a valid value of the same kind and layout, the same for the same value and secret |

```python
from indicmask import Masker

text = "Ravi ka mobile 98765 43210 aur aadhaar 2345 6789 0124 hai"

partial = Masker(strategy="partial").mask(text)
assert partial.text == "Ravi ka mobile XXXXX X3210 aur aadhaar XXXX XXXX 0124 hai"
assert dict(partial.stats) == {"PHONE": 1, "AADHAAR": 1}

mixed = Masker(strategy="redact", per_entity={"PHONE": "partial"}).mask(text)
assert mixed.text == "Ravi ka mobile XXXXX X3210 aur aadhaar [AADHAAR] hai"
```

`mask` returns a `MaskResult` with the masked `text`, the `findings` (spans in
your input) and `stats`, the number of findings per entity.

## Choosing a strategy

- **Logs and exports:** `redact`. Nothing about the value remains.
- **Screens where people check a value:** `partial`.
- **Prompts to language models:** `pseudonym` with a session, so the answer
  can be restored. See [Sessions and the privacy proxy](sessions-and-proxy.md).
- **Joining or counting records without the values:** `hash`. The same value
  always gives the same hash for the same secret.
- **Test data:** `fake`. Fake values are valid identifiers, so test data keeps
  passing validation.

## The same value gets the same replacement

Placeholders, hashes and fake values depend only on the canonical value, so the
same value gets the same replacement however it is written: with spaces or
`+91`, in Devanagari digits or as spoken words.

```python
from indicmask import Masker

text = (
    "98765 43210, +91-9876543210, ९८७६५४३२१० aur mera number "
    "nau aath saat chhe paanch chaar teen do ek shunya"
)
masked = Masker().mask(text).text
assert masked == "<PHONE_1>, <PHONE_1>, <PHONE_1> aur mera number <PHONE_1>"
```

## Secrets for hash and fake

`hash` and `fake` need a secret of at least 32 bytes. In Python, pass it as
`secret=`, or pass `secret="env"` to read it from the `INDICMASK_SECRET`
environment variable. Without a secret they use a random key that lasts only
as long as the process, and the Masker warns about it. The secret never
appears in a representation or an error.

```python
import re

from indicmask import Masker

secret = "an-example-secret-of-at-least-32-bytes"
hashed = Masker(strategy="hash", secret=secret).mask("PAN ABCPE1234F").text
assert re.fullmatch("PAN PAN_[0-9a-f]{12}", hashed)

fake = Masker(strategy="fake", secret=secret).mask("mobile 98765 43210").text
assert re.fullmatch("mobile [6-9][0-9]{4} [0-9]{5}", fake)
assert fake != "mobile 98765 43210"
```

Keep the secret out of source code and rotate it like any other key. Hashes
made with different secrets cannot be compared.

## Fake values

Fake values pass their checksums and keep the layout of the original. They are
meant for test data: a fake identifier can belong to a real person. Fake email
addresses always end in `@example.com` and fake UPI IDs in `@example`.

By default a fake reveals nothing about the original beyond its layout: state
codes, the card network digit and the PAN holder type are drawn at random.
`Masker(strategy="fake", keep_categories=True)` copies those parts from the
original for more realistic test data, which reveals the state, card network
and holder type.

## Masking records

`mask_record` (Python) masks fields of a mapping. A rule names the entity of
the whole field, which works for columns without context words, or is
`"detect"` to analyze the field's text. Other fields are copied unchanged.

```python
from indicmask import Masker

record = {"name": "Ramesh Kumar", "mobile": 9876543210, "note": "PAN ABCPE1234F", "city": "Pune"}
rules = {"name": "NAME", "mobile": "PHONE", "note": "detect"}

masked = Masker(strategy="redact").mask_record(record, rules=rules)
assert masked == {"name": "[NAME]", "mobile": "[PHONE]", "note": "PAN [PAN]", "city": "Pune"}
```

## In TypeScript

`mask` handles `redact`, `partial` and `pseudonym`. `hash` and `fake` use Web
Crypto, which is asynchronous, so they need `maskAsync`:

```ts
import { Masker } from "indicmask";

const secret = "an-example-secret-of-at-least-32-bytes";
const hashed = (await new Masker({ strategy: "hash", secret }).maskAsync("PAN ABCPE1234F")).text;
if (hashed !== "PAN PAN_e5f2301b66f5") throw new Error("Unexpected hash");

const partial = new Masker({ strategy: "partial" }).mask("PAN ABCPE1234F").text;
if (partial !== "PAN XXXXXX234F") throw new Error("Unexpected preview");
```

Both packages give the same hashes and fake values for the same secret.
