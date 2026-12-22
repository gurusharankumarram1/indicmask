// The Analyzer finds personal data in text. Pipeline: size guard,
// normalization, one scan for listed words (context words, name cues, number
// words), recognizers whose trigger is present, validators, names after cues,
// numbers read from words, context boost, threshold, overlap resolution, and
// finally the mapping of every span back to the original text.
import { defaultContextIndex, type ContextHits } from "./context.js";
import { ConfigurationError, InputTooLargeError } from "./errors.js";
import { Finding } from "./findings.js";
import { defaultNameFinder, type NameFinder } from "./names.js";
import {
  checkProfile,
  effects,
  normalizeDetailed,
  type Normalized,
  type Profile,
} from "./normalize.js";
import { resolveOverlaps } from "./overlaps.js";
import { codePointCount, round2 } from "./pyText.js";
import { TRIGGERS, builtinRecognizers, type CompiledRecognizer } from "./recognizers.js";
import { DEFAULTS, type TranscriptTarget } from "./spec.js";
import { MODES, defaultTranscriptReader, type TranscriptMode } from "./transcript.js";

export const STREAM_WINDOW = 65_536;
// Longest digit run the paranoid profile may collapse: 40 groups of up to 19
// digits joined by up to 2 separator characters.
const LONGEST_RUN = 19 + 39 * 21;
const NAME_ORDER = 900;
const TRANSCRIPT_ORDER = 800;
const NAME = "NAME";

export interface AnalyzerOptions {
  threshold?: number;
  profile?: Profile;
  transcript?: TranscriptMode;
  entities?: Iterable<string> | null;
  exclude?: Iterable<string>;
  requireContext?: Iterable<string>;
  maxInputChars?: number;
}

interface Candidate {
  start: number;
  end: number;
  score: number;
  order: number;
  entity: string;
  recognizerId: string;
  reasons: string[];
  contextKey: string | null;
  needsContext: boolean;
}

/** Part of a streamed text: [start, end) and the findings that start there. */
export interface Zone {
  buffer: string;
  bufferStart: number;
  start: number;
  end: number;
  findings: Finding[];
}

/** How far streamed zones overlap: the longest finding plus its context, twice. */
export function analyzerOverlap(): number {
  const longest = Math.max(...builtinRecognizers().map((r) => 3 * r.spec.max_len), LONGEST_RUN);
  const span = Math.max(longest, defaultNameFinder().maxSpan, defaultTranscriptReader().maxSpan);
  return span + 2 * (DEFAULTS.context_before + DEFAULTS.context_after);
}

function knownEntities(): Set<string> {
  return new Set([...builtinRecognizers().map((r) => r.spec.entity), NAME]);
}

function entitySet(value: unknown, option: string, known: ReadonlySet<string>): Set<string> {
  if (
    typeof value === "string" ||
    value === null ||
    typeof value !== "object" ||
    !(Symbol.iterator in value)
  ) {
    throw new ConfigurationError(`${option} must be a collection of entity names`);
  }
  const names = new Set(value as Iterable<unknown>);
  const unknown = [...names]
    .filter((n) => typeof n !== "string" || !known.has(n))
    .map(String)
    .sort();
  if (unknown.length) throw new ConfigurationError(`${option}: unknown entity '${unknown[0]!}'`);
  return names as Set<string>;
}

function activeEntities(options: AnalyzerOptions, known: ReadonlySet<string>): Set<string> {
  const given = options.entities;
  const wanted =
    given === undefined || given === null ? known : entitySet(given, "entities", known);
  const excluded = entitySet(options.exclude ?? [], "exclude", known);
  return new Set([...wanted].filter((e) => !excluded.has(e)));
}

function checkThreshold(value: unknown): number {
  if (typeof value !== "number" || Number.isNaN(value) || value < 0 || value > 1) {
    throw new ConfigurationError("threshold must be a number between 0 and 1");
  }
  return value;
}

function checkMaxInput(value: unknown): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < 1) {
    throw new ConfigurationError("maxInputChars must be a positive integer");
  }
  return value;
}

function checkTranscript(mode: unknown): TranscriptMode {
  const found = MODES.find((known) => known === mode);
  if (found === undefined) throw new ConfigurationError("transcript must be one of: auto, on, off");
  return found;
}

