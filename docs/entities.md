# Entities

<!-- Generated from spec/recognizers.json by scripts/gen_entities_doc.py. Do not edit by hand. -->

Each candidate starts at its base score. When a context word for its entity
appears within 60 characters before or 25 after it, the score gets a
boost of 0.35 (capped at 1.0). Findings below the threshold 0.5 are dropped.
Recognizers marked "needs context" report nothing without a context word.

Names (`NAME`) are found only right after a cue: an honorific, a
self-introduction or a form field. The cue is their context. A name has at
most 3 words and ends before the first stopword.

Rows with the trigger `number_words` read identifiers written as number words
in transcripts ("nau aath saat ...", "double nine"), in English, Hinglish and
Hindi. Such a run must have at least 6 number tokens in the
default `transcript="auto"` mode.

| Entity | Recognizer | Base score | Needs context | Validator | Trigger |
|---|---|---|---|---|---|
| `AADHAAR` | `aadhaar.default` | 0.75 | no | `aadhaar_verhoeff` | `digits` |
| `AADHAAR` | `transcript.aadhaar` | 0.75 | no | `aadhaar_verhoeff` | `number_words` |
| `AADHAAR_VID` | `aadhaar_vid.default` | 0.4 | yes | `vid_verhoeff` | `digits` |
| `ABHA` | `abha.contiguous` | 0.5 | yes | none | `digits` |
| `ABHA` | `abha.hyphenated` | 0.5 | no | none | `digits` |
| `BANK_ACCOUNT` | `bank_account.default` | 0.2 | yes | none | `digits` |
| `CARD` | `card.default` | 0.8 | no | `luhn` | `digits` |
| `CARD` | `transcript.card` | 0.8 | no | `luhn` | `number_words` |
| `DOB` | `dob.day_month` | 0.3 | yes | `real_date` | `digits` |
| `DOB` | `dob.month_day` | 0.3 | yes | `real_date` | `digits` |
| `DOB` | `dob.numeric` | 0.3 | yes | `real_date` | `digits` |
| `DRIVING_LICENCE` | `driving_licence.default` | 0.5 | no | `dl_region_year` | `digits` |
| `EMAIL` | `email.default` | 0.9 | no | none | `at_sign` |
| `GSTIN` | `gstin.default` | 0.9 | no | `gstin_checksum` | `digits` |
| `IFSC` | `ifsc.default` | 0.6 | no | none | `upper_run` |
| `NAME` | `name.form_field` | 0.7 | cue | none | `cue_words` |
| `NAME` | `name.honorific` | 0.7 | cue | none | `cue_words` |
| `NAME` | `name.self_intro` | 0.75 | cue | none | `cue_words` |
| `PAN` | `pan.default` | 0.8 | no | `pan_holder_type` | `upper_run` |
| `PASSPORT` | `passport.default` | 0.3 | yes | none | `digits` |
| `PHONE` | `phone.default` | 0.7 | no | `mobile` | `digits` |
| `PHONE` | `transcript.phone` | 0.7 | no | `mobile` | `number_words` |
| `PINCODE` | `pincode.default` | 0.3 | yes | none | `digits` |
| `PINCODE` | `transcript.pincode` | 0.3 | yes | none | `number_words` |
| `UPI` | `upi.default` | 0.8 | no | `upi_handle` | `at_sign` |
| `VEHICLE` | `vehicle.bharat` | 0.6 | no | `vehicle_region` | `digits` |
| `VEHICLE` | `vehicle.default` | 0.6 | no | `vehicle_region` | `digits` |
| `VOTER_ID` | `voter_id.default` | 0.4 | yes | none | `upper_run` |
