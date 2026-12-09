"""Synthetic transcripts: identifiers spoken as number words, and lines that are not.

A seeded generator writes transcript lines: mobile numbers, Aadhaar numbers,
card numbers and PIN codes spoken in English, Hinglish and Hindi, with
doubles, triples, digit groups and fillers, plus lines whose number words are
not personal data (counts, times, invalid numbers). The generator keeps its
own word lists on purpose, so it tests the spec instead of repeating it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from indicmask.validators import VALIDATORS

SEED = 20_261_125
WORDS = {
    "en": ["zero oh", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"],
    "hinglish": ["shunya shoonya sifar zero", "ek", "do", "teen tin", "char chaar",
                 "paanch panch", "chhe chheh che chhah", "saat sat", "aath ath", "nau"],
    "hi": ["शून्य", "एक", "दो", "तीन", "चार", "पांच पाँच", "छह छः छे", "सात", "आठ", "नौ"],
}  # fmt: skip
MULTIPLIERS = {
    "en": {2: ["double"], 3: ["triple"]},
    "hinglish": {2: ["dabal", "double"], 3: ["tripal", "triple"]},
    "hi": {2: ["डबल"], 3: ["ट्रिपल"]},
}
FILLERS = {"en": [", ", " and "], "hinglish": [", ", " aur "], "hi": [", ", " फिर "]}
TEMPLATES = {
    "PHONE": {
        "en": ["my number is {}", "please call me on {} today", "reach me at {} thanks"],
        "hinglish": ["mera number {} hai", "aap {} pe call karna", "{} pe whatsapp karo"],
        "hi": ["मेरा नंबर {} है", "मुझे {} पर कॉल करें", "मोबाइल {} है"],
    },
    "AADHAAR": {
        "en": ["my aadhaar number is {}", "aadhaar {} please"],
        "hinglish": ["mera aadhaar {} hai", "aadhar card number {} hai"],
        "hi": ["मेरा आधार {} है", "आधार नंबर {} है"],
    },
    "CARD": {
        "en": ["card number {} please", "my debit card is {}"],
        "hinglish": ["card ka number {} hai", "atm card {} block karo"],
        "hi": ["कार्ड नंबर {} है", "मेरा कार्ड {} है"],
    },
    "PINCODE": {
        "en": ["pincode {}", "the pin code is {}"],
        "hinglish": ["pincode {} hai", "pin code {} hai"],
        "hi": ["पिन कोड {} है", "पिनकोड {} है"],
    },
}
NEGATIVES = {
    "en": ["we need {} chairs", "meet me at {} pm", "{} people joined the call", "it took {} days"],
    "hinglish": ["{} baje aana", "{} din baad milte hain", "{} log aaye the", "{} baar try kiya"],
    "hi": ["{} बजे मिलते हैं", "{} दिन में आना", "{} लोग आए थे", "{} बार कोशिश की"],
}


@dataclass(frozen=True)
class Sample:
    """A line of text and the transcript findings it must give: (entity, start, end)."""

    text: str
    expected: tuple[tuple[str, int, int], ...]


def _digits(rng: random.Random, count: int, first: str = "0123456789") -> str:
    return rng.choice(first) + "".join(rng.choice("0123456789") for _ in range(count - 1))


def _with_check_digit(body: str, validator: str) -> str:
    return next(body + d for d in "0123456789" if VALIDATORS[validator](body + d))


def number(rng: random.Random, entity: str, valid: bool = True) -> str:
    """A synthetic number for `entity`; an invalid one breaks its check."""
    if entity == "PHONE":
        value = _digits(rng, 10, "6789" if valid else "12345")
        return value if VALIDATORS["mobile"](value) or not valid else number(rng, entity)
    if entity == "AADHAAR":
        value = _with_check_digit(_digits(rng, 11, "2345678"), "aadhaar_verhoeff")
    elif entity == "CARD":
        value = _with_check_digit("4" + _digits(rng, 14), "luhn")
    else:
        value = _digits(rng, 6, "123456789")
    if valid or entity == "PINCODE":
        return value
    return value[:-1] + str((int(value[-1]) + 1) % 10)


def _word(rng: random.Random, lang: str, digit: str) -> str:
    return rng.choice(WORDS[lang][int(digit)].split())


def speak(rng: random.Random, digits: str, lang: str) -> str:
    """Digits as a speaker might say them: words, doubles, a digit group, a filler."""
    parts: list[str] = []
    i = 0
    if rng.random() < 0.25:
        i = rng.randint(2, 4)
        parts.append(digits[:i])
    room = len(digits) - i >= 6
    filler_at = rng.randint(i + 2, len(digits) - 2) if room and rng.random() < 0.25 else -1
    while i < len(digits):
        if i == filler_at:
            parts[-1] += rng.choice(FILLERS[lang]).rstrip(" ")
        repeat = 1
        while i + repeat < len(digits) and digits[i + repeat] == digits[i] and repeat < 3:
            repeat += 1
        crosses = i < filler_at < i + repeat
        if repeat > 1 and not crosses and rng.random() < 0.7:
            parts.append(rng.choice(MULTIPLIERS[lang][repeat]))
            i += repeat - 1
        parts.append(_word(rng, lang, digits[i]))
        i += 1
    return " ".join(parts)


def _tokens(spoken: str) -> int:
    fillers = {f.strip(" ,") for fs in FILLERS.values() for f in fs} - {""}
    return sum(1 for w in spoken.replace(",", " ").split() if w not in fillers)


def _positive(rng: random.Random) -> Sample:
    entity = rng.choices(["PHONE", "AADHAAR", "CARD", "PINCODE"], [50, 20, 15, 15])[0]
    lang = rng.choice(["en", "hinglish", "hi"])
    spoken = speak(rng, number(rng, entity), lang)
    while _tokens(spoken) < 6:  # automatic mode reads runs of six tokens or more
        spoken = speak(rng, number(rng, entity), lang)
    template = rng.choice(TEMPLATES[entity][lang])
    start = template.index("{}")
    return Sample(template.format(spoken), ((entity, start, start + len(spoken)),))


def _negative(rng: random.Random) -> Sample:
    lang = rng.choice(["en", "hinglish", "hi"])
    kind = rng.random()
    if kind < 0.5:  # a few number words in ordinary speech
        words = " ".join(_word(rng, lang, d) for d in _digits(rng, rng.randint(1, 3)))
        return Sample(rng.choice(NEGATIVES[lang]).format(words), ())
    if kind < 0.8:  # a number of the right length that fails its check
        entity = rng.choice(["PHONE", "AADHAAR", "CARD"])
        template = rng.choice(TEMPLATES[entity][lang])
        return Sample(template.format(speak(rng, number(rng, entity, valid=False), lang)), ())
    digits = _digits(rng, rng.choice([5, 7, 8, 9]))  # no entity has this many digits
    return Sample(rng.choice(TEMPLATES["PHONE"][lang]).format(speak(rng, digits, lang)), ())


def generate(count: int, seed: int = SEED) -> list[Sample]:
    """`count` samples, about 70% with a spoken identifier."""
    # Seeded synthetic data, not security: a plain pseudo-random generator is right here.
    rng = random.Random(seed)  # noqa: S311  # nosec B311
    return [_positive(rng) if rng.random() < 0.7 else _negative(rng) for _ in range(count)]