/** Finds Indian personal data in text. Immutable once built. */
export class Analyzer {
  readonly threshold: number;
  readonly profile: Profile;
  readonly transcript: TranscriptMode;
  readonly maxInputChars: number;
  readonly #entities: ReadonlySet<string>;
  readonly #require: ReadonlySet<string>;
  readonly #recognizers: readonly CompiledRecognizer[];
  readonly #names: NameFinder | null;
  readonly #overlap: number;

  constructor(options: AnalyzerOptions = {}) {
    this.profile = checkProfile(options.profile ?? "balanced");
    this.threshold = checkThreshold(options.threshold ?? DEFAULTS.threshold);
    this.transcript = checkTranscript(options.transcript ?? "auto");
    this.maxInputChars = checkMaxInput(options.maxInputChars ?? 10_000_000);
    const known = knownEntities();
    this.#entities = activeEntities(options, known);
    this.#require = entitySet(options.requireContext ?? [], "requireContext", known);
    this.#recognizers = builtinRecognizers().filter((r) => this.#entities.has(r.spec.entity));
    this.#names = this.#entities.has(NAME) ? defaultNameFinder() : null;
    this.#overlap = analyzerOverlap();
    Object.freeze(this);
  }

  /** The entities this analyzer reports, sorted. */
  get supportedEntities(): string[] {
    return [...this.#entities].sort();
  }

  toString(): string {
    return (
      `Analyzer(profile='${this.profile}', threshold=${String(this.threshold)}, ` +
      `transcript='${this.transcript}', entities=${String(this.#entities.size)})`
    );
  }

  /** All findings in `text`, sorted by position. Spans index `text` itself. */
  analyze(text: string): Finding[] {
    if (typeof text !== "string") throw new TypeError("text must be a string");
    if (text.length > this.maxInputChars) {
      const length = codePointCount(text, 0, text.length);
      if (length > this.maxInputChars) {
        throw new InputTooLargeError(
          `input has ${String(length)} characters; the limit is ${String(this.maxInputChars)}. ` +
            "Use analyzeStream for longer input.",
        );
      }
    }
    return this.#analyze(text);
  }

  /** Findings of a text given in chunks, with offsets into the joined text. */
  *analyzeStream(chunks: Iterable<string>): Generator<Finding> {
    for (const zone of this.#zones(chunks)) yield* zone.findings;
  }

  /** Consecutive zones of the joined text, each with the findings that start in it. */
  *#zones(chunks: Iterable<string>): Generator<Zone> {
    const window = STREAM_WINDOW;
    const overlap = this.#overlap;
    let pending: string[] = [];
    let pendingSize = 0;
    let buffer = "";
    let bufferStart = 0;
    let zoneStart = 0;
    for (const chunk of chunks) {
      if (typeof chunk !== "string") throw new TypeError("chunks must be strings");
      pending.push(chunk);
      pendingSize += chunk.length;
      if (buffer.length + pendingSize < zoneStart - bufferStart + window + overlap) continue;
      buffer += pending.join("");
      pending = [];
      pendingSize = 0;
      while (buffer.length >= zoneStart - bufferStart + window + overlap) {
        yield this.#zone(buffer, bufferStart, zoneStart, zoneStart + window);
        zoneStart += window;
        const drop = Math.max(0, zoneStart - overlap - bufferStart);
        buffer = buffer.slice(drop);
        bufferStart += drop;
      }
    }
    buffer += pending.join("");
    yield this.#zone(buffer, bufferStart, zoneStart, bufferStart + buffer.length);
  }

  #zone(buffer: string, bufferStart: number, start: number, end: number): Zone {
    // Findings that start in the zone need at most `overlap` characters after it.
    const window = buffer.slice(0, end - bufferStart + this.#overlap);
    const findings = this.#analyze(window)
      .filter((f) => start <= f.start + bufferStart && f.start + bufferStart < end)
      .map(
        (f) =>
          new Finding(
            f.entity,
            f.start + bufferStart,
            f.end + bufferStart,
            f.score,
            f.reasons,
            f.recognizerId,
          ),
      );
    return { buffer, bufferStart, start, end, findings };
  }

  #analyze(text: string): Finding[] {
    const normalized = normalizeDetailed(text, this.profile);
    const hits = defaultContextIndex().scan(normalized.text);
    const candidates = [
      ...this.#candidates(normalized.text),
      ...this.#worded(normalized.text, hits),
    ];
    if (candidates.length === 0) return [];
    return resolveOverlaps(this.#scored(hits, candidates)).map((c) => finding(c, normalized));
  }

  #candidates(text: string): Candidate[] {
    const found: Candidate[] = [];
    const present = new Map<string, boolean>();
    for (const recognizer of this.#recognizers) {
      const trigger = recognizer.spec.trigger;
      if (!present.has(trigger)) present.set(trigger, TRIGGERS[trigger]!.test(text));
      if (!present.get(trigger)) continue;
      const spec = recognizer.spec;
      for (const [start, end] of recognizer.find(text)) {
        found.push({
          start,
          end,
          score: spec.base_score,
          order: recognizer.order,
          entity: spec.entity,
          recognizerId: spec.id,
          reasons: [...recognizer.reasons],
          contextKey: spec.context_key,
          needsContext: spec.requires_context || this.#require.has(spec.entity),
        });
      }
    }
    return found;
  }

