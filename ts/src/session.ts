// Sessions: reversible placeholders for one conversation or one end user.
//
// A session hands out placeholders such as <PHONE_1> while text is masked and
// puts the original values back with `unmask`. Placeholders resolve only in the
// session that issued them; there is no global store and nothing is saved.
// The same value (by its canonical form) always gets the same placeholder in a
// session, and `unmask` restores the form that was seen first. Numbers are
// never reused, not even after `clear()` or when an entry was evicted or
// expired, so a placeholder can never come back with a different value.
//
// Collision defense: before masking, placeholder-shaped strings in the input
// are reserved. The session then skips those numbers for that entity, so text
// that already contained <PHONE_3> can never be turned into someone's phone
// number by `unmask`. A session keeps at most 100,000 reserved numbers; input
// that would reserve more throws IndicMaskError and leaves the session as it was.
import { ConfigurationError, IndicMaskError } from "./errors.js";

const PLACEHOLDER = /<([A-Z][A-Z0-9_]{0,31})_([1-9][0-9]{0,8})>/gu;
export const MAX_PLACEHOLDER_CHARS = 44; // "<" + 32-character entity + "_" + 9 digits + ">"
const PLACEHOLDER_CHARS = /^[A-Z0-9_]*$/u;
const MAX_NUMBER = 999_999_999;
const MAX_RESERVED = 100_000;

interface Entry {
  value: string;
  key: string;
  used: number;
}

export interface SessionOptions {
  maxEntries?: number;
  ttlSeconds?: number | null;
}

function seconds(): number {
  return performance.now() / 1000;
}

let reserveIn: (session: Session, text: string) => void;
let issueIn: (session: Session, entity: string, canonical: string, value: string) => string;
let restoreIn: (session: Session, text: string, unresolved: string[]) => string;
let setUnresolved: (session: Session, tokens: readonly string[]) => void;

/** Placeholders issued while masking, and their original values. */
export class Session {
  readonly maxEntries: number;
  readonly ttlSeconds: number | null;
  readonly #entries = new Map<string, Entry>(); // oldest use first
  readonly #byKey = new Map<string, string>();
  readonly #last = new Map<string, number>(); // highest number issued per entity
  readonly #reserved = new Map<string, Set<number>>(); // numbers seen in input, above #last
  #unresolved: readonly string[] = [];

  static {
    reserveIn = (session, text) => {
      session.#reserve(text);
    };
    issueIn = (session, entity, canonical, value) => session.#issue(entity, canonical, value);
    restoreIn = (session, text, unresolved) => session.#restore(text, unresolved);
    setUnresolved = (session, tokens) => {
      session.#unresolved = Object.freeze([...tokens]);
    };
  }

  constructor(options: SessionOptions = {}) {
    const { maxEntries = 10_000, ttlSeconds = null } = options;
    if (typeof maxEntries !== "number" || !Number.isInteger(maxEntries) || maxEntries < 1) {
      throw new ConfigurationError("maxEntries must be a positive whole number");
    }
    if (ttlSeconds !== null && (typeof ttlSeconds !== "number" || !(ttlSeconds > 0))) {
      throw new ConfigurationError("ttlSeconds must be a positive number or null");
    }
    this.maxEntries = maxEntries;
    this.ttlSeconds = ttlSeconds;
  }

  /** Number of values held. */
  get size(): number {
    return this.#entries.size;
  }

  /** Placeholders in the last `unmask` input that this session cannot resolve. */
  get unresolvedTokens(): readonly string[] {
    return this.#unresolved;
  }

  toString(): string {
    return `Session(entries=${String(this.size)}, maxEntries=${String(this.maxEntries)}, ttlSeconds=${String(this.ttlSeconds)})`;
  }

  toJSON(): string {
    return this.toString();
  }

  /** `text` with every placeholder this session issued replaced by its value. */
  unmask(text: string): string {
    if (typeof text !== "string") throw new TypeError("text must be a string");
    const unresolved: string[] = [];
    const restored = this.#restore(text, unresolved);
    this.#unresolved = Object.freeze(unresolved);
    return restored;
  }

