# How it works

## Pipeline

`Analyzer.analyze(text)` runs these steps:

1. **Normalize.** A normalized copy of the text is built: Indic and full-width
   digits become ASCII digits, Unicode spaces become plain spaces, invisible
   characters between digits (zero-width characters, soft hyphens, direction
   marks) are removed, and the chosen
   [profile](#normalization-profiles) may join separated digits. A map from
   every normalized position back to the original text is kept.
2. **Find candidates.** Each recognizer, a bounded regular expression from the
   shared rule spec, scans the normalized text. A recognizer is skipped when
   the text cannot contain a match (for example, no digits).
3. **Validate.** Candidates with a check digit or other rule are checked:
   Verhoeff for Aadhaar, Luhn for cards, the check character of a GSTIN, state
   codes, real dates and so on. Invalid candidates are dropped.
4. **Score.** A candidate starts at its recognizer's base score, and a context
   word nearby raises it. Some entities are reported only with a context word.
5. **Names and transcripts.** Names after a cue and
   [numbers written as words](transcript-mode.md) are found from the same
   word scan.
6. **Apply the threshold** and resolve overlaps among the remaining candidates.
7. **Map back.** Spans are mapped to exact offsets in your original text.

Python and TypeScript load the same rule spec and pass the same golden cases,
so both give the same findings.

## Findings

```python
from indicmask import Analyzer

text = "PAN ABCPE1234F, mob 98765 43210, aadhaar 2345 6789 0124"
findings = Analyzer().analyze(text)
assert [f.entity for f in findings] == ["PAN", "PHONE", "AADHAAR"]

pan = findings[0]
assert (pan.start, pan.end) == (4, 14)
assert pan.value_in(text) == "ABCPE1234F"
assert pan.reasons == ("recognizer:pan.default", "validator:pan_holder_type", "context:pan")
```

| Field | Meaning |
| --- | --- |
| `entity` | Entity type, such as `AADHAAR` or `PHONE` |
| `start`, `end` | Span in the text you passed in |
| `score` | Confidence between 0 and 1 |
| `reasons` | Recognizer, validator, context word and normalization steps |
| `recognizer_id` | The recognizer that produced it |

The value is not stored in the finding. Read it with `finding.value_in(text)`
or ask for it explicitly with `finding.to_dict(include_value=True, text=text)`.
`repr`, `str`, equality, hashing and pickling never include it, and error
messages never contain it:

```python
from indicmask import Analyzer, ConfigurationError

text = "PAN ABCPE1234F"
finding = Analyzer().analyze(text)[0]

assert "value" not in finding.to_dict()
assert finding.to_dict(include_value=True, text=text)["value"] == "ABCPE1234F"

try:
    finding.to_dict(include_value=True)  # the value needs the analyzed text
except ConfigurationError as error:
    assert "ABCPE1234F" not in str(error)
else:
    raise AssertionError("expected ConfigurationError")
```

## Options

```python
from indicmask import Analyzer

text = "pincode 560001, mob 98765 43210, aadhaar 2345 6789 0124"

assert [f.entity for f in Analyzer(entities=["PINCODE"]).analyze(text)] == ["PINCODE"]
assert "PHONE" not in [f.entity for f in Analyzer(exclude=["PHONE"]).analyze(text)]
assert Analyzer(require_context={"PHONE"}).analyze("98765 43210") == []
assert all(f.score >= 0.9 for f in Analyzer(threshold=0.9).analyze(text))
```

| Option | Default | Meaning |
| --- | --- | --- |
| `threshold` | `0.5` | Drop findings that score below it |
| `profile` | `"balanced"` | [Normalization profile](#normalization-profiles) |
| `transcript` | `"auto"` | [Transcript mode](transcript-mode.md): `"auto"`, `"on"` or `"off"` |
| `entities` | all | Only look for these entities |
| `exclude` | none | Never report these entities |
| `require_context` | none | Report these only with a context word nearby |
| `plugins` | none | Extra recognizers, see [below](#custom-recognizers-and-plugins) |
| `max_input_chars` | `10_000_000` | Longer input raises `InputTooLargeError` |

An `Analyzer` is immutable and safe to share between threads.

## Normalization profiles

Detection runs on the normalized text, and spans are mapped back exactly. Indic
and full-width digits, Unicode spaces and invisible characters between digits
are handled in every profile.

```python
from indicmask import Analyzer

spaced = "call 9 8 7 6 5 4 3 2 1 0"
lookalike = "call 98765 432lO"

assert Analyzer(profile="strict").analyze(spaced) == []
assert [f.entity for f in Analyzer().analyze(spaced)] == ["PHONE"]
assert Analyzer().analyze(lookalike) == []
assert [f.entity for f in Analyzer(profile="paranoid").analyze(lookalike)] == ["PHONE"]
```

| Profile | Adds | Use |
| --- | --- | --- |
| `strict` | nothing | maximum precision |
| `balanced` | single `.` `/` `_` inside identifiers; single spaces between every digit | general use |
| `paranoid` | look-alike letters (`O`, `l`, `S`, `B`) in mostly-digit runs; up to two separator characters between digits | leak scanning |

In `paranoid`, a standalone vertical bar at the edge of a digit run
usually separates fields. It stays outside the masked value. A bar
attached to digits or inside the run can represent `1`. If every digit
is separated, a bar at the very start or end of the input can also
represent `1`.

## Context scoring

A context word for the candidate's entity within 60 characters before it or 25
after it ("aadhaar", "mobile", "pin code", and snake_case keys such as
`account_number`) adds 0.35 to the score, up to 1.0. Bank accounts, PIN codes,
dates of birth and a few other entities are reported only with a context word;
[Supported entities](entities.md) lists which.

Context words exist in English, Hindi and Hinglish ("आधार", "पिनकोड",
"mera number", "khata number"). Words in Indic scripts match whole words only.

```python
from indicmask import Analyzer

analyzer = Analyzer()
assert analyzer.analyze("560001") == []  # a PIN code needs a context word
for text in ("pincode 560001", "पिनकोड 560001", "pin kod 560001 hai"):
    assert [f.entity for f in analyzer.analyze(text)] == ["PINCODE"]

(account,) = analyzer.analyze("khata number 123456789012 hai")
assert account.entity == "BANK_ACCOUNT"
assert "context:khata number" in account.reasons
```

## Names

Names are found only right after a cue, and the cue counts as their context.

| Cue | Examples | Score |
| --- | --- | --- |
| Honorific, followed by a capitalized name | `Mr`, `Mrs`, `Ms`, `Dr`, `Shri`, `Smt`, `Sri`, `Kumari`, `श्री`, `श्रीमती`, `सुश्री`, `डॉ` | 0.7 |
| Self-introduction | `my name is`, `mera naam`, `मेरा नाम` | 0.75 |
| Form field on one line, starting with a capital letter | `Name:`, `NAME:`, `Full name:`, `Customer name:`, `नाम:` | 0.7 |

A name has at most three words and ends before the first stopword ("hai",
"ने", "and"), honorific, context word or number word. It never contains digits.
A new form label or context phrase such as `Bank Account` also ends the
name. In `Name: Ravi Kumar Bank Account: 1234`, the name ends after
`Kumar`. Each language's lexicon helps filter out false names:

- `non_names`: a listed word right after the cue means there is no name ("Sri
  Lanka", "Ms Word", "myself Yesterday"). Later in a name such a word is kept
  ("Mr Ravi Lanka").
- `business_words` contains shop and company terms such as "traders".
  `place_words` contains place and institution terms such as "library"
  and "स्टेशन". A word from either list anywhere in a candidate suppresses
  the `NAME` match. A listed term followed by `:` or `=` with up to two
  intervening spaces starts a new field, as in `Name: Ravi Hospital: Blue`.
- `place_suffixes` contains words such as "Annex" and "भवन" that suppress
  a match only after another word at the end of a field. The same rule
  applies to listed terms that also end a name, such as "बैंक". A field
  ends at a line break, tab, comma, semicolon, vertical bar, danda or the
  end of the input. Up to two spaces may precede that boundary.

These lists only affect whether the detector reports a person name.
A place can still be masked, and a real name containing a listed term
can be missed.

```python
from indicmask import Analyzer

analyzer = Analyzer()
text = "Mr Ramesh Kumar ne kaha. mera naam Sunita Devi hai. नाम: कविता देवी"
names = [f.value_in(text) for f in analyzer.analyze(text) if f.entity == "NAME"]
assert names == ["Ramesh Kumar", "Sunita Devi", "कविता देवी"]

assert analyzer.analyze("Name: Model Town Extension") == []
assert analyzer.analyze("Ramesh Kumar called") == []  # no cue, no name
assert analyzer.analyze("Shri Sagar Traders se maal aaya") == []  # a shop
```

The voter ID recognizer accepts the cues `EPIC`, `EPIC number` and `EPIC no`
in English and mixed-language text. A cue must match a whole word.

## Overlaps

A bank account number can also pass an Aadhaar or card checksum. When
both matches cover the same digits, a preceding bank account cue in the
same field takes priority if the bank match clears the threshold and
the field has no competing Aadhaar or card cue. The account score stays
at 0.55.

This priority stops at another number, a line break, tab, comma,
semicolon, vertical bar or danda (।). A label introducing the next
number does not decide the previous number's type. For example, a card
number on one line followed by an account field on the next line stays
a card number. The usual context window still applies to scoring.

Findings never overlap. Remaining candidates are ranked by score, then
by span length (longer first), then by position, then by the order of the
recognizers in the spec; taking them in that order, a candidate is kept unless
it overlaps one already kept. For example, a mobile number at the start of a
UPI ID (`9876543210@ybl`) is reported as part of the UPI ID, not as a phone
number:

```python
from indicmask import Analyzer

text = "mobile 9876543210@ybl par bhejo"
assert [(f.entity, f.value_in(text)) for f in Analyzer().analyze(text)] == [
    ("UPI", "9876543210@ybl"),
]
```

## Long input

`analyze_stream` takes any iterable of text chunks and yields findings with
offsets into the joined text, using bounded memory:

```python
from indicmask import Analyzer

chunks = ["first line\n", "mob 98765", " 43210\n", "last line\n"]
findings = list(Analyzer().analyze_stream(chunks))
assert [(f.entity, f.start, f.end) for f in findings] == [("PHONE", 15, 26)]
```

## Custom recognizers and plugins

In Python, a `PatternRecognizer` adds a regular expression. It must stay inside
the same bounded subset as the built-in rules, or `UnsafePatternError` is
raised. Any object with `name`, `entities` and `analyze(normalized_text)` can
be passed as a plugin.

```python
from indicmask import Analyzer, PatternRecognizer, UnsafePatternError

employee = PatternRecognizer(
    "employee-id", "EMPLOYEE_ID", "(?<![A-Z0-9])EMP[0-9]{5}(?![0-9])", score=0.8
)
analyzer = Analyzer(plugins=[employee])
assert [f.entity for f in analyzer.analyze("badge EMP12345")] == ["EMPLOYEE_ID"]

try:
    PatternRecognizer("bad", "X", "(a+)+$")
except UnsafePatternError as error:
    assert "unbounded" in str(error)
else:
    raise AssertionError("unsafe pattern accepted")
```

## Errors

All errors derive from `IndicMaskError`: `InputTooLargeError`,
`ConfigurationError`, `SpecValidationError` and `UnsafePatternError`. Error
messages never contain the input text.
