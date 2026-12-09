// Fake dates of birth and the layout helpers shared by all fake values:
// digits written in the script they replace, month names in the same style,
// ordinals ("1st") kept as ordinals.
import { DIGIT_ZEROS, normalizeDetailed } from "./normalize.js";
import { charCount, chars as toChars, isAscii, isUpper } from "./pyText.js";
import { VALIDATOR_DATA } from "./spec.js";

const DATE_TOKEN = /[0-9]{1,4}|[^0-9 ,./-]{1,12}/gu;
const ORDINALS = new Set(["st", "nd", "rd", "th"]);
const ALL_DIGITS = /^[0-9]+$/u;
const ZEROS = [48, ...DIGIT_ZEROS];

/** Code point of the zero of `ch`'s digit script, or null when `ch` is not a digit. */
export function digitZero(ch: string): number | null {
  const code = ch.codePointAt(0)!;
  return ZEROS.find((zero) => zero <= code && code <= zero + 9) ?? null;
}

/** `digits` written over the digits of `value`, each in the script it replaces. */
export function inLayout(value: string, digits: string): string {
  const chars = toChars(value);
  const places = chars.flatMap((ch, i) => {
    const zero = digitZero(ch);
    return zero === null ? [] : [[i, zero] as const];
  });
  if (places.length !== digits.length) return digits;
  places.forEach(([i, zero], n) => {
    chars[i] = String.fromCodePoint(zero + Number(digits[n]));
  });
  return chars.join("");
}

export function pad(value: number, width: number): string {
  return String(value).padStart(width, "0");
}

function capitalize(word: string): string {
  const [first = "", ...rest] = toChars(word);
  return first.toUpperCase() + rest.join("").toLowerCase();
}

function monthName(word: string, month: number): string {
  const names = Object.entries(VALIDATOR_DATA.months)
    .filter(([, number]) => number === month)
    .map(([name]) => name);
  const sameScript = names.filter((n) => isAscii(n) === isAscii(word));
  const pool = sameScript.length ? sameScript : names;
  if (!isAscii(word)) return pool[0]!;
  const pick = (better: (a: number, b: number) => boolean): string =>
    pool.reduce((best, n) => (better(charCount(n), charCount(best)) ? n : best));
  const name = charCount(word) <= 4 ? pick((a, b) => a < b) : pick((a, b) => a > b);
  if (isUpper(word)) return name.toUpperCase();
  return isUpper(word.slice(0, 1)) ? capitalize(name) : name;
}

function ordinal(day: number, like: string): string {
  const suffixes: Record<number, string> = { 1: "st", 2: "nd", 3: "rd" };
  const suffix = day >= 11 && day <= 13 ? "th" : (suffixes[day % 10] ?? "th");
  return isUpper(like) ? suffix.toUpperCase() : suffix;
}

type Role = "y" | "m" | "d";

function roles(numbers: RegExpExecArray[] | RegExpMatchArray[], words: number): Map<number, Role> {
  const out = new Map<number, Role>();
  if (words) {
    for (const t of numbers) out.set(t.index!, t[0].length === 4 ? "y" : "d");
    return out;
  }
  const order: Role[] = numbers[0]![0].length === 4 ? ["y", "m", "d"] : ["d", "m", "y"];
  numbers.forEach((t, i) => out.set(t.index!, order[i]!));
  return out;
}

/** The fake date written like `value`: same order, widths, digits and month style. */
export function renderDate(value: string, year: number, month: number, day: number): string {
  const plain = `${pad(day, 2)}/${pad(month, 2)}/${String(year)}`;
  const text = normalizeDetailed(value, "strict").text;
  const tokens = [...text.matchAll(DATE_TOKEN)];
  const numbers = tokens.filter((t) => ALL_DIGITS.test(t[0]));
  const words = tokens.filter((t) => !ALL_DIGITS.test(t[0]) && !ORDINALS.has(t[0].toLowerCase()));
  if (text.length !== value.length || words.length > 1 || numbers.length + words.length !== 3) {
    return plain;
  }
  if (words.length && !Object.hasOwn(VALIDATOR_DATA.months, words[0]![0].toLowerCase()))
    return plain;
  const role = roles(numbers, words.length);
  const parts: Record<Role, number> = { y: year, m: month, d: day };
  const out: string[] = [];
  let last = 0;
  for (const token of tokens) {
    const start = token.index;
    const piece = token[0];
    out.push(value.slice(last, start));
    const r = role.get(start);
    if (ORDINALS.has(piece.toLowerCase())) out.push(ordinal(day, piece));
    else if (r !== undefined)
      out.push(inLayout(value.slice(start, start + piece.length), pad(parts[r], piece.length)));
    else out.push(monthName(piece, month));
    last = start + piece.length;
  }
  out.push(value.slice(last));
  return out.join("");
}
