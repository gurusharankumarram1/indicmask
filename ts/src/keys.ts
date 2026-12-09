// Secret keys, keyed hashes and the byte stream that fake values are drawn from.
//
// `hash` and `fake` use HMAC-SHA256 (Web Crypto) with a secret key, so their
// outputs cannot be recomputed by someone who only knows the possible values.
// Both engines derive everything from the same UTF-8 messages, which makes
// their outputs equal for the same key:
// - hash: HMAC(key, "hash:" + ENTITY + ":" + canonical value)
// - fake: the blocks HMAC(key, "fake:" + ENTITY + ":" + canonical value + ":" + n)
//   for n = 0, 1, 2, ... form a byte stream. A choice among k options takes the
//   next byte b, skips it when b >= 256 - 256 % k (every option equally likely),
//   and otherwise picks option b % k.
// A key is never part of a string form, JSON or an error.
import { ConfigurationError } from "./errors.js";

export const MIN_KEY_BYTES = 32;
const encoder = new TextEncoder();

/** A secret key for HMAC-SHA256. */
export class Key {
  /** True for the per-page key used when no secret was given. */
  readonly random: boolean;
  readonly #secret: Uint8Array<ArrayBuffer>;
  #cryptoKey: Promise<CryptoKey> | null = null;

  constructor(secret: Uint8Array<ArrayBuffer>, random = false) {
    this.#secret = secret;
    this.random = random;
  }

  toString(): string {
    return "Key(<hidden>)";
  }

  toJSON(): string {
    return this.toString();
  }

  async digest(message: string): Promise<Uint8Array<ArrayBuffer>> {
    this.#cryptoKey ??= globalThis.crypto.subtle.importKey(
      "raw",
      this.#secret,
      { name: "HMAC", hash: "SHA-256" },
      false,
      ["sign"],
    );
    const signature = await globalThis.crypto.subtle.sign(
      "HMAC",
      await this.#cryptoKey,
      encoder.encode(message),
    );
    return new Uint8Array(signature);
  }
}

let processKey: Key | null = null;

function randomKey(): Key {
  processKey ??= new Key(globalThis.crypto.getRandomValues(new Uint8Array(MIN_KEY_BYTES)), true);
  return processKey;
}

/** A Key from a string (UTF-8) or bytes, or the per-page random key for undefined. */
export function resolveSecret(secret: unknown): Key {
  if (secret === undefined || secret === null) return randomKey();
  if (secret === "env") {
    throw new ConfigurationError(
      "secret 'env' needs environment variables, which browsers do not have; pass the key itself",
    );
  }
  let bytes: Uint8Array<ArrayBuffer>;
  if (typeof secret === "string") bytes = encoder.encode(secret);
  else if (secret instanceof Uint8Array) bytes = new Uint8Array(secret);
  else throw new ConfigurationError("secret must be a string or a Uint8Array");
  if (bytes.length < MIN_KEY_BYTES) {
    throw new ConfigurationError(`secret must be at least ${String(MIN_KEY_BYTES)} bytes long`);
  }
  return new Key(bytes);
}

/** Lowercase hexadecimal of bytes. */
export function hex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Deterministic bytes for one value: HMAC blocks of a label and a counter. */
export class ByteStream {
  readonly #key: Key;
  readonly #label: string;
  #block = 0;
  #buffer: Uint8Array<ArrayBuffer> = new Uint8Array(0);
  #pos = 0;

  constructor(key: Key, label: string) {
    this.#key = key;
    this.#label = label;
  }

  async byte(): Promise<number> {
    if (this.#pos === this.#buffer.length) {
      this.#buffer = await this.#key.digest(`${this.#label}:${String(this.#block)}`);
      this.#block += 1;
      this.#pos = 0;
    }
    const value = this.#buffer[this.#pos]!;
    this.#pos += 1;
    return value;
  }

  /** A number from 0 to count - 1, each equally likely (count at most 256). */
  async below(count: number): Promise<number> {
    if (!Number.isInteger(count) || count < 1 || count > 256) {
      throw new RangeError("count must be between 1 and 256");
    }
    const limit = 256 - (256 % count);
    for (;;) {
      const value = await this.byte();
      if (value < limit) return value % count;
    }
  }

  async choice<T>(options: ArrayLike<T>): Promise<T> {
    return options[await this.below(options.length)]!;
  }
}
