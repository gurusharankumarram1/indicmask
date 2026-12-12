# Application logs

Personal data reaches logs through request bodies, error messages and stack
traces. Mask it before a handler writes the record, so the values indicmask
finds do not reach a file, a terminal or a log service.

## Python logging

Add `PIIRedactingFilter` to every handler, including handlers your framework
adds to its own loggers. It masks the message, the exception text and the
stack text.

```python
import io
import logging

from indicmask import PIIRedactingFilter

stream = io.StringIO()
logging.basicConfig(stream=stream, level="INFO", format="%(levelname)s %(message)s", force=True)
for handler in logging.getLogger().handlers:
    handler.addFilter(PIIRedactingFilter())

log = logging.getLogger("payments")
log.info("refund to %s for PAN %s", "ravi@okaxis", "ABCPE1234F")
try:
    raise ValueError("card 4111 1111 1111 1111 declined")
except ValueError:
    log.exception("charge failed")

output = stream.getvalue()
assert "INFO refund to [UPI] for PAN [PAN]" in output
assert "ValueError: card [CARD] declined" in output
```

## Following one customer through the logs

With the `hash` strategy, the same value gets the same token in every line,
even when it is written differently, so you can still follow one customer
without storing the value:

```python
from indicmask import Masker

secret = "an-example-secret-of-at-least-32-bytes"  # load it from your secret store
masker = Masker(strategy="hash", secret=secret)

first = masker.mask("login by 98765 43210").text
second = masker.mask("refund to +91-9876543210").text
assert first == "login by PHONE_c78716b15586"
assert second == "refund to PHONE_c78716b15586"
```

Pass the same `Masker` to the filter with `PIIRedactingFilter(masker)`. Keep
the secret out of the code and the logs: anyone with it can test whether a
guessed number is in your logs.

## TypeScript

Mask each line before it goes to `console` or your log shipper:

```ts
import { Masker } from "indicmask";

const masker = new Masker({ strategy: "redact" });
const written: string[] = [];

function logLine(message: string): void {
  written.push(masker.mask(message).text); // console.log or your log shipper
}

logLine("otp sent to 98765 43210");
if (written[0] !== "otp sent to [PHONE]") throw new Error(written[0]);
```

## Log files you already have

`mask` and `scan` read a file you name as a stream, whatever its size:

```bash
indicmask mask app.log --out app-masked.log
indicmask scan app.log
```

When `scan` walks a folder, it skips files larger than 10 MiB and returns exit
code 3; raise the limit with `--max-file-size`. See [CLI](cli.md#scan).

## Limits

- Fields passed with `extra=`, text a formatter adds and output written
  outside `logging` are not masked. See [Logging filter](logging-filter.md).
- Only the values indicmask finds are masked; see
  [Limitations](limitations.md).
