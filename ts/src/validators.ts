// Checksum and format validators for Indian identifiers. A recognizer's pattern
// finds text of the right shape; its validator confirms the candidate (check
// digits, known state codes, real dates). Each takes the matched, normalized
// text. Shared data (state codes, month names) comes from the spec.
import { charCount } from "./pyText.js";
import { VALIDATOR_DATA } from "./spec.js";

export type Validator = (value: string) => boolean;

const MULTIPLY = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
  [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
  [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
  [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
  [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
  [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
  [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
  [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
  [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
];
const PERMUTE = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
  [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
  [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
  [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
  [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
  [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
  [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
  [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
];
const BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const DATA = VALIDATOR_DATA;
const NON_DIGITS = /[^0-9]/gu;
const SEPARATORS = /[ -]/gu;
const ASCII_DIGITS = /^[0-9]+$/u;
const PAN = new RegExp(`^[A-Z]{3}[${DATA.pan_holder_types}][A-Z][0-9]{4}[A-Z]$`, "u");
const GSTIN = /^[0-9]{2}[A-Z0-9]{10}[1-9A-Z]Z[0-9A-Z]$/u;
const GSTIN_STATES = new Set(DATA.gstin_state_codes);
const REGIONS = new Set(DATA.region_codes);
const BHARAT = /^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$/u;
const LICENCE = /^[A-Z]{2}[0-9]{13}$/u;
const UPI_HANDLE = /^[A-Za-z0-9](?:[._-]?[A-Za-z0-9]){1,63}$/u;
const UPI_PROVIDER = /^[A-Za-z]{2,64}$/u;
const DATE_NUMBERS = /[0-9]{1,4}/gu;
const DATE_WORDS = /[^0-9 ,./-]{1,12}/gu;
const ORDINALS = new Set(["st", "nd", "rd", "th"]);
const MONTHS = new Map(Object.entries(DATA.months).map(([name, n]) => [name.toLowerCase(), n]));

function digitsOf(value: string): string {
  return value.replace(NON_DIGITS, "");
}

function allSame(digits: string): boolean {
  return digits === (digits[0] ?? "").repeat(digits.length);
}

/** True when `number` (ASCII digits) ends with a correct Verhoeff check digit. */
export function verhoeffValid(number: string): boolean {
  if (!ASCII_DIGITS.test(number)) return false;
  let check = 0;
  for (let i = 0; i < number.length; i++) {
    const digit = number.charCodeAt(number.length - 1 - i) - 48;
    check = MULTIPLY[check]![PERMUTE[i % 8]![digit]!]!;
  }
  return check === 0;
}

/** True when `number` (ASCII digits) passes the Luhn check. */
export function luhnValid(number: string): boolean {
  if (!ASCII_DIGITS.test(number)) return false;
  let total = 0;
  for (let i = 0; i < number.length; i++) {
    let digit = number.charCodeAt(number.length - 1 - i) - 48;
    if (i % 2) digit = digit > 4 ? digit * 2 - 9 : digit * 2;
    total += digit;
  }
  return total % 10 === 0;
}

/** Base-36 check character for the first 14 characters of a GSTIN. */
export function gstinCheckChar(first14: string): string {
  let total = 0;
  for (let i = 0; i < first14.length; i++) {
    const product = BASE36.indexOf(first14.charAt(i)) * (i % 2 ? 2 : 1);
    total += Math.floor(product / 36) + (product % 36);
  }
  return BASE36.charAt((36 - (total % 36)) % 36);
}

function aadhaar(value: string): boolean {
  const digits = digitsOf(value);
  return (
    digits.length === 12 && !"01".includes(digits[0]!) && !allSame(digits) && verhoeffValid(digits)
  );
}

function vid(value: string): boolean {
  const digits = digitsOf(value);
  return digits.length === 16 && !allSame(digits) && verhoeffValid(digits);
}

function panHolderType(value: string): boolean {
  return PAN.test(value);
}

function gstin(value: string): boolean {
  if (!GSTIN.test(value)) return false;
  return (
    GSTIN_STATES.has(Number(value.slice(0, 2))) &&
    panHolderType(value.slice(2, 12)) &&
    gstinCheckChar(value.slice(0, 14)) === value[14]
  );
}

function mobile(value: string): boolean {
  let digits = digitsOf(value);
  if (digits.length === 12 && digits.startsWith("91")) digits = digits.slice(2);
  else if (digits.length === 11 && digits.startsWith("0")) digits = digits.slice(1);
  return digits.length === 10 && "6789".includes(digits[0]!) && new Set(digits).size >= 3;
}

function luhn(value: string): boolean {
  const digits = digitsOf(value);
  return digits.length >= 13 && digits.length <= 19 && !allSame(digits) && luhnValid(digits);
}

function upiHandle(value: string): boolean {
  const at = value.lastIndexOf("@");
  if (at < 0) return false;
  const handle = value.slice(0, at);
  return (
    charCount(handle) <= 64 && UPI_HANDLE.test(handle) && UPI_PROVIDER.test(value.slice(at + 1))
  );
}

function vehicleRegion(value: string): boolean {
  const compact = value.replace(SEPARATORS, "");
  if (BHARAT.test(compact)) {
    const year = Number(compact.slice(0, 2));
    return DATA.bharat_series_min_year <= year && year <= new Date().getFullYear() % 100;
  }
  return REGIONS.has(compact.slice(0, 2));
}

function licenceRegionYear(value: string): boolean {
  const compact = value.replace(SEPARATORS, "");
  if (!LICENCE.test(compact)) return false;
  const year = Number(compact.slice(4, 8));
  return (
    REGIONS.has(compact.slice(0, 2)) &&
    DATA.licence_min_year <= year &&
    year <= new Date().getFullYear()
  );
}

/** Year, month and day of a date written with numbers or a month name, if it parses. */
export function dateParts(value: string): [number, number, number] | null {
  const numbers = value.match(DATE_NUMBERS) ?? [];
  const words = (value.match(DATE_WORDS) ?? [])
    .map((word) => word.toLowerCase())
    .filter((word) => !ORDINALS.has(word));
  if (words.length > 0) {
    const month = MONTHS.get(words[0]!);
    if (words.length !== 1 || month === undefined || numbers.length !== 2) return null;
    const [day, year] = numbers[0].length <= numbers[1]!.length ? numbers : numbers.reverse();
    return [Number(year), month, Number(day)];
  }
  if (numbers.length !== 3) return null;
  const [a, b, c] = numbers as [string, string, string];
  return a.length === 4 ? [Number(a), Number(b), Number(c)] : [Number(c), Number(b), Number(a)];
}

/** Whether year-month-day is a real calendar date (years 1 to 9999). */
export function isDate(year: number, month: number, day: number): boolean {
  if (year < 1 || year > 9999 || month < 1 || month > 12 || day < 1) return false;
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]!;
  return day <= days;
}

function today(): [number, number, number] {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()];
}

function notAfter(a: [number, number, number], b: [number, number, number]): boolean {
  return a[0] !== b[0] ? a[0] < b[0] : a[1] !== b[1] ? a[1] < b[1] : a[2] <= b[2];
}

function realDate(value: string): boolean {
  const parts = dateParts(value);
  if (parts === null || parts[0] < DATA.birth_min_year || String(parts[0]).length !== 4) {
    return false;
  }
  return isDate(...parts) && notAfter(parts, today());
}

export const VALIDATORS: Readonly<Record<string, Validator>> = {
  aadhaar_verhoeff: aadhaar,
  vid_verhoeff: vid,
  pan_holder_type: panHolderType,
  gstin_checksum: gstin,
  mobile,
  luhn,
  upi_handle: upiHandle,
  vehicle_region: vehicleRegion,
  dl_region_year: licenceRegionYear,
  real_date: realDate,
};
