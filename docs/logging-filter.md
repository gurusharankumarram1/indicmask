# Logging filter

`PIIRedactingFilter` is a filter for Python's `logging` module. It masks the
message, the exception text and the stack text of every record before a
handler writes it.

Add it to handlers, not loggers: a filter on a logger does not see records
from its child loggers, while a filter on a handler sees every record the
handler writes.

```python
import logging

from indicmask import PIIRedactingFilter

handler = logging.StreamHandler()
handler.addFilter(PIIRedactingFilter())
logger = logging.getLogger("payments")
logger.addHandler(handler)

record = logger.makeRecord(
    "payments", logging.WARNING, "app.py", 1, "payment failed for %s", ("ramesh.k@okaxis",), None
)
handler.filter(record)
assert record.getMessage() == "payment failed for [UPI]"
```

## Choosing a strategy

The filter redacts by default. Pass a `Masker` for another strategy:

```python
import logging

from indicmask import Masker, PIIRedactingFilter

handler = logging.StreamHandler()
handler.addFilter(PIIRedactingFilter(Masker(strategy="partial")))

record = logging.LogRecord(
    "app", logging.INFO, "app.py", 1, "otp sent to %s", ("98765 43210",), None
)
handler.filter(record)
assert record.getMessage() == "otp sent to XXXXX X3210"
```

## Failing closed

If masking fails, the message becomes `[indicmask: redaction failed]` and the
exception and stack texts are removed. The filter never raises and never drops
a record, so logging keeps working and nothing unmasked is written.

The filter masks the message, the exception text and the stack text. Fields
passed with `extra=`, values that a formatter adds later and output that your
code writes outside `logging` are not masked.
