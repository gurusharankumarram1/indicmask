// The spec's pattern recognizers, compiled once. Each declares a trigger; when
// the trigger is absent from a text (no digit, no '@', no run of capital
// letters) the recognizer is skipped without running its pattern.
import { SpecValidationError } from "./errors.js";
import { RECOGNIZERS, type RecognizerSpec } from "./spec.js";
import { VALIDATORS, type Validator } from "./validators.js";

export const TRIGGERS: Readonly<Record<string, RegExp>> = {
  digits: /[0-9]/u,
  at_sign: /@/u,
  upper_run: /[A-Z]{3}/u,
};

/** A spec recognizer with its pattern compiled and validator resolved. */
export class CompiledRecognizer {
  readonly spec: RecognizerSpec;
  readonly order: number;
  readonly reasons: readonly string[];
  readonly #regex: RegExp;
  readonly #validator: Validator | null;

  constructor(spec: RecognizerSpec, order: number) {
    this.spec = spec;
    this.order = order;
    const reasons = [`recognizer:${spec.id}`];
    let validator: Validator | null = null;
    if (spec.validator !== null) {
      validator = VALIDATORS[spec.validator] ?? null;
      if (validator === null) {
        throw new SpecValidationError(`recognizer '${spec.id}': unknown validator`);
      }
      reasons.push(`validator:${spec.validator}`);
    }
    this.reasons = reasons;
    this.#validator = validator;
    const flags = `gu${spec.flags.includes("IGNORECASE") ? "i" : ""}${spec.group ? "d" : ""}`;
    this.#regex = new RegExp(spec.pattern, flags);
  }

  /** Validated [start, end] spans in normalized text. */
  find(text: string): [number, number][] {
    const found: [number, number][] = [];
    const group = this.spec.group;
    for (const match of text.matchAll(this.#regex)) {
      const span: [number, number] | undefined = group
        ? match.indices?.[group]
        : [match.index, match.index + match[0].length];
      if (span === undefined) continue;
      const [start, end] = span;
      if (start !== end && (this.#validator === null || this.#validator(text.slice(start, end)))) {
        found.push([start, end]);
      }
    }
    return found;
  }
}

let builtins: readonly CompiledRecognizer[] | null = null;

/** Every recognizer of the packaged spec, compiled once. */
export function builtinRecognizers(): readonly CompiledRecognizer[] {
  builtins ??= RECOGNIZERS.map((spec, order) => new CompiledRecognizer(spec, order));
  return builtins;
}
