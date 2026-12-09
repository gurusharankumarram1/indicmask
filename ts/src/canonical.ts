// Canonical values and partial masking.
//
// The canonical value decides whether two values are the same value, so the
// same value written differently (spaces, +91, Devanagari digits, number words)
// gets the same placeholder, hash or fake. Partial masking hides most
// characters of a value and keeps its separators.
import { normalizeDetailed } from "./normalize.js";
import { chars, isSeparator, isSpace, splitWords } from "./pyText.js";
import { spokenDigits } from "./transcript.js";
import { dateParts, isDate } from "./validators.js";

export const SPOKEN = "transcript:spoken_number";
export const DIGIT_ENTITIES: ReadonlySet<string> = new Set([
  "PHONE", "AADHAAR", "AADHAAR_VID", "CARD", "PINCODE", "BANK_ACCOUNT", "ABHA",
]); // prettier-ignore
export const COMPACT_ENTITIES: ReadonlySet<string> = new Set([
  "PAN", "GSTIN", "IFSC", "VEHICLE", "DRIVING_LICENCE", "VOTER_ID", "PASSPORT",
]); // prettier-ignore
export const LOWERCASE_ENTITIES: ReadonlySet<string> = new Set(["EMAIL", "UPI"]);
const NON_DIGITS = /[^0-9]/gu;
const ID_SEPARATORS = /[ -]/gu;
const FORMAT = /^\p{Cf}$/u;

function strip(text: string): string {
  const points = chars(text);
  let start = 0;
  let end = points.length;
  while (start < end && isSpace(points[start]!)) start++;
  while (end > start && isSpace(points[end - 1]!)) end--;
  return points.slice(start, end).join("");
}

function digitsOf(value: string, spoken: boolean): string {
  if (spoken) {
    const digits = spokenDigits(normalizeDetailed(value, "strict").text);
    if (digits) return digits;
  }
  return normalizeDetailed(value, "paranoid").text.replace(NON_DIGITS, "");
}

function isoDate(text: string): string | null {
  const parts = dateParts(text);
  if (parts === null || !isDate(...parts)) return null;
  const [year, month, day] = parts;
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

/** The form that decides whether two values are the same value. */
export function canonical(entity: string, value: string, spoken = false): string {
  if (spoken || DIGIT_ENTITIES.has(entity)) {
    const digits = digitsOf(value, spoken);
    return entity === "PHONE" ? digits.slice(-10) : digits;
  }
  const text = normalizeDetailed(value, "strict").text;
  if (LOWERCASE_ENTITIES.has(entity)) return strip(text).toLowerCase();
  if (COMPACT_ENTITIES.has(entity)) return text.replace(ID_SEPARATORS, "").toUpperCase();
  if (entity === "DOB") {
    const iso = isoDate(text);
    if (iso) return iso;
  }
  return splitWords(text).join(" ").toUpperCase();
}

/** Hide all but the last 4 characters (10 or more), else the last 2 (at most half). */
function keepTail(value: string): string {
  const points = chars(value).filter((ch) => !FORMAT.test(ch));
  const slots = points.flatMap((ch, i) => (isSeparator(ch) ? [] : [i]));
  const keep = Math.min(slots.length >= 10 ? 4 : 2, Math.floor(slots.length / 2));
  const hidden = new Set(slots.slice(0, slots.length - keep));
  return points.map((ch, i) => (hidden.has(i) ? "X" : ch)).join("");
}

/** The value with most characters replaced by X; separators stay. */
export function partial(entity: string, value: string, spoken = false): string {
  if (spoken) return keepTail(canonical(entity, value, true));
  if (LOWERCASE_ENTITIES.has(entity)) {
    const at = value.lastIndexOf("@");
    if (at >= 0)
      return `${chars(value.slice(0, at)).slice(0, 1).join("")}***@${value.slice(at + 1)}`;
  }
  if (entity === "NAME")
    return splitWords(value)
      .map((word) => `${chars(word)[0]!}.`)
      .join(" ");
  return keepTail(value);
}
