// Text normalization with an exact map back to the original offsets.
//
// Detection runs on normalized text; every finding is mapped back to the exact
// span of the original text. Steps:
// 1. Always: digits of nine Indic scripts and full-width digits become ASCII,
//    Unicode spaces become plain spaces (one character for one character).
// 2. Always: invisible format characters (zero-width characters, soft hyphens,
//    direction marks, variation selectors) next to a digit, with a digit or a digit
//    separator on the other side, are removed; elsewhere they are kept,
//    because they are valid inside Indic words.
// 3. paranoid: in mostly-digit runs, look-alike letters become digits.
// 4. balanced and paranoid: separators inside a digit run that uses one
//    repeated separator are removed when the digit count fits an identifier.
// Only steps 2 and 4 remove characters, so the map only records removals.
import { ConfigurationError } from "./errors.js";
import { isAscii } from "./pyText.js";

export type Profile = "strict" | "balanced" | "paranoid";
export const PROFILES: readonly Profile[] = ["strict", "balanced", "paranoid"];

export const DIGIT_ZEROS = [
  0x0966, 0x09e6, 0x0a66, 0x0ae6, 0x0b66, 0x0be6, 0x0c66, 0x0ce6, 0x0d66, 0xff10,
];
const DIGIT_CLASS = DIGIT_ZEROS.map(
  (z) => `\\u{${z.toString(16)}}-\\u{${(z + 9).toString(16)}}`,
).join("");
const SPACE_CLASS = "\\u00a0\\u1680\\u2000-\\u200a\\u202f\\u205f\\u3000";
const TRANSLATABLE = new RegExp(`[${DIGIT_CLASS}${SPACE_CLASS}]`, "u");
const TRANSLATE_ALL = new RegExp(`[${DIGIT_CLASS}${SPACE_CLASS}]`, "gu");
const TRANSLATED_RUNS: [RegExp, string][] = [
  [new RegExp(`[${DIGIT_CLASS}]{1,1000}`, "gu"), "digits"],
  [new RegExp(`[${SPACE_CLASS}]{1,1000}`, "gu"), "spaces"],
];
const ZW =
  "\\u00ad\\u061c\\u180e\\u200b-\\u200f\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u206f\\ufe00-\\ufe0f\\ufeff";
const ZW_NEAR_DIGITS = new RegExp(
  `(?<=[0-9])[${ZW}]{1,1000}(?=[0-9 ./_-])|(?<=[ ./_-])[${ZW}]{1,1000}(?=[0-9])`,
  "gu",
);
const HAS_DIGIT = /[0-9]/u;

export const HOMOGLYPHS: Readonly<Record<string, string>> = {
  O: "0", o: "0", I: "1", l: "1", "|": "1", S: "5", B: "8",
}; // prettier-ignore
const GLYPH_CLASS = "0-9OoIlSB|";
// Up to two separator characters between digits: ASCII punctuation and blanks,
// except '|', which is read as a look-alike of 1.
const SEP_CLASS = " \\t!-/:-@\\[-`{~";
const GLYPH_RUN = new RegExp(
  `[${GLYPH_CLASS}](?:[${SEP_CLASS}]{0,2}[${GLYPH_CLASS}]){5,999}`,
  "gu",
);
const GLYPH_GROUP = new RegExp(`[${GLYPH_CLASS}]{1,80}`, "gu");
const GLYPH_TABLE = /[OoIl|SB]/gu;
const ALNUM_ASCII = /^[A-Za-z0-9]$/u;
const MIN_DIGIT_SHARE = 0.7;
const BALANCED_RUN =
  /(?<![0-9A-Za-z])(?<![0-9][ ./_])[0-9]{1,5}(?:[ ./_][0-9]{1,5}){1,18}(?![0-9A-Za-z]|[ ./_][0-9])/gu;
const PARANOID_RUN = new RegExp(
  `(?<![0-9A-Za-z])(?<![0-9][${SEP_CLASS}])(?<![0-9][${SEP_CLASS}][${SEP_CLASS}])` +
    `[0-9]{1,19}(?:[${SEP_CLASS}]{1,2}[0-9]{1,19}){1,39}` +
    `(?![0-9A-Za-z]|[${SEP_CLASS}]{1,2}[0-9])`,
  "gu",
);
const GROUPS = /[0-9]+|[^0-9]+/gu;
const ID_LENGTHS = new Set([9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]);
const SPACED_LENGTHS = new Set([...ID_LENGTHS, 6]);

type Span = [number, number];
export type Edit = [number, number, string];

/** Maps indices of normalized text to indices of the original text. */
export class OffsetMap {
  readonly #points: number[];
  readonly #shifts: number[];

  private constructor(points: number[], shifts: number[]) {
    this.#points = points;
    this.#shifts = shifts;
  }

