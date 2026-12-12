# Data exports and analytics

Exports for analytics, vendors or test environments rarely need the real
phone numbers or account numbers, but they often need to count or join by
them. Replace each value with a keyed hash: the same value always gets the
same token, so joins and counts still work.

## Name the columns

In a table, a value often stands alone, without the context words that
detection needs: a bare account number, or a name without a cue such as
"Name:", is not found in running text. Name the entity of such columns with
`mask_record` (Python), and use `"detect"` for free-text columns. Columns not
named in `rules` are copied unchanged, so list every column that can hold
personal data:

```python
import csv
import io

from indicmask import Masker

secret = "an-example-secret-of-at-least-32-bytes"  # load it from your secret store
masker = Masker(strategy="hash", secret=secret)

header = "name,mobile,account,notes,city\n"
orders = io.StringIO(header + "Ramesh Kumar,9876543210,123456789012345,PAN ABCPE1234F,Pune\n")
rules = {"name": "NAME", "mobile": "PHONE", "account": "BANK_ACCOUNT", "notes": "detect"}
(order,) = [masker.mask_record(row, rules=rules) for row in csv.DictReader(orders)]

assert order["mobile"] == "PHONE_c78716b15586"
assert order["account"].startswith("BANK_ACCOUNT_")
assert order["notes"] == "PAN PAN_e5f2301b66f5"
assert order["city"] == "Pune"
```

## Join two exports

A value gets the same hash however its digits are written, such as
`9876543210` and `+91 98765 43210`, so exports from different systems still
join:

```python
import csv
import io

from indicmask import Masker

secret = "an-example-secret-of-at-least-32-bytes"
masker = Masker(strategy="hash", secret=secret)

tickets = io.StringIO("phone,issue\n+91 98765 43210,refund pending\n")
(ticket,) = [masker.mask_record(row, rules={"phone": "PHONE"}) for row in csv.DictReader(tickets)]

assert ticket["phone"] == "PHONE_c78716b15586"  # the same token as the order's mobile column
assert ticket["issue"] == "refund pending"
```

Use one secret for every export you want to join. Hashes made with different
secrets do not match, which also keeps exports for different vendors apart.

## Whole files

The command line masks a file as text, without columns. It finds what
running-text detection finds, so prefer `mask_record` for tables with bare
names or account numbers:

```bash
INDICMASK_SECRET=... indicmask mask export.csv --strategy hash --out export-hashed.csv
```

## Test data

For a test database that needs realistic values, the `fake` strategy writes
valid values with the same layout. A fake value can belong to a real person,
so use it only as test data. See [Masking strategies](masking.md).

## Limits

- A rule does not check the value: `N/A` and `unknown` in a `PHONE` column
  get the same hash. Clean such values before you count or join.
- Anyone with the secret can check whether a guessed value is in an export.
  Keep the secret in your secret store, never next to the export.
- `mask_record` is in the Python package only.
