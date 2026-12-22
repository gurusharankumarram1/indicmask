// One scan finds every listed word: context words, name cues and number words.
//
// All approved languages share one combined regular expression per script: one
// for ASCII words and one for the others, which runs only when the text holds a
// character that one of those words starts with. A candidate finds nearby
// context words with a binary search instead of rescanning its surroundings;
// name and transcript detection read the same hits.
//
// Kinds are context keys ("PHONE") and internal kinds that start with '#':
// `#cue:honorifics`, `#cue:self_intro`, `#cue:form_fields`, `#digit:7`,
// `#mul:2` and `#fill`.
//
// Words match whole tokens: Latin words are not part of a longer Latin word,
// Indic words are not next to another letter or vowel sign of an Indic script.
// Digits next to a word do not break it ("mobile9876543210"). A word that ends
// in punctuation ("name:") may be followed by anything.
import {
  asciiLower,
  charCount,
  chars,
  codePointCount,
  escapeClass,
  escapeRegex,
  hasSurrogates,
  isAscii,
} from "./pyText.js";
import { LEXICONS, NUMBERS, type Lexicon, type NumberWords } from "./spec.js";

// Letters, Indic letters and signs. The danda (U+0964, U+0965), Devanagari
// digits and the underscore of snake_case keys ("account_number") separate words.
export const WORD_CHARS = "A-Za-z\\u0900-\\u0963\\u0971-\\u0dff";

const FIELD_BREAK = /[0-9,;|\t\r\n\u0085\u2028\u2029।]/u;
const NEXT_VALUE = /^(?:_(?:no|number))?\.?[ \t]{0,8}[:=0-9]/u;

interface Trie {
  [ch: string]: Trie;
}

function trieBody(node: Trie): string {
  const keys = Object.keys(node).sort();
  const branches = keys
    .filter((ch) => ch !== "")
    .map((ch) => escapeRegex(ch) + trieBody(node[ch]!));
  if (branches.length === 0) return "";
  const body = branches.length === 1 ? branches[0]! : `(?:${branches.join("|")})`;
  if (!keys.includes("")) return body;
  return branches.length === 1 ? `(?:${body})?` : `${body}?`;
}

/** One regex for many words, shaped as a prefix tree; longer words win. */
export function triePattern(words: readonly string[]): string {
  const root: Trie = Object.create(null) as Trie;
  for (const word of words) {
    let node = root;
    for (const ch of word) node = node[ch] ??= Object.create(null) as Trie;
    node[""] = Object.create(null) as Trie;
  }
  return trieBody(root);
}

function compileWords(words: readonly string[]): RegExp {
  const w = WORD_CHARS;
  return new RegExp(`(?<![${w}])(?:${triePattern(words)})(?:(?<![${w}])|(?![${w}]))`, "gu");
}

/** One listed word in a text: its span, its lowercased form and its kinds. */
export interface Hit {
  start: number;
  end: number;
  word: string;
  keys: ReadonlySet<string>;
}

function compareHits(a: Hit, b: Hit): number {
  return a.start - b.start || a.end - b.end || (a.word < b.word ? -1 : a.word > b.word ? 1 : 0);
}

/** Positions of listed words in one text. */
export class ContextHits {
  readonly lowered: string;
  readonly #hits: Hit[];
  readonly #longest: number;
  readonly #astral: boolean;

  constructor(hits: Hit[], longest: number, lowered: string, astral: boolean) {
    this.#hits = hits.sort(compareHits);
    this.#longest = longest;
    this.lowered = lowered;
    this.#astral = astral;
  }

  /** Every hit, sorted by position. */
  items(): readonly Hit[] {
    return this.#hits;
  }

