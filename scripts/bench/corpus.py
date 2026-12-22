"""Seeded messages with labelled spans."""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable

from spoken_numbers import Sample
from synthetic_logs import log_lines

from . import ids

LANGS = ("en", "hinglish", "hi", "log", "json")
CONTEXT = {
    "AADHAAR": {
        "en": ["Aadhaar", "Aadhaar no", "UID"],
        "hinglish": ["aadhar card", "aadhaar number"],
        "hi": ["आधार", "आधार नंबर"],
    },
    "PAN": {"en": ["PAN", "PAN no"], "hinglish": ["pan card number"], "hi": ["पैन", "पैन कार्ड"]},
    "GSTIN": {"en": ["GSTIN", "GST no"], "hinglish": ["gst number"], "hi": ["जीएसटी नंबर"]},
    "CARD": {
        "en": ["card no", "debit card"],
        "hinglish": ["card ka number", "atm card"],
        "hi": ["कार्ड नंबर"],
    },
    "PHONE": {
        "en": ["mobile", "phone", "contact"],
        "hinglish": ["mera number", "whatsapp number"],
        "hi": ["मोबाइल", "फोन नंबर"],
    },
    "EMAIL": {"en": ["email", "mail id"], "hinglish": ["email address"], "hi": ["ईमेल"]},
    "UPI": {"en": ["UPI", "UPI id"], "hinglish": ["gpay number", "upi pe"], "hi": ["यूपीआई आईडी"]},
    "IFSC": {"en": ["IFSC", "IFSC code"], "hinglish": ["bank ka ifsc"], "hi": ["आईएफएससी कोड"]},
    "VEHICLE": {"en": ["vehicle no", "car"], "hinglish": ["gaadi number"], "hi": ["गाड़ी नंबर"]},
    "DRIVING_LICENCE": {
        "en": ["DL no", "driving licence"],
        "hinglish": ["licence number"],
        "hi": ["ड्राइविंग लाइसेंस"],
    },
    "AADHAAR_VID": {
        "en": ["VID", "virtual id"],
        "hinglish": ["aadhaar ki vid"],
        "hi": ["वर्चुअल आईडी"],
    },
    "BANK_ACCOUNT": {
        "en": ["account no", "a/c", "bank account"],
        "hinglish": ["khata number"],
        "hi": ["खाता संख्या"],
    },
    "VOTER_ID": {"en": ["voter id", "EPIC no"], "hinglish": ["voter card"], "hi": ["वोटर आईडी"]},
    "PASSPORT": {
        "en": ["passport no", "passport"],
        "hinglish": ["passport ka number"],
        "hi": ["पासपोर्ट नंबर"],
    },
    "ABHA": {"en": ["ABHA", "health id"], "hinglish": ["abha card"], "hi": ["आभा नंबर"]},
    "PINCODE": {"en": ["pincode", "pin code", "PIN"], "hinglish": ["pincode"], "hi": ["पिन कोड"]},
    "DOB": {
        "en": ["DOB", "date of birth", "born on"],
        "hinglish": ["janm tithi"],
        "hi": ["जन्म तिथि"],
    },
}
KEYS = {e: e.lower() for e in CONTEXT} | {
    "AADHAAR_VID": "vid",
    "BANK_ACCOUNT": "account_no",
    "DRIVING_LICENCE": "dl_no",
    "PHONE": "mobile",
}
NEUTRAL = {
    "en": ["reference", "value", "details"],
    "hinglish": ["detail", "value"],
    "hi": ["विवरण"],
}
TEMPLATES = {
    "en": [
        "Customer {ctx} is {v}.",
        "Please update the {ctx} to {v} today.",
        "{ctx}: {v}",
        "Verified {ctx} {v} for the refund, thanks.",
    ],
    "hinglish": [
        "Mera {ctx} {v} hai.",
        "{ctx} {v} bhej diya hai bhai.",
        "Sir {ctx} {v} update kar do.",
    ],
    "hi": ["मेरा {ctx} {v} है।", "{ctx} {v} भेज दिया है।"],
    "log": [
        "2026-11-24T10:15:02Z INFO kyc {key}={v} status=ok",
        "WARN retry user {key}: {v} attempt=2",
    ],
    "json": ['{{"{key}": "{v}", "status": "verified"}}'],
}
SENTENCES = {
    "en": [
        "Thanks for waiting.",
        "The order shipped on Friday.",
        "Ticket INC-20261124-0042 is open.",
        "Refund of Rs. 2,499.00 will reach in 5 to 7 days.",
        "Meeting moved to 10:30 tomorrow.",
        "We closed 34 of 40 points this sprint.",
        "Release v2.4.1 is live.",
        "Call back after 5 pm.",
    ],
    "hinglish": [
        "Bhai jaldi karo please.",
        "Kal 10 baje milte hain.",
        "Order #4500123987 aa gaya.",
        "Payment ho gaya, thank you.",
        "3 din me delivery hogi.",
        "Sab theek hai, chinta mat karo.",
    ],
    "hi": [
        "धन्यवाद।",
        "आपका ऑर्डर भेज दिया गया है।",
        "कल सुबह 10 बजे मिलते हैं।",
        "रिफंड 7 दिन में आएगा।",
        "कृपया थोड़ा इंतज़ार करें।",
    ],
}
FIRST = (
    "Ravi",
    "Sunita",
    "Aarav",
    "Priya",
    "Zoya",
    "Kavita",
    "Sameer",
    "Neha",
    "Suresh",
    "Anjali",
    "Rahul",
    "Meena",
    "Vikram",
    "Payal",
    "Pranjal",
    "Rita",
    "Farhan",
    "Gurleen",
    "Harish",
)
LAST = (
    "Kumar",
    "Devi",
    "Bhatia",
    "Pinto",
    "Raju",
    "Lyngdoh",
    "Singh",
    "Gogoi",
    "Fernandes",
    "Gill",
    "Khan",
    "Mehta",
    "Roy",
    "Mirza",
    "Lobo",
    "Chopra",
    "Dutta",
    "Sangma",
    "Baig",
)
FIRST_HI = ("सुनीता", "रमेश", "प्रिया", "अनिल", "जोया", "विजय", "कविता", "समीर", "मीना", "प्रांजल")
LAST_HI = ("देवी", "कुमार", "भाटिया", "दत्ता", "सिंह", "गिल", "खान", "फर्नांडिस")
HONORIFICS = ("Mr", "Mrs", "Ms", "Dr", "Shri", "Smt", "Kumari", "Mr.", "Dr.", "Smt.")
HONORIFICS_HI = ("श्री", "श्रीमती", "डॉ.")
STRONG = ("AADHAAR", "PAN", "GSTIN", "CARD")
STANDARD = ("PHONE", "EMAIL", "UPI", "IFSC", "VEHICLE", "DRIVING_LICENCE")
CONTEXTUAL = ("AADHAAR_VID", "BANK_ACCOUNT", "VOTER_ID", "PASSPORT", "ABHA", "PINCODE", "DOB")
ZERO_WIDTH = "\u200b\u200c\u200d\u2060\ufeff"
SPACES = "\u00a0\u2009\u202f"