  /** The map for sorted, non-overlapping removed original ranges. */
  static fromRemoved(removed: Iterable<Span>): OffsetMap {
    const points: number[] = [];
    const shifts: number[] = [];
    let total = 0;
    for (const [start, end] of removed) {
      total += end - start;
      points.push(end - total);
      shifts.push(total);
    }
    return new OffsetMap(points, shifts);
  }

  toOriginal(index: number): number {
    let lo = 0;
    let hi = this.#points.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (this.#points[mid]! <= index) lo = mid + 1;
      else hi = mid;
    }
    return lo > 0 ? index + this.#shifts[lo - 1]! : index;
  }

  /** Original span of normalized text[start:end]; inner removals are included. */
  spanToOriginal(start: number, end: number): Span {
    const first = this.toOriginal(start);
    return end <= start ? [first, first] : [first, this.toOriginal(end - 1) + 1];
  }
}

/** Normalized text, its offset map and what was changed where. */
export interface Normalized {
  text: string;
  offsets: OffsetMap;
  edits: Edit[];
}

interface EditIndex {
  ordered: Edit[];
  starts: number[];
  longest: number;
}

const EDIT_INDEX = new WeakMap<Normalized, EditIndex>();

function editIndex(normalized: Normalized): EditIndex {
  let index = EDIT_INDEX.get(normalized);
  if (index === undefined) {
    const ordered = [...normalized.edits].sort((x, y) => x[0] - y[0] || x[1] - y[1]);
    const longest = ordered.reduce((most, [a, b]) => Math.max(most, b - a), 0);
    index = { ordered, starts: ordered.map((e) => e[0]), longest };
    EDIT_INDEX.set(normalized, index);
  }
  return index;
}

