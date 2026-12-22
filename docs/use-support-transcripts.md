# Support chats and call transcripts

Support chats and call transcripts mix English, Hindi and Hinglish, and
customers often say numbers as words. Mask them before they are stored,
shared with a vendor or used to train a model.

## Mask a transcript

Names after a cue, numbers in digits, and mobile, Aadhaar, card and PIN code
numbers spoken as words are found. A spoken number and the same number in
digits get the same placeholder, so a reader can tell they are one number:

```python
from indicmask import Masker, Session

transcript = """agent: namaste, aapka registered number bataiye
customer: mera naam Sunita Devi hai, number nau aath saat chhe paanch chaar teen do ek shunya
customer: UPI ravi@okaxis se payment kiya tha
agent: theek hai, 98765 43210 par OTP bheja hai"""

expected = """agent: namaste, aapka registered number bataiye
customer: mera naam <NAME_1> hai, number <PHONE_1>
customer: UPI <UPI_1> se payment kiya tha
agent: theek hai, <PHONE_1> par OTP bheja hai"""

assert Masker().mask(transcript, session=Session()).text == expected
```

Keep the original session to restore a saved transcript. Restoration works
while the session retains the mappings in memory. Saving the transcript
alone does not save those mappings. Use `redact` or `hash` when no one
needs the values back.

## Screens for agents

Agents often need a hint, not the value. The `partial` strategy keeps the
last digits or the first letters:

```python
from indicmask import Masker

line = "mera naam Sunita Devi hai, number nau aath saat chhe paanch chaar teen do ek shunya"
masked = Masker(strategy="partial").mask(line).text
assert masked == "mera naam S. D. hai, number XXXXXX3210"
```

## Whole files

For transcript files, the command line masks the text as a stream:

```bash
indicmask mask calls.txt --strategy redact --out calls-masked.txt
```

## Limits

- Names are found only after a cue such as "mera naam", "Mr" or "Name:". A
  name on its own is not found.
- Spoken numbers are read for mobile, Aadhaar, card and PIN code numbers, and
  by default only in runs of at least six number words.
- Transcript mode reads text. indicmask does not process audio; mask the
  output of your speech-to-text step. See [Transcript mode](transcript-mode.md).
