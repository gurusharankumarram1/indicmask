// String rules the Python engine relies on, written out explicitly so that both
// engines treat every character the same way: Python's whitespace, its
// upper/lower-case tests, ASCII-only lowercasing, rounding, and regex escaping.

// Characters for which Python's str.isspace() is true.
const SPACE_CLASS =
  "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const SPACE = new RegExp(`^[${SPACE_CLASS}]$`, "u");
const SPACES = new RegExp(`[${SPACE_CLASS}]+`, "u");
const ASCII_ALNUM = /^[A-Za-z0-9]$/u;
const NON_ASCII = /[^\x00-\x7f]/u;
const UPPER_RUN = /[A-Z]+/gu;
const CASED = /[\p{Lowercase}\p{Uppercase}\p{Lt}]/u;
const LOWER_OR_TITLE = /[\p{Lowercase}\p{Lt}]/u;
const UPPER_OR_TITLE = /[\p{Uppercase}\p{Lt}]/u;
const SYNTAX = /[\\^$.*+?()[\]{}|/]/gu;
// Without the u flag, this class matches each half of a surrogate pair.
const SURROGATE = /[\ud800-\udfff]/;
const CLASS_SYNTAX = /[\\^$.*+?()[\]{}|/-]/gu;

/** The code points of `text`, as Python iterates a string. */
export function chars(text: string): string[] {
  return Array.from(text);
}

/** Number of code points: Python's `len(text)`. */
export function charCount(text: string): number {
  return codePointCount(text, 0, text.length);
}

export function isAscii(text: string): boolean {
  return !NON_ASCII.test(text);
}

/** Python's `ch.isspace()`. */
export function isSpace(ch: string): boolean {
  return SPACE.test(ch);
}

/** A space or ASCII punctuation: a character that separates parts of a value. */
export function isSeparator(ch: string): boolean {
  return isSpace(ch) || (ch.length === 1 && ch < "\x80" && !ASCII_ALNUM.test(ch));
}

/** Python's `str.split()`: words between runs of whitespace. */
export function splitWords(text: string): string[] {
  return text.split(SPACES).filter((word) => word !== "");
}

/** Python's `str.isupper()`: at least one cased character and none lowercase. */
export function isUpper(text: string): boolean {
  return CASED.test(text) && !LOWER_OR_TITLE.test(text);
}

/** Python's `str.islower()`: at least one cased character and none uppercase. */
export function isLower(text: string): boolean {
  return CASED.test(text) && !UPPER_OR_TITLE.test(text);
}

/** ASCII letters lowercased, everything else unchanged: same length, same offsets. */
export function asciiLower(text: string): string {
  return isAscii(text) ? text.toLowerCase() : text.replace(UPPER_RUN, (run) => run.toLowerCase());
}

/** Python's `round(x, 2)`: exact ties go to the even neighbour. */
export function round2(x: number): number {
  const scaled = x * 100;
  if (Number.isInteger(x * 8) && Math.abs(scaled - Math.trunc(scaled)) === 0.5) {
    const low = Math.floor(scaled);
    return (low % 2 === 0 ? low : low + 1) / 100;
  }
  return Number(x.toFixed(2));
}

/** `text` as a literal inside a regular expression with the `u` flag. */
export function escapeRegex(text: string): string {
  return text.replace(SYNTAX, "\\$&");
}

/** `text` as literal characters inside a `[...]` class with the `u` flag. */
export function escapeClass(text: string): string {
  return text.replace(CLASS_SYNTAX, "\\$&");
}

/** Number of code points in text[start:end] (UTF-16 indices). */
export function codePointCount(text: string, start: number, end: number): number {
  let count = 0;
  for (let i = start; i < end; i++) {
    const unit = text.charCodeAt(i);
    if (unit < 0xdc00 || unit > 0xdfff || i === start) count++;
    else if (!isHigh(text.charCodeAt(i - 1))) count++;
  }
  return count;
}

function isHigh(unit: number): boolean {
  return unit >= 0xd800 && unit <= 0xdbff;
}

/** Whether `text` holds a surrogate code unit (a character outside the BMP). */
export function hasSurrogates(text: string): boolean {
  return SURROGATE.test(text);
}
