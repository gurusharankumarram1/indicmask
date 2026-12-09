// Masking: every finding is replaced by a label, a partial value, a placeholder,
// a keyed hash or a fake value.
//
// | strategy    | example                | reversible                      |
// |-------------|------------------------|---------------------------------|
// | `redact`    | `[AADHAAR]`            | no                              |
// | `partial`   | `XXXX XXXX 0124`       | no                              |
// | `pseudonym` | `<AADHAAR_1>`          | inside the issuing Session only |
// | `hash`      | `AADHAAR_7c1e9a04d2b3` | no (HMAC-SHA256 with a secret)  |
// | `fake`      | `9575 8597 2141`       | no                              |
//
// `hash` and `fake` use Web Crypto, which is asynchronous: they need
// `maskAsync`. The other strategies also work with `mask`.
import { Analyzer } from "./analyzer.js";
import { SPOKEN, canonical, partial } from "./canonical.js";
import { ConfigurationError } from "./errors.js";
import { fakeValue } from "./fakes.js";
import type { Finding } from "./findings.js";
import { hex, resolveSecret, type Key } from "./keys.js";
import { charCount } from "./pyText.js";
import { Session, issue, reserve } from "./session.js";
import { MASKING_DATA } from "./spec.js";

export type Strategy = "redact" | "partial" | "pseudonym" | "hash" | "fake";
export const STRATEGIES: readonly Strategy[] = ["redact", "partial", "pseudonym", "hash", "fake"];
const KEYED: ReadonlySet<Strategy> = new Set(["hash", "fake"]);
const MAX_LABEL = 100;

export interface MaskerOptions {
  analyzer?: Analyzer;
  strategy?: Strategy;
  perEntity?: Readonly<Record<string, Strategy>>;
  /** At least 32 bytes: a string (UTF-8) or bytes. */
  secret?: string | Uint8Array;
  label?: string;
  keepCategories?: boolean;
}

/** Masked text, the findings that were masked (spans in the input) and counts per entity. */
export interface MaskResult {
  readonly text: string;
  readonly findings: readonly Finding[];
  readonly stats: Readonly<Record<string, number>>;
}

/** The `hash` strategy's output: ENTITY_ and the start of an HMAC-SHA256 in hex. */
export async function keyedHash(key: Key, entity: string, canonicalValue: string): Promise<string> {
  const digest = hex(await key.digest(`hash:${entity}:${canonicalValue}`));
  return `${entity}_${digest.slice(0, MASKING_DATA.hash_hex_chars)}`;
}

function checkStrategy(value: unknown): Strategy {
  const found = STRATEGIES.find((known) => known === value);
  if (found === undefined)
    throw new ConfigurationError(`strategy must be one of: ${STRATEGIES.join(", ")}`);
  return found;
}

function checkPerEntity(value: unknown, known: readonly string[]): Map<string, Strategy> {
  if (value === undefined) return new Map();
  if (value === null || typeof value !== "object") {
    throw new ConfigurationError("perEntity must map entity names to strategies");
  }
  const out = new Map<string, Strategy>();
  for (const [entity, strategy] of Object.entries(value)) {
    if (!known.includes(entity))
      throw new ConfigurationError(`perEntity: unknown entity '${entity}'`);
    out.set(entity, checkStrategy(strategy));
  }
  return out;
}

function checkLabel(value: unknown): string {
  const label = value ?? MASKING_DATA.redact_label;
  if (typeof label !== "string" || charCount(label) > MAX_LABEL) {
    throw new ConfigurationError(`label must be text of at most ${String(MAX_LABEL)} characters`);
  }
  return label;
}

function checkKeep(value: unknown): boolean {
  const keep = value ?? false;
  if (typeof keep !== "boolean")
    throw new ConfigurationError("keepCategories must be true or false");
  return keep;
}

/** How the key was chosen, for the string form; warns about a random key. */
function keyChoice(key: Key, keyed: boolean): "given" | "random" | null {
  if (!keyed) return null;
  if (!key.random) return "given";
  // A library warning, as Python's UserWarning: the output would change between runs.
  // eslint-disable-next-line no-console
  console.warn(
    "indicmask: no secret given: hash and fake use a random key for this page or process " +
      "only, so their output changes between runs; pass secret",
  );
  return "random";
}

function checkSession(session: unknown): Session {
  if (session === undefined) return new Session();
  if (!(session instanceof Session)) throw new TypeError("session must be a Session");
  return session;
}

