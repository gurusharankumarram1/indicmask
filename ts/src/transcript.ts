// Transcript mode: identifiers written as number words ("nau aath saat ...",
// "double nine triple four", "नौ आठ सात"). Number words, multipliers and digit
// groups next to each other form a run; one filler (a comma, a dash, "and",
// "aur", "फिर") may sit between two tokens. A run longer than the cap is not
// read at all. Ambiguous words ("do", "ek", "no", "sat") count only inside a run
// of at least four number tokens. In automatic mode a run needs a few more
// tokens, and every run must contain a number word. A digit group that alone is
// a complete valid number ends a run. When a run's digits match a target (a
// mobile number, an Aadhaar, a card or a PIN code) and pass its validator, the
// run is reported as that entity, covering the original words.
import { defaultContextIndex, type Hit } from "./context.js";
import { charCount, escapeClass } from "./pyText.js";
import { maxWidth } from "./regexWidth.js";
import { NUMBERS, TRANSCRIPT_RULES, type NumberWords, type TranscriptRules } from "./spec.js";
import type { TranscriptTarget } from "./spec.js";
import { VALIDATORS, type Validator } from "./validators.js";

export type TranscriptMode = "auto" | "on" | "off";
export const MODES: readonly TranscriptMode[] = ["auto", "on", "off"];
const GAP = 3; // spaces allowed on each side of a filler
const GAP_TEXT = String(GAP);

export interface Token {
  start: number;
  end: number;
  /** "digit" (a number word), "group" (digits), "whole" (a complete number), "mul", "fill" */
  kind: string;
  digits: string;
  times: number;
  ambiguous: boolean;
}

/** A run whose digits are an entity. */
export interface Spoken {
  target: TranscriptTarget;
  start: number;
  end: number;
}

type WordKind = Omit<Token, "start" | "end">;
type Step = "filler" | "append" | "start" | "end";

/** Word -> kind; a digit beats a multiplier beats a filler. */
function wordKinds(numbers: readonly NumberWords[]): Map<string, WordKind> {
  const ambiguous = new Set(numbers.flatMap((n) => n.ambiguous));
  const kinds = new Map<string, WordKind>();
  for (const n of numbers) {
    for (const word of n.fillers) {
      const lower = word.toLowerCase();
      if (!kinds.has(lower))
        kinds.set(lower, { kind: "fill", digits: "", times: 0, ambiguous: false });
    }
  }
  for (const n of numbers) {
    for (const [times, words] of Object.entries(n.multipliers)) {
      for (const word of words) {
        kinds.set(word.toLowerCase(), {
          kind: "mul",
          digits: "",
          times: Number(times),
          ambiguous: ambiguous.has(word),
        });
      }
    }
  }
  for (const n of numbers) {
    for (const [digit, words] of Object.entries(n.digits)) {
      for (const word of words) {
        kinds.set(word.toLowerCase(), {
          kind: "digit",
          digits: digit,
          times: 0,
          ambiguous: ambiguous.has(word),
        });
      }
    }
  }
  return kinds;
}

function compareTokens(a: Token, b: Token): number {
  return (
    a.start - b.start ||
    a.end - b.end ||
    (a.kind < b.kind ? -1 : a.kind > b.kind ? 1 : 0) ||
    (a.digits < b.digits ? -1 : a.digits > b.digits ? 1 : 0)
  );
}

function full(pattern: string): RegExp {
  return new RegExp(`^(?:${pattern})$`, "u");
}

/** `pos` moved over up to GAP spaces forwards (step 1) or backwards (step -1). */
function skipSpaces(text: string, pos: number, step: 1 | -1): number {
  for (let n = 0; n < GAP; n++) {
    const next = step > 0 ? pos : pos - 1;
    if (next < 0 || next >= text.length || text[next] !== " ") break;
    pos += step;
  }
  return pos;
}

function digitAt(text: string, pos: number): boolean {
  return pos >= 0 && pos < text.length && text[pos]! >= "0" && text[pos]! <= "9";
}

/** Reads runs of number words and digit groups out of a scanned text. */
export class TranscriptReader {
  readonly maxSpan: number;
  readonly #rules: TranscriptRules;
  readonly #kinds: Map<string, WordKind>;
  readonly #groups: RegExp;
  readonly #spaceGap: RegExp;
  readonly #markGap: RegExp;
  readonly #markGapAt: RegExp;
  readonly #targets: [TranscriptTarget, RegExp, Validator | null][];

