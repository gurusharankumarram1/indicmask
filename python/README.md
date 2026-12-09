# indicmask (Python)

Find and mask Indian personal data in text: chats, logs, records, text
transcripts and prompts sent to AI models. It is built for how people in India
actually write, including Hindi, Hinglish, Indic digits and numbers written as
words.

The current version is 0.1.0. The API may change before 1.0; every change is
listed in the changelog.

## Install

indicmask is not yet published on PyPI or npm; packages are planned. Until
then, install it from a clone of the source repository:

```bash
git clone https://github.com/gurusharankumarram1/indicmask.git
cd indicmask
pip install ./python
```

Requires Python 3.11 or newer. The package has no runtime dependencies and
installs the `indicmask` command-line tool.

## Quick start

```python
from indicmask import Analyzer

text = "Mera PAN ABCPE1234F hai aur UPI ramesh.k@okaxis"
findings = Analyzer().analyze(text)

assert [(f.entity, f.value_in(text)) for f in findings] == [
    ("PAN", "ABCPE1234F"),
    ("UPI", "ramesh.k@okaxis"),
]
print([f.to_dict() for f in findings])  # spans, scores and reasons; no values
```

Mask it, or replace it with placeholders that only your session can reverse:

```python
from indicmask import Masker, Session

text = "Mera PAN ABCPE1234F hai aur UPI ramesh.k@okaxis"
assert Masker(strategy="redact").mask(text).text == "Mera PAN [PAN] hai aur UPI [UPI]"

session = Session()
safe = Masker().mask(text, session=session).text
assert safe == "Mera PAN <PAN_1> hai aur UPI <UPI_1>"
assert session.unmask(safe) == text
```

## API summary

| Name | Description |
|---|---|
| `Analyzer(...)` | Finds personal data; options `threshold`, `profile`, `transcript`, `entities`, `exclude`, `require_context`, `plugins`, `max_input_chars`. |
| `Analyzer.analyze(text)` | Findings sorted by position, with spans into `text`. |
| `Analyzer.analyze_stream(chunks)` | Findings for text given in chunks, with bounded memory. |
| `Analyzer.supported_entities` | Entity names this analyzer reports. |
| `Finding` | `entity`, `start`, `end`, `score`, `reasons`, `recognizer_id`; `value_in(text)`, `to_dict()`. |
| `Masker(analyzer=None, *, strategy, per_entity, secret, label, keep_categories)` | Masks findings with `redact`, `partial`, `pseudonym`, `hash` or `fake`. |
| `Masker.mask(text, *, session=None)` | `MaskResult` with `text`, `findings` and `stats`. |
| `Masker.mask_record(record, *, rules, session=None)` | Copy of a mapping with the named fields masked. |
| `Session(*, max_entries, ttl_seconds)` | Issues placeholders; `unmask(text)`, `unresolved_tokens`, `clear()`. |
| `PrivacyProxy(masker=None)` | `ask`, `aask` and `stream` around your model function; `ProxyResult`; `PLACEHOLDER_INSTRUCTION`. |
| `PIIRedactingFilter(masker=None)` | Logging filter that masks records and fails closed. |
| `PatternRecognizer` | Custom regex recognizer, checked for ReDoS safety. |
| `indicmask scan / mask / entities / version` | Command-line tool; also `python -m indicmask`. |
| `RecognizerPlugin`, `RawFinding` | Interface for extra recognizers. |
| `IndicMaskError` and subclasses | `InputTooLargeError`, `ConfigurationError`, `SpecValidationError`, `UnsafePatternError`. |
| `indicmask.__version__` | Installed package version. |

## More

Full documentation, the TypeScript package and the command-line tool are
described in the project root `README.md` and the `docs/` folder of the source
repository: <https://github.com/gurusharankumarram1/indicmask>.

indicmask reduces the risk of exposing personal data. It is not legal advice and
does not by itself make any system compliant with a law or regulation.

## License

Apache-2.0