  /** Distance in characters (code points, as in Python) between two positions. */
  #distance(from: number, to: number): number {
    return this.#astral ? codePointCount(this.lowered, from, to) : to - from;
  }

  #gap(hit: Hit, start: number, end: number, before: number, after: number): number | null {
    if (hit.end <= start) {
      const gap = this.#distance(hit.end, start);
      return gap <= before ? gap : null;
    }
    if (hit.start >= end) {
      const gap = this.#distance(end, hit.start);
      return gap <= after ? gap : null;
    }
    return null;
  }

  #first(position: number): number {
    let lo = 0;
    let hi = this.#hits.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (this.#hits[mid]!.start < position) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  #window(start: number, end: number, before: number, after: number): [number, number] {
    // UTF-16 distances are at most twice the code point distances.
    const reach = this.#astral ? 2 : 1;
    const lo = this.#first(start - reach * (before + this.#longest));
    const hi = this.#first(end + reach * after + 1);
    return [lo, hi];
  }

  #sameField(hit: Hit, start: number, end: number): boolean {
    if (hit.end <= start) return !FIELD_BREAK.test(this.lowered.slice(hit.end, start));
    return !(
      FIELD_BREAK.test(this.lowered.slice(end, hit.start)) ||
      NEXT_VALUE.test(this.lowered.slice(hit.end, hit.end + 17))
    );
  }

  /** A preceding bank cue and no Aadhaar or card cue in the same field. */
  bankAccountPriority(start: number, end: number, before: number, after: number): boolean {
    const [lo, hi] = this.#window(start, end, before, after);
    let account = false;
    for (let i = lo; i < hi; i++) {
      const hit = this.#hits[i]!;
      if (this.#gap(hit, start, end, before, after) === null) continue;
      if (!this.#sameField(hit, start, end)) continue;
      if (hit.keys.has("AADHAAR") || hit.keys.has("CARD")) return false;
      if (hit.end <= start && hit.keys.has("BANK_ACCOUNT")) account = true;
    }
    return account;
  }

  /** The nearest word for `key` within the window around [start, end), if any. */
  wordNear(key: string, start: number, end: number, before: number, after: number): string | null {
    const [lo, hi] = this.#window(start, end, before, after);
    let best: [number, string] | null = null;
    for (let i = lo; i < hi; i++) {
      const hit = this.#hits[i]!;
      if (!hit.keys.has(key)) continue;
      const gap = this.#gap(hit, start, end, before, after);
      if (gap !== null && (best === null || gap < best[0])) best = [gap, hit.word];
    }
    return best ? best[1] : null;
  }
}

function wordKinds(
  lexicons: readonly Lexicon[],
  numbers: readonly NumberWords[],
): Map<string, Set<string>> {
  const kinds = new Map<string, Set<string>>();
  const add = (words: readonly string[], kind: string): void => {
    for (const word of words) {
      const lower = word.toLowerCase();
      const set = kinds.get(lower) ?? new Set<string>();
      set.add(kind);
      kinds.set(lower, set);
    }
  };
  for (const lexicon of lexicons) {
    for (const [key, values] of Object.entries(lexicon.context)) add(values, key);
    add(lexicon.honorifics, "#cue:honorifics");
    add(lexicon.name_cues.self_intro, "#cue:self_intro");
    add(lexicon.name_cues.form_fields, "#cue:form_fields");
  }
  for (const number of numbers) {
    for (const [digit, words] of Object.entries(number.digits)) add(words, `#digit:${digit}`);
    for (const [times, words] of Object.entries(number.multipliers)) add(words, `#mul:${times}`);
    add(number.fillers, "#fill");
  }
  return kinds;
}

/** Compiled listed words of all loaded languages. */
export class ContextIndex {
  readonly #keys: Map<string, ReadonlySet<string>>;
  readonly #longest: number;
  readonly #plain: RegExp | null;
  readonly #other: RegExp | null;
  readonly #gate: RegExp | null;

  constructor(lexicons: readonly Lexicon[], numbers: readonly NumberWords[] = []) {
    this.#keys = wordKinds(lexicons, numbers);
    const words = [...this.#keys.keys()];
    this.#longest = Math.max(0, ...words.map((w) => charCount(w)));
    const plain = words.filter((w) => isAscii(w)).sort();
    const other = words.filter((w) => !isAscii(w)).sort();
    this.#plain = plain.length ? compileWords(plain) : null;
    this.#other = other.length ? compileWords(other) : null;
    const firsts = [...new Set(other.map((w) => escapeClass(chars(w)[0]!)))].sort().join("");
    this.#gate = other.length ? new RegExp(`[${firsts}]`, "u") : null;
  }

  scan(text: string): ContextHits {
    const plainText = isAscii(text);
    const lowered = asciiLower(text);
    const hits: Hit[] = [];
    for (const regex of [this.#plain, this.#other]) {
      if (regex === null) continue;
      if (regex === this.#other && (plainText || !this.#gate!.test(lowered))) continue;
      for (const m of lowered.matchAll(regex)) {
        const word = m[0];
        hits.push({
          start: m.index,
          end: m.index + word.length,
          word,
          keys: this.#keys.get(word)!,
        });
      }
    }
    return new ContextHits(hits, this.#longest, lowered, !plainText && hasSurrogates(text));
  }
}

let defaultIndex: ContextIndex | null = null;

/** The index of the packaged spec, built once. */
export function defaultContextIndex(): ContextIndex {
  defaultIndex ??= new ContextIndex(LEXICONS, NUMBERS);
  return defaultIndex;
}