/** Replaces the personal data an Analyzer finds. Immutable once built. */
export class Masker {
  readonly analyzer: Analyzer;
  readonly strategy: Strategy;
  readonly keepCategories: boolean;
  readonly #perEntity: Map<string, Strategy>;
  readonly #key: Key;
  readonly #label: string;
  readonly #secret: "given" | "random" | null;

  constructor(options: MaskerOptions = {}) {
    const analyzer = options.analyzer ?? new Analyzer();
    if (!(analyzer instanceof Analyzer)) {
      throw new ConfigurationError("analyzer must be an Analyzer");
    }
    this.analyzer = analyzer;
    this.keepCategories = checkKeep(options.keepCategories);
    this.strategy = checkStrategy(options.strategy ?? "pseudonym");
    this.#perEntity = checkPerEntity(options.perEntity, analyzer.supportedEntities);
    this.#key = resolveSecret(options.secret);
    this.#label = checkLabel(options.label);
    this.#secret = keyChoice(this.#key, options.secret !== undefined || this.#keyed());
    Object.freeze(this);
  }

  /** Strategy per entity, where it differs from `strategy`. */
  get perEntity(): Readonly<Record<string, Strategy>> {
    return Object.freeze(Object.fromEntries(this.#perEntity));
  }

  toString(): string {
    const per = JSON.stringify(this.perEntity);
    const keep = this.keepCategories ? ", keepCategories=true" : "";
    return `Masker(strategy='${this.strategy}', perEntity=${per}, secret=${String(this.#secret)}${keep})`;
  }

  toJSON(): string {
    return this.toString();
  }

  /** The strategy used for findings of `entity`. */
  strategyFor(entity: string): Strategy {
    return this.#perEntity.get(entity) ?? this.strategy;
  }

  #keyed(): boolean {
    return KEYED.has(this.strategy) || [...this.#perEntity.values()].some((s) => KEYED.has(s));
  }

  /** `text` with every finding replaced; redact, partial and pseudonym only. */
  mask(text: string, options: { session?: Session } = {}): MaskResult {
    if (this.#keyed()) {
      throw new ConfigurationError(
        "hash and fake use Web Crypto, which is asynchronous: call maskAsync",
      );
    }
    const prepared = this.#prepare(text, options.session);
    const pieces = prepared.findings.map((f) => this.#plain(f, text, prepared.session));
    return result(text, prepared.findings, pieces);
  }

  /** `text` with every finding replaced, with any strategy. */
  async maskAsync(text: string, options: { session?: Session } = {}): Promise<MaskResult> {
    const prepared = this.#prepare(text, options.session);
    const pieces: string[] = [];
    for (const f of prepared.findings) pieces.push(await this.#replace(f, text, prepared.session));
    return result(text, prepared.findings, pieces);
  }

  #prepare(text: string, session: unknown): { findings: Finding[]; session: Session } {
    if (typeof text !== "string") throw new TypeError("text must be a string");
    const store = checkSession(session);
    const findings = this.analyzer.analyze(text);
    reserve(store, text);
    return { findings, session: store };
  }

  /** Replacement by a strategy that needs no key. */
  #plain(finding: Finding, text: string, session: Session): string {
    const { entity } = finding;
    const value = text.slice(finding.start, finding.end);
    const spoken = finding.reasons.includes(SPOKEN);
    const strategy = this.strategyFor(entity);
    if (strategy === "redact") return this.#label.replaceAll("{entity}", entity);
    if (strategy === "partial") return partial(entity, value, spoken);
    return issue(session, entity, canonical(entity, value, spoken), value);
  }

  async #replace(finding: Finding, text: string, session: Session): Promise<string> {
    const strategy = this.strategyFor(finding.entity);
    if (!KEYED.has(strategy)) return this.#plain(finding, text, session);
    const { entity } = finding;
    const value = text.slice(finding.start, finding.end);
    const spoken = finding.reasons.includes(SPOKEN);
    const canon = canonical(entity, value, spoken);
    if (strategy === "hash") return keyedHash(this.#key, entity, canon);
    return fakeValue(
      { entity, value, canon, spoken },
      this.#key,
      (fake) => canonical(entity, fake),
      this.keepCategories,
    );
  }
}

function result(text: string, findings: Finding[], replacements: string[]): MaskResult {
  const pieces: string[] = [];
  const stats: Record<string, number> = {};
  let last = 0;
  findings.forEach((finding, i) => {
    pieces.push(text.slice(last, finding.start), replacements[i]!);
    last = finding.end;
    stats[finding.entity] = (stats[finding.entity] ?? 0) + 1;
  });
  pieces.push(text.slice(last));
  return Object.freeze({
    text: pieces.join(""),
    findings: Object.freeze(findings),
    stats: Object.freeze(stats),
  });
}
