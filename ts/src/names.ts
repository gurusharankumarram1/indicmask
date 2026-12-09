// Names, found only right after a cue word: honorifics ("Mr", "Smt", "श्री"),
// self-introductions ("my name is", "mera naam", "मेरा नाम") and form fields on
// one line ("Name:", "नाम:"). A name has at most a few words, never digits or a
// danda, and ends before the first stopword, honorific, context word or number
// word. A listed non-name word as the first word means the cue was not one:
// "Sri Lanka" is a country, "Ms Word" a program, "myself Yesterday" a day. A
// listed business word anywhere in the name means it names a business: "Shri
// Sagar Traders" is a shop. Other words are kept, so "Mr Ravi Lanka" is a name.
//
// Honorifics are case-sensitive and need a capitalized name; the other cues
// accept any case and are matched on the ASCII-lowercased text. A form field
// must start with a capital letter ("Name:", "NAME:"): "name:" is usually a
// key in a configuration file. Each cue kind is one regular expression: the cue
// words, then the name inside a lookahead, so a name never hides the next cue.
import { WORD_CHARS, type Hit } from "./context.js";
import { charCount, chars, escapeRegex } from "./pyText.js";
import { maxWidth } from "./regexWidth.js";
import {
  LEXICONS,
  NAME_RULES,
  NUMBERS,
  type Lexicon,
  type NameCue,
  type NameRules,
  type NumberWords,
} from "./spec.js";

const BOUNDARY_AFTER = `(?:(?<![${WORD_CHARS}])|(?![${WORD_CHARS}]))`;

/** A name found after a cue: the cue's id and score, the name's span, the cue word. */
export interface NameMatch {
  recognizerId: string;
  start: number;
  end: number;
  score: number;
  cue: string;
}

function lowerCaseStart(text: string, start: number): boolean {
  const first = String.fromCodePoint(text.codePointAt(start)!);
  return first !== first.toUpperCase();
}

function longestFirst(words: Iterable<string>): string[] {
  const length = (w: string): number => charCount(w);
  return [...new Set(words)].sort((a, b) => length(b) - length(a) || (a < b ? -1 : a > b ? 1 : 0));
}

function wordsOf(lexicon: Lexicon, cue: NameCue["cue"]): readonly string[] {
  return cue === "honorifics" ? lexicon.honorifics : lexicon.name_cues[cue];
}

function cueWords(cue: NameCue, lexicons: readonly Lexicon[]): string[] {
  const words = lexicons.flatMap((lexicon) => wordsOf(lexicon, cue.cue));
  return longestFirst(cue.case_sensitive ? words : words.map((w) => w.toLowerCase()));
}

function branch(word: string): string {
  // The first character leads, so the engine can skip to places where a cue may
  // start; the word boundary is checked right after it.
  const [head = "", ...rest] = chars(word);
  const first = escapeRegex(head);
  return `${first}(?<![${WORD_CHARS}]${first})${escapeRegex(rest.join(""))}`;
}

function namePattern(rules: NameRules, latin: NameCue["latin"]): string {
  const more = rules.max_words - 1;
  const words = (kind: keyof NameRules["words"]): string => {
    const one = rules.words[kind];
    return more ? `${one}(?:${rules.word_separator}${one}){0,${String(more)}}` : one;
  };
  return `(?:${words(latin)})|(?:${words("devanagari")})`;
}

/** Pattern per cue id: a cue word, then a lookahead whose group 1 is the name. */
export function namePatterns(rules: NameRules, lexicons: readonly Lexicon[]): Map<string, string> {
  const honorifics = longestFirst(lexicons.flatMap((lexicon) => lexicon.honorifics));
  const titles = honorifics.map(escapeRegex).join("|");
  const notTitle = titles ? `(?!(?:${titles})(?![${WORD_CHARS}]))` : "";
  const patterns = new Map<string, string>();
  for (const cue of rules.cues) {
    const words = cueWords(cue, lexicons);
    if (words.length === 0) continue;
    const branches = words.map(branch).join("|");
    const name = namePattern(rules, cue.latin);
    patterns.set(
      cue.id,
      `(?:${branches})${BOUNDARY_AFTER}(?=${cue.separator}${notTitle}(${name})${rules.end})`,
    );
  }
  return patterns;
}

