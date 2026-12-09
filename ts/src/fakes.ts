// Fake values: realistic, valid, deterministic per key, never the input.
//
// Every random choice comes from the keyed byte stream, labelled with the
// entity and the canonical value, so the same value gets the same fake for the
// same key in both engines.
// - Layout: digits are replaced in place, in the same digit script; letters keep
//   their case; spaces and punctuation stay. When the counts do not fit, the
//   plain new value is returned. Spoken numbers become plain digits.
// - Categories: by default the first digit of a card, the holder type of a PAN,
//   state codes and licence or Bharat-series years are drawn at random, so a
//   fake reveals nothing about the value; with keepCategories they are copied.
//   Parts that validity needs stay (phone prefix, BH, the GSTIN Z), and check
//   digits are computed, so fakes pass their validators.
// - Never the input: a fake whose canonical value equals the input's is drawn
//   again. A fake of a valid input must also pass the entity's validator.
import { IndicMaskError } from "./errors.js";
import { digitZero, inLayout, pad, renderDate } from "./fakeDates.js";
import type { ByteStream, Key } from "./keys.js";
import { ByteStream as Stream } from "./keys.js";
import { normalizeDetailed } from "./normalize.js";
import { chars, isLower, isSeparator, isUpper, splitWords } from "./pyText.js";
import { MASKING_DATA, RECOGNIZERS, VALIDATOR_DATA } from "./spec.js";
import {
  VALIDATORS,
  gstinCheckChar,
  luhnValid,
  verhoeffValid,
  type Validator,
} from "./validators.js";

const DIGITS = "0123456789";
const UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const LOWER = UPPER.toLowerCase();
const MAX_ATTEMPTS = 1000;
const NON_DIGITS = /[^0-9]/gu;
const ALNUM = /^[\p{L}\p{N}]$/u;
const DIGIT = /^\p{Nd}$/u;
const DEVANAGARI = /[ऀ-ॿ]/u;
const FAKE = MASKING_DATA.fake;

type Maker = (value: string, canon: string, stream: ByteStream) => Promise<string>;
type Generator = (canon: string, stream: ByteStream, keep: boolean) => Promise<string>;

const CHECKS = new Map<string, Validator>(
  RECOGNIZERS.filter((r) => r.validator !== null).map((r) => [r.entity, VALIDATORS[r.validator!]!]),
);

async function digits(stream: ByteStream, count: number): Promise<string> {
  let out = "";
  for (let i = 0; i < count; i++) out += await stream.choice(DIGITS);
  return out;
}

function withCheckDigit(body: string, valid: (s: string) => boolean): string {
  return body + Array.from(DIGITS).find((d) => valid(body + d))!;
}

// --- numbers -------------------------------------------------------------------

const NUMBERS: Readonly<Record<string, Generator>> = {
  AADHAAR: async (_c, s) =>
    withCheckDigit((await s.choice("23456789")) + (await digits(s, 10)), verhoeffValid),
  AADHAAR_VID: async (_c, s) => withCheckDigit(await digits(s, 15), verhoeffValid),
  CARD: async (canon, s, keep) => {
    const length = canon.length >= 13 && canon.length <= 19 ? canon.length : 16;
    const first = keep && canon ? canon.slice(0, 1) : await s.choice("3456");
    return withCheckDigit(first + (await digits(s, length - 2)), luhnValid);
  },
  PHONE: async (_c, s) => (await s.choice("6789")) + (await digits(s, 9)),
  PINCODE: async (_c, s) => (await s.choice("123456789")) + (await digits(s, 5)),
  BANK_ACCOUNT: async (canon, s) => digits(s, canon.length || 10),
  ABHA: async (canon, s) => digits(s, canon.length || 10),
};

function numberMaker(entity: string, spoken: boolean, keep: boolean): Maker {
  const make = NUMBERS[entity]!;
  return async (value, canon, stream) => {
    const fresh = await make(canon, stream, keep);
    if (spoken) return fresh;
    const given = normalizeDetailed(value, "paranoid").text.replace(NON_DIGITS, "");
    const prefix = given.endsWith(canon) ? given.slice(0, given.length - canon.length) : "";
    return inLayout(value, prefix + fresh);
  };
}

// --- letters and digits --------------------------------------------------------------

/** Random letters for letters and digits for digits, except at `keep`. */
async function shape(
  canon: string,
  stream: ByteStream,
  keep: ReadonlySet<number> = new Set(),
  nonzero = -1,
): Promise<string> {
  let out = "";
  for (const [i, ch] of chars(canon).entries()) {
    if (keep.has(i) || !ALNUM.test(ch)) out += ch;
    else if (i === nonzero) out += await stream.choice(DIGITS.slice(1));
    else out += await stream.choice(DIGIT.test(ch) ? DIGITS : UPPER);
  }
  return out;
}

function put(text: string, start: number, part: string): string {
  return text.slice(0, start) + part + text.slice(start + part.length);
}

async function year(stream: ByteStream, low: number, high: number, width: number): Promise<string> {
  return pad(low + (await stream.below(high - low + 1)), width);
}

async function pan(canon: string, stream: ByteStream, keep: boolean): Promise<string> {
  const shaped = await shape(canon, stream, new Set([3]));
  if (keep || shaped.length < 4) return shaped;
  return put(shaped, 3, await stream.choice(VALIDATOR_DATA.pan_holder_types));
}

async function gstin(canon: string, stream: ByteStream, keep: boolean): Promise<string> {
  if (canon.length !== 15) return shape(canon, stream);
  const holder = await pan(canon.slice(2, 12), stream, keep);
  const kind = await stream.choice(DIGIT.test(canon[12]!) ? DIGITS.slice(1) : UPPER);
  const state = keep
    ? canon.slice(0, 2)
    : pad(await stream.choice(VALIDATOR_DATA.gstin_state_codes), 2);
  const first14 = state + holder + kind + "Z";
  return first14 + gstinCheckChar(first14);
}