def _wrap(rng: random.Random, lang: str, body: str, start: int, end: int) -> tuple[str, int, int]:
    pool = SENTENCES["en" if lang in ("log", "json") else lang]
    if lang in ("log", "json") or rng.random() < 0.4:
        return body, start, end
    before = rng.choice(pool) + " " if rng.random() < 0.6 else ""
    after = " " + rng.choice(pool) if rng.random() < 0.6 else ""
    return before + body + after, start + len(before), end + len(before)


def _placed(rng: random.Random, lang: str, ctx: str, key: str, value: str) -> tuple[str, int]:
    template = rng.choice(TEMPLATES[lang])
    head = template[: template.index("{v}")].replace("{ctx}", ctx).replace("{key}", key)
    head = head.replace("{{", "{")
    tail = template[template.index("{v}") + 3 :].replace("}}", "}")
    if ctx and head.startswith(ctx) and lang in ("en", "hinglish"):
        head = ctx[:1].upper() + ctx[1:] + head[len(ctx) :]
    return head + value + tail, len(head)


def labelled(rng: random.Random, entity: str, value: str, *, context: bool) -> Sample:
    lang = rng.choice(LANGS)
    word_lang = "en" if lang in ("log", "json") else lang
    words = CONTEXT[entity][word_lang] if context else NEUTRAL[word_lang]
    text, at = _placed(rng, lang, rng.choice(words), KEYS[entity] if context else "ref", value)
    text, start, end = _wrap(rng, lang, text, at, at + len(value))
    return Sample(text, ((entity, start, end),))


def _unlabelled(sample: Sample) -> Sample:
    return Sample(sample.text, ())


def plain_group(rng: random.Random, entities: tuple[str, ...], count: int) -> list[Sample]:
    samples = []
    for i in range(count):
        entity = entities[i % len(entities)]
        if rng.random() < 0.15:
            miss = ids.near_miss(rng, entity)
            samples.append(_unlabelled(labelled(rng, entity, miss, context=rng.random() < 0.5)))
        else:
            value = ids.MAKERS[entity](rng)
            samples.append(labelled(rng, entity, value, context=rng.random() < 0.7))
    return samples


def context_group(rng: random.Random, count: int) -> list[Sample]:
    samples = []
    for i in range(count):
        entity = CONTEXTUAL[i % len(CONTEXTUAL)]
        value = ids.MAKERS[entity](rng)
        if rng.random() < 0.2:
            if entity == "ABHA":
                value = value.replace("-", "")
            samples.append(_unlabelled(labelled(rng, entity, value, context=False)))
        else:
            samples.append(labelled(rng, entity, value, context=True))
    return samples