  /** Names after cues and numbers read from words. */
  #worded(text: string, hits: ContextHits): Candidate[] {
    const found: Candidate[] = [];
    if (this.#names !== null) {
      for (const n of this.#names.find(text, hits.lowered, hits.items())) {
        found.push({
          start: n.start,
          end: n.end,
          score: n.score,
          order: NAME_ORDER,
          entity: NAME,
          recognizerId: n.recognizerId,
          reasons: [`recognizer:${n.recognizerId}`, `cue:${n.cue}`],
          contextKey: null,
          needsContext: false,
        });
      }
    }
    const spoken = defaultTranscriptReader().find(
      text,
      hits.items(),
      this.transcript,
      this.#entities,
    );
    return [...found, ...spoken.map((s) => this.#spoken(s.target, s.start, s.end))];
  }

  #spoken(target: TranscriptTarget, start: number, end: number): Candidate {
    const reasons = [`recognizer:${target.id}`, "transcript:spoken_number"];
    if (target.validator) reasons.push(`validator:${target.validator}`);
    return {
      start,
      end,
      score: target.base_score,
      order: TRANSCRIPT_ORDER,
      entity: target.entity,
      recognizerId: target.id,
      reasons,
      contextKey: target.context_key,
      needsContext: target.requires_context || this.#require.has(target.entity),
    };
  }

  #scored(hits: ContextHits, candidates: Candidate[]): Candidate[] {
    const { context_before: before, context_after: after, context_boost: boost } = DEFAULTS;
    const scored: Candidate[] = [];
    for (const cand of candidates) {
      const word =
        cand.contextKey === null
          ? null
          : hits.wordNear(cand.contextKey, cand.start, cand.end, before, after);
      if (word === null && cand.needsContext) continue;
      let score = cand.score;
      const reasons = [...cand.reasons];
      if (word !== null) {
        score = Math.min(1, score + boost);
        reasons.push(`context:${word}`);
      }
      score = round2(score);
      if (score >= this.threshold) scored.push({ ...cand, score, reasons });
    }
    return preferBankAccounts(scored, hits);
  }
}

function preferBankAccounts(scored: Candidate[], hits: ContextHits): Candidate[] {
  const { context_before: before, context_after: after } = DEFAULTS;
  const accounts = new Map<number, number>();
  for (const c of scored) {
    if (
      c.recognizerId === "bank_account.default" &&
      hits.bankAccountPriority(c.start, c.end, before, after)
    ) {
      accounts.set(c.start, c.end);
    }
  }
  if (accounts.size === 0) return scored;
  return scored.filter(
    (c) =>
      (c.recognizerId !== "aadhaar.default" && c.recognizerId !== "card.default") ||
      accounts.get(c.start) !== c.end,
  );
}

function finding(cand: Candidate, normalized: Normalized): Finding {
  const [start, end] = normalized.offsets.spanToOriginal(cand.start, cand.end);
  const changed = effects(normalized, start, end).map((e) => `normalized:${e}`);
  return new Finding(
    cand.entity,
    start,
    end,
    cand.score,
    [...cand.reasons, ...changed],
    cand.recognizerId,
  );
}