async function vehicle(canon: string, stream: ByteStream, keep: boolean): Promise<string> {
  const bharat = canon.slice(2, 4) === "BH";
  const shaped = await shape(canon, stream, new Set(bharat ? [0, 1, 2, 3] : [0, 1]));
  if (keep) return shaped;
  if (bharat)
    return put(shaped, 0, await year(stream, FAKE.bharat_years.min, FAKE.bharat_years.max, 2));
  return put(shaped, 0, await stream.choice(VALIDATOR_DATA.region_codes));
}

async function licence(canon: string, stream: ByteStream, keep: boolean): Promise<string> {
  if (canon.length !== 15) return shape(canon, stream);
  const shaped = await shape(canon, stream, new Set([0, 1, 4, 5, 6, 7]));
  if (keep) return shaped;
  const issued = await year(stream, FAKE.licence_years.min, FAKE.licence_years.max, 4);
  return put(put(shaped, 0, await stream.choice(VALIDATOR_DATA.region_codes)), 4, issued);
}

const COMPACT: Readonly<Record<string, Generator>> = {
  PAN: pan,
  GSTIN: gstin,
  IFSC: (canon, stream) => shape(canon, stream, new Set([4])),
  VEHICLE: vehicle,
  DRIVING_LICENCE: licence,
  VOTER_ID: (canon, stream) => shape(canon, stream),
  PASSPORT: (canon, stream) => shape(canon, stream, new Set(), 1),
};

/** `compact` written over the letters and digits of `value`, keeping case and script. */
function inSlots(value: string, compact: string): string {
  const out = chars(value);
  const slots = out.flatMap((ch, i) => (isSeparator(ch) ? [] : [i]));
  const fresh = chars(compact);
  if (slots.length !== fresh.length) return compact;
  slots.forEach((i, n) => {
    const zero = digitZero(out[i]!);
    const ch = fresh[n]!;
    if (zero !== null && DIGIT.test(ch)) out[i] = String.fromCodePoint(zero + Number(ch));
    else out[i] = isLower(out[i]!) ? ch.toLowerCase() : ch;
  });
  return out.join("");
}

function compactMaker(entity: string, keep: boolean): Maker {
  const make = COMPACT[entity]!;
  return async (value, canon, stream) => inSlots(value, await make(canon, stream, keep));
}

// --- email, UPI, names, dates, anything else -----------------------------------------

async function localPart(stream: ByteStream): Promise<string> {
  return FAKE.local_prefix + (await digits(stream, FAKE.local_digits));
}

async function name(value: string, _canon: string, stream: ByteStream): Promise<string> {
  const count = Math.max(1, Math.min(3, splitWords(value).length));
  const lists = DEVANAGARI.test(value) ? FAKE.names.devanagari : FAKE.names.latin;
  const parts = [await stream.choice(lists.first)];
  for (let i = 1; i < count; i++) parts.push(await stream.choice(lists.last));
  const fake = parts.join(" ");
  if (isUpper(value)) return fake.toUpperCase();
  return isLower(value) ? fake.toLowerCase() : fake;
}

async function dob(value: string, _canon: string, stream: ByteStream): Promise<string> {
  const { min, max } = FAKE.birth_years;
  const born = min + (await stream.below(max - min + 1));
  const month = 1 + (await stream.below(12));
  const day = 1 + (await stream.below(28));
  return renderDate(value, born, month, day);
}

/** Any other entity: every letter and digit replaced, in the same shape. */
async function other(value: string, _canon: string, stream: ByteStream): Promise<string> {
  let out = "";
  for (const ch of value) {
    const zero = digitZero(ch);
    if (zero !== null) out += String.fromCodePoint(zero + (await stream.below(10)));
    else if (isSeparator(ch)) out += ch;
    else out += await stream.choice(isLower(ch) ? LOWER : UPPER);
  }
  return out;
}

const OTHERS: Readonly<Record<string, Maker>> = {
  EMAIL: async (_v, _c, s) => `${await localPart(s)}@${FAKE.email_domain}`,
  UPI: async (_v, _c, s) => `${await localPart(s)}@${FAKE.upi_provider}`,
  NAME: name,
  DOB: dob,
};

function maker(entity: string, spoken: boolean, keep: boolean): Maker {
  if (Object.hasOwn(NUMBERS, entity)) return numberMaker(entity, spoken, keep);
  if (Object.hasOwn(COMPACT, entity)) return compactMaker(entity, keep);
  return Object.hasOwn(OTHERS, entity) ? OTHERS[entity]! : other;
}

/** The value to replace: its entity, text, canonical form and whether it was spoken. */
export interface FakeInput {
  entity: string;
  value: string;
  canon: string;
  spoken: boolean;
}

/** A fake for `item.value` that differs from it in canonical form. */
export async function fakeValue(
  item: FakeInput,
  key: Key,
  canonicalOf: (fake: string) => string,
  keepCategories = false,
): Promise<string> {
  const { entity, value, canon, spoken } = item;
  const stream = new Stream(key, `fake:${entity}:${canon}`);
  const make = maker(entity, spoken, keepCategories);
  const check = CHECKS.get(entity) ?? ((): boolean => true);
  const mustBeValid = CHECKS.has(entity) && check(canon);
  for (let attempt = 0; attempt < MAX_ATTEMPTS; attempt++) {
    const fake = await make(value, canon, stream);
    const fakeCanon = canonicalOf(fake);
    if (fakeCanon !== canon && !(mustBeValid && !check(fakeCanon))) return fake;
  }
  throw new IndicMaskError("could not make a fake value that differs from the input");
}