def _evade(rng: random.Random, number: str, sizes: tuple[int, ...]) -> str:
    kind = rng.randrange(6)
    if kind == 0:
        return ids.in_script(ids.group(number, sizes, " "), rng.choice(list(ids.DIGIT_ZEROS)))
    if kind == 1:
        chars = list(number)
        for at in sorted(rng.sample(range(1, len(chars)), 2), reverse=True):
            chars.insert(at, rng.choice(ZERO_WIDTH))
        return "".join(chars)
    if kind == 2:
        return ids.group(number, sizes, rng.choice(SPACES))
    if kind == 3:
        return " ".join(number)
    if kind == 4:
        return ids.group(number, sizes, rng.choice("./_"))
    return ids.in_script(number, "devanagari")


EVASIVE: dict[str, tuple[Callable[[random.Random], str], tuple[int, ...]]] = {
    "PHONE": (ids.mobile_number, (5, 5)),
    "AADHAAR": (ids.aadhaar_number, (4, 4, 4)),
    "CARD": (ids.card_number, (4, 4, 4, 4)),
}


def evasion_group(rng: random.Random, count: int) -> list[Sample]:
    samples = []
    for i in range(count):
        entity = ("PHONE", "AADHAAR", "CARD")[i % 3]
        make, sizes = EVASIVE[entity]
        value = _evade(rng, make(rng), sizes)
        samples.append(labelled(rng, entity, value, context=rng.random() < 0.6))
    return samples


def _name(rng: random.Random, firsts: tuple[str, ...], lasts: tuple[str, ...]) -> str:
    return " ".join([rng.choice(firsts), *rng.sample(lasts, rng.choice([0, 1, 1, 2]))])


CUES = (
    (tuple(f"{h} " for h in HONORIFICS), "latin", (" called today.", " ne call kiya.", ".")),
    (("Hello, my name is ",), "latin", (" and I need help.", ".", ", please call back.")),
    (("mera naam ", "Mera naam "), "latin", (" hai.", " hai aur mujhe help chahiye.")),
    (("Name: ", "Full name: ", "Customer name: ", "NAME: "), "latin", (", city Pune", "\n")),
    (tuple(f"{h} " for h in HONORIFICS_HI), "hindi", (" ने कॉल किया।",)),
    (("मेरा नाम ",), "hindi", (" है।",)),
    (("नाम: ",), "hindi", ("\n",)),
)


def _cued(rng: random.Random) -> tuple[str, str, str]:
    prefixes, script, suffixes = rng.choice(CUES)
    name = _name(rng, FIRST, LAST) if script == "latin" else _name(rng, FIRST_HI, LAST_HI)
    return rng.choice(prefixes), name, rng.choice(suffixes)


NOT_NAMES = (
    "{name} called yesterday about the order.",
    "Sri Lanka trip is booked.",
    "Send the Ms Word file.",
    "name: build-and-test",
    "Dr appointment kal hai.",
    "Thanks {name}, see you Monday.",
    "Mr and Mrs both are coming.",
    "Meet at {name} Road.",
)


def names_group(rng: random.Random, count: int) -> list[Sample]:
    samples = []
    for _ in range(count):
        if rng.random() < 0.2:
            text = rng.choice(NOT_NAMES).replace("{name}", rng.choice(FIRST))
            samples.append(Sample(text, ()))
            continue
        before, name, after = _cued(rng)
        samples.append(
            Sample(before + name + after, (("NAME", len(before), len(before) + len(name)),))
        )
    return samples


def clean_group(rng: random.Random, count: int) -> list[Sample]:
    lines = [line.rstrip("\n") for line in itertools.islice(log_lines(seed=11), 20_000)]
    logs = [line for line in lines if " crm update " not in line]
    samples = []
    for _ in range(count):
        lang = rng.choice(["en", "hinglish", "hi", "log"])
        if lang == "log":
            text = "\n".join(rng.sample(logs, rng.randint(1, 3)))
        else:
            text = " ".join(rng.choice(SENTENCES[lang]) for _ in range(rng.randint(2, 5)))
        samples.append(Sample(text, ()))
    return samples


SIZES = {
    "strong": 6000,
    "standard": 7200,
    "context": 6300,
    "evasion": 3000,
    "names": 3000,
    "clean": 3000,
}


def regressions() -> list[Sample]:
    cases = [
        ("My account number is ", "234123412346", "BANK_ACCOUNT"),
        ("My bank account number is ", "4012888888881881", "BANK_ACCOUNT"),
        ("EPIC number ", "ABC1234567", "VOTER_ID"),
        ("My EPIC is ", "ABC1234567", "VOTER_ID"),
    ]
    return [
        Sample(cue + value, ((entity, len(cue), len(cue + value)),)) for cue, value, entity in cases
    ]


def build(seed: int, scale: float = 1.0) -> dict[str, list[Sample]]:
    rng = random.Random(seed)  # noqa: S311  # nosec B311
    size = {name: max(1, round(count * scale)) for name, count in SIZES.items()}
    return {
        "strong": plain_group(rng, STRONG, size["strong"]),
        "standard": plain_group(rng, STANDARD, size["standard"]),
        "context": context_group(rng, size["context"]) + regressions(),
        "evasion": evasion_group(rng, size["evasion"]),
        "names": names_group(rng, size["names"]),
        "clean": clean_group(rng, size["clean"]),
    }
