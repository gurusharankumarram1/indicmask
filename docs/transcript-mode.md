# Transcript mode

Transcripts of calls and voice messages often spell numbers out: "mera number
nau aath saat ...". Transcript mode finds mobile numbers, Aadhaar numbers, card
numbers and PIN codes written as words in English, Hinglish and Hindi.

```python
from indicmask import Analyzer

spoken = "nau aath saat chhe paanch chaar teen do ek shunya"
text = f"customer: mera number {spoken} hai"
(finding,) = Analyzer().analyze(text)
assert (finding.entity, finding.value_in(text)) == ("PHONE", spoken)
assert "transcript:spoken_number" in finding.reasons

hindi = "मेरा नंबर नौ आठ सात छह पांच चार तीन दो एक शून्य है"
assert [f.entity for f in Analyzer().analyze(hindi)] == ["PHONE"]
```

## How a run is read

Number words ("nine", "nau", "नौ"), `double` and `triple`, and digit groups
next to each other form a run. One filler (a comma, a dash, "and", "aur",
"फिर") may sit between two of them. When the digits of a run form a valid:

- mobile number (10 digits, 11 with a leading 0, or 12 with 91),
- Aadhaar number (12 digits, with a valid check digit),
- card number (16 digits, passing the Luhn check), or
- PIN code (6 digits, with a context word),

the run is reported, and the finding covers the words.

```python
from indicmask import Analyzer

text = "number hai double nine eight seven six five four three two one"
(finding,) = Analyzer().analyze(text)
assert finding.entity == "PHONE"
assert finding.value_in(text) == "double nine eight seven six five four three two one"
```

## Modes

```python
from indicmask import Analyzer

text = "customer: mera number nau aath saat chhe paanch chaar teen do ek shunya hai"
short = "call 98765 four 3210"

assert Analyzer().analyze(short) == []
assert [f.entity for f in Analyzer(transcript="on").analyze(short)] == ["PHONE"]
assert Analyzer(transcript="off").analyze(text) == []
```

| Mode | Reads |
| --- | --- |
| `"auto"` (default) | runs of at least six number tokens |
| `"on"` | every run that contains a number word |
| `"off"` | nothing |

Words that are also ordinary words ("do", "ek", "no", "sat", "tin", "one",
"oh", "एक", "दो") count only inside a run of at least four number tokens, so
"do din baad" or "ek baar" are never read as numbers. Runs longer than 40
tokens are not read.

## Masking spoken numbers

A spoken number is the same value as its digits, so it gets the same
placeholder, hash or fake value:

```python
from indicmask import Masker

text = "98765 43210 aur mera number nau aath saat chhe paanch chaar teen do ek shunya"
assert Masker().mask(text).text == "<PHONE_1> aur mera number <PHONE_1>"
```

Transcript mode reads text. indicmask does not process audio.
