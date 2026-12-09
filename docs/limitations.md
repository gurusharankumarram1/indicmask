# Limitations

indicmask reduces the risk of exposing personal data; it does not guarantee
that every piece of personal data is found. Use it as one layer of protection,
not as the only one.

## Detection

- **Random numbers can pass checksums.** About 1 in 10 random 12-digit numbers
  passes the Aadhaar checksum. Use context words or
  `Analyzer(require_context={"AADHAAR"})` where that matters.
- **Some entities need a context word.** Bank accounts, voter IDs, passports,
  PIN codes, dates of birth and Aadhaar VIDs are reported only with a context
  word nearby, because their formats match many other numbers.
- **Names are found only after a cue:** an honorific ("Mr", "Smt", "श्री"), a
  self-introduction ("my name is", "mera naam", "मेरा नाम") or a form field
  that starts with a capital letter ("Name:", "नाम:"). Names without a cue are
  not found. A form field in lower case (`name: ravi`) is not read as a cue, so
  that configuration keys such as `name: build` are not reported.
- **Some false names remain.** Listed words show that a cue is not followed by
  a name ("Sri Lanka", "Ms Word", "Shri Sagar Traders"), but other capitalized
  words after an honorific can still be reported as a name. A real name
  followed by a listed business word ("Mr Ravi Kumar Traders") is read as a
  business and not reported.
- **Hindi names have no capital letters,** so a Devanagari name runs until a
  stopword or the third word.
- **Transcript mode** reads mobile, Aadhaar, card and PIN code numbers written
  as words. In the default mode a run needs at least six number tokens, and a
  misspoken number can contain another valid number.
- **Languages:** context words, name cues and number words exist for English,
  Hindi and Hinglish only. Other Indian languages and scripts are not covered,
  apart from their digits.
- **One value, two identifiers:** a value that is valid as two identifiers is
  reported as the one with the higher score. A 13-digit driving licence number
  that also passes the card check is reported as a card when no context word
  says otherwise.

## Masking

- **Fake values are valid identifiers** and can belong to a real person; use
  them only as test data.
- **Unmasking a value seen in two formats** restores the format seen first.
- **The command-line `pseudonym` strategy** keeps placeholder-shaped input out
  of its session only once the stream reaches it; use `redact` or `hash` when
  the output must be unambiguous.

## Packages

- The TypeScript package has no plugins, custom recognizers, `mask_record`,
  logging filter or command-line tool. See [TypeScript package](typescript.md).
- The packages are not yet published on PyPI or npm; install them from source
  as described in [Getting started](getting-started.md).