/** Finds names after cue words. */
export class NameFinder {
  readonly maxSpan: number;
  readonly #cues: [NameCue, RegExp][];
  readonly #honorifics: ReadonlySet<string>;
  readonly #nonNames: ReadonlySet<string>;
  readonly #business: ReadonlySet<string>;
  readonly #enders: ReadonlySet<string>;

  constructor(rules: NameRules, lexicons: readonly Lexicon[], numbers: readonly NumberWords[]) {
    const patterns = namePatterns(rules, lexicons);
    this.#cues = rules.cues
      .filter((cue) => patterns.has(cue.id))
      .map((cue) => [cue, new RegExp(patterns.get(cue.id)!, "gdu")]);
    this.#honorifics = new Set(lexicons.flatMap((lexicon) => lexicon.honorifics));
    this.#nonNames = new Set(lexicons.flatMap((l) => l.non_names.map((w) => w.toLowerCase())));
    this.#business = new Set(lexicons.flatMap((l) => l.business_words.map((w) => w.toLowerCase())));
    const enders = [
      ...lexicons.flatMap((lexicon) => lexicon.stopwords),
      ...lexicons.flatMap((lexicon) => Object.values(lexicon.context).flat()),
      ...numbers.flatMap((n) =>
        [...Object.values(n.digits), ...Object.values(n.multipliers)].flat(),
      ),
    ];
    this.#enders = new Set(enders.filter((w) => !w.includes(" ")).map((w) => w.toLowerCase()));
    const cueLengths = rules.cues.flatMap((c) => cueWords(c, lexicons).map(charCount));
    const nameWidths = rules.cues.map((c) =>
      maxWidth(`${c.separator}(${namePattern(rules, c.latin)})`),
    );
    this.maxSpan = Math.max(0, ...cueLengths) + Math.max(...nameWidths);
  }

  /** Names in `text`, given its ASCII-lowercased form and its word-scan hits. */
  find(text: string, lowered: string, hits: readonly Hit[]): NameMatch[] {
    const present = this.#cueKinds(text, hits);
    const found: NameMatch[] = [];
    for (const [cue, regex] of this.#cues) {
      if (!present.has(cue.cue)) continue;
      for (const match of (cue.case_sensitive ? text : lowered).matchAll(regex)) {
        if (cue.capital_first && lowerCaseStart(text, match.index)) continue;
        const [start, nameEnd] = match.indices![1]!;
        const end = this.#endBeforeStopword(text, start, nameEnd);
        if (end && !this.#notAName(lowered.slice(start, end))) {
          found.push({
            recognizerId: cue.id,
            start,
            end,
            score: cue.base_score,
            cue: match[0].toLowerCase(),
          });
        }
      }
    }
    return found;
  }

  /** A non-name first word ("Lanka"), or a business word anywhere ("Sagar Traders"). */
  #notAName(name: string): boolean {
    const words = name.split(" ");
    return this.#nonNames.has(words[0]!) || words.some((word) => this.#business.has(word));
  }

  /** Cue kinds with at least one cue word in the text (honorifics in their exact case). */
  #cueKinds(text: string, hits: readonly Hit[]): Set<string> {
    const kinds = new Set<string>();
    for (const hit of hits) {
      for (const key of hit.keys) {
        if (!key.startsWith("#cue:")) continue;
        if (key !== "#cue:honorifics" || this.#honorifics.has(text.slice(hit.start, hit.end))) {
          kinds.add(key.slice(5));
        }
      }
    }
    return kinds;
  }

  /** End of the words before the first word that ends a name; 0 if the first does. */
  #endBeforeStopword(text: string, start: number, end: number): number {
    let kept = 0;
    let position = start;
    for (const word of text.slice(start, end).split(" ")) {
      if (word) {
        if (this.#enders.has(word.toLowerCase()) || this.#honorifics.has(word)) break;
        kept = position + word.length;
      }
      position += word.length + 1;
    }
    return kept;
  }
}

let defaultFinder: NameFinder | null = null;

/** The name finder of the packaged spec, built once. */
export function defaultNameFinder(): NameFinder {
  defaultFinder ??= new NameFinder(NAME_RULES, LEXICONS, NUMBERS);
  return defaultFinder;
}