  constructor(rules: TranscriptRules, numbers: readonly NumberWords[]) {
    this.#rules = rules;
    this.#kinds = wordKinds(numbers);
    this.#groups = new RegExp(`(?<![0-9A-Za-z])${rules.digit_group}(?![0-9A-Za-z])`, "gu");
    const marks = escapeClass(rules.filler_marks);
    const markGap = ` {0,${GAP_TEXT}}(?:[${marks}] {0,${GAP_TEXT}})?`;
    this.#spaceGap = full(` {0,${GAP_TEXT}}`);
    this.#markGap = full(markGap);
    this.#markGapAt = new RegExp(markGap, "uy");
    this.#targets = rules.targets.map((t) => [
      t,
      full(t.digits),
      t.validator ? VALIDATORS[t.validator]! : null,
    ]);
    const words = numbers.flatMap((n) =>
      [...Object.values(n.digits), ...Object.values(n.multipliers), n.fillers].flat(),
    );
    const longest = Math.max(maxWidth(rules.digit_group), ...words.map(charCount));
    this.maxSpan = rules.max_tokens * (longest + 2 * GAP + longest + 1);
  }

  #tokens(text: string, hits: readonly Hit[]): Token[] {
    const words: Token[] = [];
    for (const hit of hits) {
      const kind = this.#kinds.get(hit.word);
      if (kind !== undefined) words.push({ start: hit.start, end: hit.end, ...kind });
    }
    const starts = new Map(words.map((t) => [t.start, t]));
    const ends = new Map(words.map((t) => [t.end, t]));
    const numbers = words.filter((t) => t.kind === "digit" || t.kind === "mul");
    // One number word alone stands for at most one digit, too few for any target,
    // so the full read is needed only when some word has a neighbor.
    if (!numbers.some((t) => this.#hasNeighbor(text, t, starts, ends))) return [];
    const groups: Token[] = [...text.matchAll(this.#groups)].map((m) => ({
      start: m.index,
      end: m.index + m[0].length,
      kind: this.#complete(m[0]) ? "whole" : "group",
      digits: m[0],
      times: 0,
      ambiguous: false,
    }));
    return [...words, ...groups].sort(compareTokens);
  }

  /** Whether a digit group alone is a valid number of a target that has a validator. */
  #complete(digits: string): boolean {
    return this.#targets.some(
      ([, regex, check]) => check !== null && regex.test(digits) && check(digits),
    );
  }

  /** Whether a number token may sit right before or after `word` (never misses one). */
  #hasNeighbor(
    text: string,
    word: Token,
    starts: Map<number, Token>,
    ends: Map<number, Token>,
  ): boolean {
    return this.#rightNeighbor(text, word, starts) || this.#leftNeighbor(text, word, ends);
  }

  #rightNeighbor(text: string, word: Token, starts: Map<number, Token>): boolean {
    this.#markGapAt.lastIndex = word.end;
    const right = word.end + (this.#markGapAt.exec(text)?.[0].length ?? 0);
    let after = starts.get(right);
    if (after?.kind === "fill") after = starts.get(skipSpaces(text, after.end, 1));
    return (after !== undefined && after.kind !== "fill") || digitAt(text, right);
  }

  #leftNeighbor(text: string, word: Token, ends: Map<number, Token>): boolean {
    let left = skipSpaces(text, word.start, -1);
    if (left && this.#rules.filler_marks.includes(text[left - 1]!)) {
      left = skipSpaces(text, left - 1, -1);
    }
    let before = ends.get(left);
    if (before?.kind === "fill") before = ends.get(skipSpaces(text, before.start, -1));
    return (before !== undefined && before.kind !== "fill") || digitAt(text, left - 1);
  }

  #gapOk(gap: RegExp, text: string, from: number, to: number): boolean {
    return from <= to && gap.test(text.slice(from, to));
  }

  *#rawRuns(text: string, tokens: Token[]): Generator<Token[]> {
    let current: Token[] = [];
    let filler: Token | null = null;
    for (const token of tokens) {
      const step = this.#step(text, current, filler, token);
      if (step === "filler") {
        filler = token;
        continue;
      }
      filler = null;
      if (step === "append") {
        current.push(token);
        continue;
      }
      if (current.length) yield current;
      current = step === "start" ? [token] : [];
    }
    if (current.length) yield current;
  }

  /** What `token` does to the current run: joins it, waits as its filler, starts or ends one. */
  #step(text: string, current: Token[], filler: Token | null, token: Token): Step {
    const last = current[current.length - 1];
    if (token.kind === "whole") return "end"; // a complete number on its own: a boundary
    if (token.kind === "fill") {
      const joins = last !== undefined && filler === null;
      return joins && this.#gapOk(this.#spaceGap, text, last.end, token.start) ? "filler" : "end";
    }
    if (last === undefined) return "start";
    const gap = filler ? this.#spaceGap : this.#markGap;
    return this.#gapOk(gap, text, (filler ?? last).end, token.start) ? "append" : "start";
  }

  /** A short run without its ambiguous words, split where they were. */
  #unambiguous(run: Token[]): Token[][] {
    if (run.length >= this.#rules.ambiguous_min_tokens) return [run];
    const parts: Token[][] = [[]];
    for (const token of run) {
      if (token.ambiguous) parts.push([]);
      else parts[parts.length - 1]!.push(token);
    }
    return parts.filter((part) => part.length > 0);
  }

  /** Runs that the mode reads, in text order. */
  runs(text: string, hits: readonly Hit[], mode: TranscriptMode): Token[][] {
    if (mode === "off") return [];
    const least = mode === "on" ? 1 : this.#rules.min_tokens_auto;
    const found: Token[][] = [];
    for (const run of this.#rawRuns(text, this.#tokens(text, hits))) {
      if (run.length > this.#rules.max_tokens) continue;
      for (const part of this.#unambiguous(run)) {
        if (part.length >= least && part.some((t) => t.kind !== "group")) found.push(part);
      }
    }
    return found;
  }

  /** The digits a run stands for, or null when a multiplier is misplaced. */
  static digits(run: readonly Token[]): string | null {
    const out: string[] = [];
    let times = 0;
    for (const token of run) {
      if (token.kind === "mul") {
        if (times) return null;
        times = token.times;
      } else if (times) {
        if (token.digits.length !== 1) return null;
        out.push(token.digits.repeat(times));
        times = 0;
      } else {
        out.push(token.digits);
      }
    }
    return times ? null : out.join("");
  }

  /** Runs whose digits are one of the wanted entities. */
  find(
    text: string,
    hits: readonly Hit[],
    mode: TranscriptMode,
    entities: ReadonlySet<string>,
  ): Spoken[] {
    const found: Spoken[] = [];
    for (const run of this.runs(text, hits, mode)) {
      for (const part of variants(run)) {
        const matches = this.#match(part, entities);
        if (matches.length) {
          found.push(...matches);
          break;
        }
      }
    }
    return found;
  }

  #match(run: readonly Token[], entities: ReadonlySet<string>): Spoken[] {
    const digits = TranscriptReader.digits(run);
    if (digits === null) return [];
    return this.#targets
      .filter(
        ([t, regex, check]) =>
          entities.has(t.entity) && regex.test(digits) && (check === null || check(digits)),
      )
      .map(([target]) => ({ target, start: run[0]!.start, end: run[run.length - 1]!.end }));
  }
}

/** The run, then the run without ambiguous words at its edges. */
function* variants(run: Token[]): Generator<Token[]> {
  yield run;
  let start = 0;
  let end = run.length;
  while (start < end && run[start]!.ambiguous) start++;
  while (end > start && run[end - 1]!.ambiguous) end--;
  if (end > start && end - start < run.length) yield* trimmed(run, start, end);
}

function* trimmed(run: Token[], start: number, end: number): Generator<Token[]> {
  if (start) yield run.slice(start);
  if (end < run.length) yield run.slice(0, end);
  if (start && end < run.length) yield run.slice(start, end);
}

let defaultReader: TranscriptReader | null = null;

/** The reader of the packaged spec, built once. */
export function defaultTranscriptReader(): TranscriptReader {
  defaultReader ??= new TranscriptReader(TRANSCRIPT_RULES, NUMBERS);
  return defaultReader;
}

/** The digits of the first run of number words in normalized `text`, if any. */
export function spokenDigits(text: string): string | null {
  const reader = defaultTranscriptReader();
  const [run] = reader.runs(text, defaultContextIndex().scan(text).items(), "on");
  return run === undefined ? null : TranscriptReader.digits(run);
}
