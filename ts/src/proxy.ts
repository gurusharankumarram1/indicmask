// PrivacyProxy: talk to a language model without sending it personal data.
//
// The prompt is masked with placeholders (<PHONE_1>), the model gets the masked
// prompt and an instruction to keep placeholders as written, and the
// placeholders in its answer are put back. The model is any function you pass:
// - ask(prompt, llmFn): llmFn(maskedPrompt, instruction) returns a string or a
//   promise of one
// - stream(prompt, llmStreamFn): llmStreamFn(...) returns an iterable or async
//   iterable of string chunks; placeholders split across chunks are restored.
// Every call uses a new Session unless one is passed. Pass one Session per end
// user; never share a session between users.
import { ConfigurationError } from "./errors.js";
import type { Finding } from "./findings.js";
import { Masker, type MaskResult } from "./masking.js";
import { RestoringStream, Session } from "./session.js";
import { MASKING_DATA } from "./spec.js";

export const PLACEHOLDER_INSTRUCTION: string = MASKING_DATA.placeholder_instruction;

export type LlmFn = (maskedPrompt: string, instruction: string) => string | Promise<string>;
export type LlmStreamFn = (
  maskedPrompt: string,
  instruction: string,
) => Iterable<string> | AsyncIterable<string>;

/** The model's answer with values restored, and what was actually sent and received. */
export class ProxyResult {
  readonly maskedPrompt: string;
  readonly maskedAnswer: string;
  readonly findings: readonly Finding[];
  readonly unresolvedTokens: readonly string[];
  readonly #answer: string;

  constructor(answer: string, masked: MaskResult, reply: string, unresolved: readonly string[]) {
    this.#answer = answer;
    this.maskedPrompt = masked.text;
    this.maskedAnswer = reply;
    this.findings = masked.findings;
    this.unresolvedTokens = unresolved;
    Object.freeze(this);
  }

  /** The answer with original values: kept out of string forms and JSON. */
  get answer(): string {
    return this.#answer;
  }
}

function reply(value: unknown): string {
  if (typeof value !== "string") throw new TypeError("the model function must return a string");
  return value;
}

/** Masks prompts with placeholders and restores them in the model's answer. */
export class PrivacyProxy {
  readonly masker: Masker;

  constructor(masker?: Masker) {
    const chosen = masker ?? new Masker({ strategy: "pseudonym" });
    if (!(chosen instanceof Masker)) throw new ConfigurationError("masker must be a Masker");
    const strategies = new Set([chosen.strategy, ...Object.values(chosen.perEntity)]);
    if (strategies.size !== 1 || !strategies.has("pseudonym")) {
      throw new ConfigurationError(
        "PrivacyProxy needs the pseudonym strategy for every entity to restore answers",
      );
    }
    this.masker = chosen;
    Object.freeze(this);
  }

  /** Mask `prompt`, call `llmFn`, and unmask its answer. */
  async ask(
    prompt: string,
    llmFn: LlmFn,
    options: { session?: Session } = {},
  ): Promise<ProxyResult> {
    const [masked, session] = this.#mask(prompt, options.session);
    const answer = reply(await llmFn(masked.text, PLACEHOLDER_INSTRUCTION));
    const restored = session.unmask(answer);
    return new ProxyResult(restored, masked, answer, session.unresolvedTokens);
  }

  /** Mask `prompt` now; yield the model's streamed answer with values restored. */
  stream(
    prompt: string,
    llmStreamFn: LlmStreamFn,
    options: { session?: Session } = {},
  ): AsyncGenerator<string> {
    const [masked, session] = this.#mask(prompt, options.session);
    return restored(llmStreamFn(masked.text, PLACEHOLDER_INSTRUCTION), session);
  }

  #mask(prompt: string, session: unknown): [MaskResult, Session] {
    if (typeof prompt !== "string") throw new TypeError("prompt must be a string");
    if (session !== undefined && !(session instanceof Session)) {
      throw new TypeError("session must be a Session");
    }
    const store = session ?? new Session();
    return [this.masker.mask(prompt, { session: store }), store];
  }
}

async function* restored(
  chunks: Iterable<string> | AsyncIterable<string>,
  session: Session,
): AsyncGenerator<string> {
  const restorer = new RestoringStream(session);
  for await (const chunk of chunks) {
    if (typeof chunk !== "string") throw new TypeError("streamed chunks must be strings");
    const text = restorer.feed(chunk);
    if (text) yield text;
  }
  const rest = restorer.finish();
  if (rest) yield rest;
}