function bisectLeft(sorted: number[], value: number): number {
  let lo = 0;
  let hi = sorted.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (sorted[mid]! < value) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Sorted names of the steps that changed the original span [start, end). */
export function effects(normalized: Normalized, start: number, end: number): string[] {
  const { ordered, starts, longest } = editIndex(normalized);
  const window = ordered.slice(bisectLeft(starts, start - longest), bisectLeft(starts, end));
  const kinds = new Set(window.filter(([a, b]) => a < end && start < b).map((e) => e[2]));
  return [...kinds].sort();
}

function merge(ranges: Span[]): Span[] {
  const merged: Span[] = [];
  for (const [start, end] of [...ranges].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    const last = merged[merged.length - 1];
    if (last !== undefined && start <= last[1]) last[1] = Math.max(end, last[1]);
    else merged.push([start, end]);
  }
  return merged;
}

function remove(text: string, ranges: Span[]): string {
  const parts: string[] = [];
  let last = 0;
  for (const [start, end] of ranges) {
    parts.push(text.slice(last, start));
    last = end;
  }
  parts.push(text.slice(last));
  return parts.join("");
}

function translateChar(ch: string): string {
  const code = ch.codePointAt(0)!;
  const zero = DIGIT_ZEROS.find((z) => z <= code && code <= z + 9);
  return zero === undefined ? " " : String(code - zero);
}

function translate(text: string): [string, Edit[]] {
  if (!TRANSLATABLE.test(text)) return [text, []];
  const translated = text.replace(TRANSLATE_ALL, translateChar);
  const edits: Edit[] = [];
  for (const [regex, kind] of TRANSLATED_RUNS) {
    for (const m of text.matchAll(regex)) edits.push([m.index, m.index + m[0].length, kind]);
  }
  return [translated, edits];
}

function fieldPipe(text: string, [start, end]: Span, singleDigits: boolean): boolean {
  if (text.slice(start, end) !== "|") return false;
  // Possible digit 1 at either end of a sequence of separated digits.
  return !singleDigits || (start > 0 && end < text.length);
}

/** Run bounds excluding word fragments and standalone field separators. */
function trimRun(text: string, start: number, end: number): Span | null {
  let groups: Span[] = [...text.slice(start, end).matchAll(GLYPH_GROUP)].map((m) => [
    start + m.index,
    start + m.index + m[0].length,
  ]);
  if (ALNUM_ASCII.test(text.slice(Math.max(0, start - 1), start))) groups = groups.slice(1);
  if (ALNUM_ASCII.test(text.slice(end, end + 1))) groups = groups.slice(0, -1);
  const singleDigits = groups.every(([a, b]) => b - a === 1);
  if (groups.length && fieldPipe(text, groups[0]!, singleDigits)) groups.shift();
  if (groups.length && fieldPipe(text, groups[groups.length - 1]!, singleDigits)) groups.pop();
  const first = groups[0];
  const last = groups[groups.length - 1];
  return first && last ? [first[0], last[1]] : null;
}

function mostlyDigits(run: string): boolean {
  let digits = 0;
  let glyphs = 0;
  for (const ch of run) {
    if (ch >= "0" && ch <= "9") digits++;
    else if (Object.hasOwn(HOMOGLYPHS, ch)) glyphs++;
  }
  const total = digits + glyphs;
  return glyphs > 0 && total >= 6 && total <= 80 && digits >= MIN_DIGIT_SHARE * total;
}

function replaceHomoglyphs(text: string): [string, Span[]] {
  const parts: string[] = [];
  const spans: Span[] = [];
  let last = 0;
  for (const match of text.matchAll(GLYPH_RUN)) {
    const span = trimRun(text, match.index, match.index + match[0].length);
    if (span === null || !mostlyDigits(text.slice(span[0], span[1]))) continue;
    const run = text.slice(span[0], span[1]).replace(GLYPH_TABLE, (ch) => HOMOGLYPHS[ch]!);
    parts.push(text.slice(last, span[0]), run);
    spans.push(span);
    last = span[1];
  }
  if (spans.length === 0) return [text, spans];
  parts.push(text.slice(last));
  return [parts.join(""), spans];
}

function balancedOk(sep: string, groups: string[], digits: number): boolean {
  if (sep === "." || sep === "/" || sep === "_") {
    return ID_LENGTHS.has(digits) && groups.every((g) => g.length <= 5);
  }
  return sep === " " && SPACED_LENGTHS.has(digits) && groups.every((g) => g.length === 1);
}

function paranoidOk(sep: string, groups: string[], digits: number): boolean {
  const standard = (sep === " " || sep === "-") && groups.every((g) => g.length >= 4);
  return SPACED_LENGTHS.has(digits) && !standard;
}

function collapsible(run: string, profile: Profile): boolean {
  const pieces = run.match(GROUPS) ?? [];
  const groups = pieces.filter((_, i) => i % 2 === 0);
  const seps = new Set(pieces.filter((_, i) => i % 2 === 1));
  if (seps.size !== 1) return false;
  const [sep] = seps as unknown as [string];
  const digits = groups.reduce((sum, g) => sum + g.length, 0);
  if (sep === "." && groups.length === 4 && groups.every((g) => g.length <= 3)) return false;
  if (balancedOk(sep, groups, digits)) return true;
  return profile === "paranoid" && paranoidOk(sep, groups, digits);
}

/** [separator ranges to remove, collapsed run spans]. */
function collapse(text: string, profile: Profile): [Span[], Span[]] {
  const regex = profile === "paranoid" ? PARANOID_RUN : BALANCED_RUN;
  const removed: Span[] = [];
  const runs: Span[] = [];
  for (const match of text.matchAll(regex)) {
    if (!collapsible(match[0], profile)) continue;
    const base = match.index;
    runs.push([base, base + match[0].length]);
    for (const m of match[0].matchAll(GROUPS)) {
      if (!(m[0][0]! >= "0" && m[0][0]! <= "9")) {
        removed.push([base + m.index, base + m.index + m[0].length]);
      }
    }
  }
  return [removed, runs];
}

export function checkProfile(profile: unknown): Profile {
  const found = PROFILES.find((known) => known === profile);
  if (found === undefined) {
    throw new ConfigurationError(`unknown profile; use one of ${PROFILES.join(", ")}`);
  }
  return found;
}

/** Steps for every profile: digits and spaces translated, zero-width characters removed. */
function always(text: string): { text: string; removed: Span[]; edits: Edit[] } {
  if (isAscii(text)) return { text, removed: [], edits: [] };
  const [translated, edits] = translate(text);
  const removed: Span[] = [...translated.matchAll(ZW_NEAR_DIGITS)].map((m) => [
    m.index,
    m.index + m[0].length,
  ]);
  for (const [a, b] of removed) edits.push([a, b, "zero_width"]);
  return { text: remove(translated, removed), removed, edits };
}

/** Normalize `text` and keep a record of every change. */
export function normalizeDetailed(text: string, profile: Profile = "balanced"): Normalized {
  checkProfile(profile);
  const first = always(text);
  const { removed, edits } = first;
  let current = first.text;
  const firstMap = OffsetMap.fromRemoved(removed);
  if (profile === "strict" || !HAS_DIGIT.test(current)) {
    return { text: current, offsets: firstMap, edits };
  }
  if (profile === "paranoid") {
    const [replaced, glyphSpans] = replaceHomoglyphs(current);
    current = replaced;
    for (const [a, b] of glyphSpans) edits.push([...firstMap.spanToOriginal(a, b), "homoglyphs"]);
  }
  const [separators, runs] = collapse(current, profile);
  if (separators.length === 0) return { text: current, offsets: firstMap, edits };
  for (const [a, b] of runs) edits.push([...firstMap.spanToOriginal(a, b), "separators"]);
  const original: Span[] = [];
  for (const [a, b] of separators) {
    for (let i = a; i < b; i++) {
      const at = firstMap.toOriginal(i);
      original.push([at, at + 1]);
    }
  }
  const all = merge([...removed, ...original]);
  return { text: remove(current, separators), offsets: OffsetMap.fromRemoved(all), edits };
}

/** The normalized text and the map back to original offsets. */
export function normalize(text: string, profile: Profile = "balanced"): [string, OffsetMap] {
  const result = normalizeDetailed(text, profile);
  return [result.text, result.offsets];
}