  /** Forget all values. Placeholder numbers already used stay used. */
  clear(): void {
    this.#entries.clear();
    this.#byKey.clear();
  }

  #restore(text: string, unresolved: string[]): string {
    this.#expire(seconds());
    return text.replace(PLACEHOLDER, (token) => {
      const entry = this.#entries.get(token);
      if (entry !== undefined) return entry.value;
      if (!unresolved.includes(token)) unresolved.push(token);
      return token;
    });
  }

  /** Never issue placeholders that already appear in `text`. */
  #reserve(text: string): void {
    const seen = new Map<string, Set<number>>();
    for (const match of text.matchAll(PLACEHOLDER)) {
      const entity = match[1]!;
      const number = Number(match[2]);
      if (number <= (this.#last.get(entity) ?? 0)) continue;
      let numbers = seen.get(entity);
      if (numbers === undefined) {
        numbers = new Set(this.#reserved.get(entity));
        seen.set(entity, numbers);
      }
      numbers.add(number);
    }
    let total = 0;
    for (const [entity, numbers] of this.#reserved) if (!seen.has(entity)) total += numbers.size;
    for (const numbers of seen.values()) total += numbers.size;
    if (total > MAX_RESERVED) {
      throw new IndicMaskError("too many placeholder-shaped tokens for one session");
    }
    for (const [entity, numbers] of seen) this.#reserved.set(entity, numbers);
  }

  /** The placeholder for a value, issuing a new one when needed. */
  #issue(entity: string, canonical: string, value: string): string {
    const key = JSON.stringify([entity, canonical]);
    const now = seconds();
    this.#expire(now);
    let token = this.#byKey.get(key);
    if (token === undefined) {
      token = this.#next(entity);
    } else {
      value = this.#entries.get(token)!.value;
      this.#entries.delete(token);
    }
    this.#entries.set(token, { value, key, used: now });
    this.#byKey.set(key, token);
    while (this.#entries.size > this.maxEntries) this.#dropOldest();
    return token;
  }

  #next(entity: string): string {
    let number = (this.#last.get(entity) ?? 0) + 1;
    const reserved = this.#reserved.get(entity);
    while (reserved?.delete(number) === true) number++;
    if (number > MAX_NUMBER) {
      throw new IndicMaskError("this session has no placeholder numbers left for this entity");
    }
    this.#last.set(entity, number);
    return `<${entity}_${String(number)}>`;
  }

  #expire(now: number): void {
    if (this.ttlSeconds === null) return;
    for (const entry of this.#entries.values()) {
      if (now - entry.used <= this.ttlSeconds) break;
      this.#dropOldest();
    }
  }

  #dropOldest(): void {
    const [token, entry] = this.#entries.entries().next().value!;
    this.#entries.delete(token);
    this.#byKey.delete(entry.key);
  }
}

export function reserve(session: Session, text: string): void {
  reserveIn(session, text);
}

export function issue(session: Session, entity: string, canonical: string, value: string): string {
  return issueIn(session, entity, canonical, value);
}

/** Unmasks text that arrives in chunks, even when a placeholder is split. */
export class RestoringStream {
  readonly #session: Session;
  #held = "";
  readonly #unresolved: string[] = [];

  constructor(session: Session) {
    this.#session = session;
  }

  /** Restored text that is safe to release after `chunk`. */
  feed(chunk: string): string {
    const text = this.#held + chunk;
    let cut = text.lastIndexOf("<");
    const tail = text.slice(cut + 1);
    if (cut < 0 || tail.length > MAX_PLACEHOLDER_CHARS - 2 || !PLACEHOLDER_CHARS.test(tail)) {
      cut = text.length;
    }
    this.#held = text.slice(cut);
    return restoreIn(this.#session, text.slice(0, cut), this.#unresolved);
  }

  /** The rest of the text, at the end of the stream. */
  finish(): string {
    const text = this.#held;
    this.#held = "";
    const restored = restoreIn(this.#session, text, this.#unresolved);
    setUnresolved(this.#session, this.#unresolved);
    return restored;
  }

  get unresolvedTokens(): readonly string[] {
    return [...this.#unresolved];
  }
}
